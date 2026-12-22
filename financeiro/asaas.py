"""Carnê de boletos pelo Asaas: cria o parcelamento das mensalidades, baixa o PDF e recebe o aviso de pagamento.

O Asaas é usado só para boleto/carnê; PIX, cartão e débito são do Mercado Pago (veja financeiro/links.py).
Sem ASAAS_API_KEY nada disso aparece.
"""
import hmac
import json
import logging
from datetime import date
from decimal import Decimal

import requests
from django.conf import settings
from django.http import HttpResponse, HttpResponseForbidden
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

log = logging.getLogger(__name__)
TEMPO_LIMITE = 20


class ErroCarne(Exception):
    """Problema que a secretaria pode resolver (falta CPF, valores diferentes...). A mensagem vai para a tela."""


def configurado():
    return bool(settings.ASAAS_API_KEY)


def _base():
    chave = settings.ASAAS_API_KEY
    sandbox = settings.ASAAS_SANDBOX if settings.ASAAS_SANDBOX is not None else "hmlg" in chave
    return "https://api-sandbox.asaas.com/v3" if sandbox else "https://api.asaas.com/v3"


def _cabecalhos(**extra):
    return {"access_token": settings.ASAAS_API_KEY, "User-Agent": "MargaretSchool/1.0", **extra}


def _requisitar(metodo, caminho, **kwargs):
    resposta = requests.request(metodo, _base() + caminho, timeout=TEMPO_LIMITE,
                                headers=_cabecalhos(**{"Content-Type": "application/json"}), **kwargs)
    if resposta.status_code >= 400:
        raise RuntimeError(f"Asaas {resposta.status_code}: {resposta.text[:300]}")
    return resposta.json()


def _digitos(texto):
    return "".join(c for c in texto or "" if c.isdigit())


def _numero(valor):
    return float(Decimal(valor).quantize(Decimal("0.01")))


def candidatas(matricula, hoje=None):
    """Mensalidades em aberto, ainda a vencer e sem boleto, que entram no carnê (em ordem de vencimento)."""
    from .models import Cobranca
    hoje = hoje or timezone.localdate()
    return list(Cobranca.objects.filter(
        matricula=matricula, tipo=Cobranca.Tipo.MENSALIDADE, situacao=Cobranca.Situacao.ABERTA,
        asaas_pagamento_id="", vencimento__gte=hoje).order_by("vencimento"))


def _validar(cobrancas, aluno):
    if not cobrancas:
        raise ErroCarne("Não há mensalidades em aberto, a vencer e sem boleto para entrar no carnê. Gere as mensalidades antes.")
    if len({c.valor_liquido for c in cobrancas}) > 1:
        raise ErroCarne("As mensalidades têm valores diferentes (por causa de desconto). O carnê precisa de parcelas iguais.")
    meses = [c.vencimento.year * 12 + c.vencimento.month for c in cobrancas]
    if meses != list(range(meses[0], meses[0] + len(meses))) or len({c.vencimento.day for c in cobrancas}) > 1:
        raise ErroCarne("As mensalidades precisam ser de meses seguidos e vencer no mesmo dia de cada mês.")
    resp = aluno.contratante
    cpf = _digitos(resp.cpf) if resp else ""
    if len(cpf) not in (11, 14):
        raise ErroCarne("Cadastre o CPF do responsável financeiro no cadastro do aluno: o boleto exige CPF ou CNPJ do pagador.")
    return resp, cpf


def _cliente(resp, cpf, aluno):
    existentes = _requisitar("GET", f"/customers?externalReference=resp-{resp.pk}&limit=1").get("data") or []
    if existentes:
        return existentes[0]["id"]
    novo = _requisitar("POST", "/customers", json={
        "name": resp.nome, "cpfCnpj": cpf, "email": resp.email or None, "mobilePhone": _digitos(resp.telefone) or None,
        "externalReference": f"resp-{resp.pk}", "notificationDisabled": True})
    return novo["id"]


def criar_carne(matricula):
    """Cria o parcelamento no Asaas com as mensalidades candidatas e liga cada parcela à sua cobrança.
    Devolve quantas parcelas entraram. Levanta ErroCarne (mensagem para a secretaria) ou outra exceção (falha da API)."""
    from administracao import configuracao
    cobrancas = candidatas(matricula)
    resp, cpf = _validar(cobrancas, matricula.aluno)
    cfg = configuracao.financeiro()
    corpo = {
        "customer": _cliente(resp, cpf, matricula.aluno), "billingType": "BOLETO",
        "installmentCount": len(cobrancas), "installmentValue": _numero(cobrancas[0].valor_liquido),
        "dueDate": cobrancas[0].vencimento.isoformat(),
        "description": f"Mensalidade {matricula.ano_letivo} — {matricula.aluno.nome}"[:500],
        "externalReference": f"matricula-{matricula.pk}",
    }
    if cfg["multa_percentual"]:  # depois do vencimento o boleto cobra a mesma multa e os mesmos juros do Financeiro
        corpo["fine"] = {"value": float(cfg["multa_percentual"])}
    if cfg["juros_mensal_percentual"]:
        corpo["interest"] = {"value": float(cfg["juros_mensal_percentual"])}
    primeira = _requisitar("POST", "/payments", json=corpo)
    parcelamento = primeira.get("installment")
    if not parcelamento:
        raise RuntimeError("Asaas não devolveu o identificador do parcelamento")
    parcelas = _requisitar("GET", f"/installments/{parcelamento}/payments?limit=100").get("data") or []
    parcelas.sort(key=lambda p: p["dueDate"])
    if [p["dueDate"] for p in parcelas] != [c.vencimento.isoformat() for c in cobrancas]:
        raise RuntimeError("Os vencimentos criados no Asaas não batem com as mensalidades: "
                           f"{[p['dueDate'] for p in parcelas]}")
    for c, p in zip(cobrancas, parcelas):
        c.asaas_pagamento_id, c.asaas_parcelamento_id = p["id"], parcelamento
        c.boleto_url = p.get("bankSlipUrl") or p.get("invoiceUrl") or ""
        c.save(update_fields=["asaas_pagamento_id", "asaas_parcelamento_id", "boleto_url"])
    return len(cobrancas)


def baixar_pdf(parcelamento):
    """Bytes do PDF do carnê (GET /installments/{id}/paymentBook)."""
    r = requests.get(_base() + f"/installments/{parcelamento}/paymentBook", timeout=60,
                     headers=_cabecalhos(accept="application/pdf"))
    if r.status_code >= 400:
        raise RuntimeError(f"Asaas {r.status_code}: {r.text[:300]}")
    return r.content


def cancelar_boleto(cobranca):
    """Apaga a parcela no Asaas (a cobrança foi paga por outro meio ou cancelada). Nunca levanta erro."""
    if not configurado() or not cobranca.asaas_pagamento_id:
        return
    try:
        _requisitar("DELETE", f"/payments/{cobranca.asaas_pagamento_id}")
    except Exception:
        log.exception("Não foi possível cancelar o boleto %s no Asaas (cobrança %s)", cobranca.asaas_pagamento_id, cobranca.pk)


def _token_valido(recebido):
    esperado = settings.ASAAS_WEBHOOK_TOKEN
    return bool(esperado) and hmac.compare_digest((recebido or "").encode(), esperado.encode())


@csrf_exempt
@require_POST
def webhook(request):
    """O Asaas chama aqui quando um boleto do carnê é pago: confere na API e dá a baixa na mensalidade."""
    if not _token_valido(request.headers.get("asaas-access-token")):
        return HttpResponseForbidden()
    try:
        dados = json.loads(request.body)
    except ValueError:
        return HttpResponse(status=400)
    if not isinstance(dados, dict) or dados.get("event") not in ("PAYMENT_RECEIVED", "PAYMENT_CONFIRMED"):
        return HttpResponse("ignorado")
    id_pagamento = str((dados.get("payment") or {}).get("id", ""))
    from .models import Cobranca
    c = Cobranca.objects.select_related("matricula__aluno").filter(asaas_pagamento_id=id_pagamento).first() if id_pagamento else None
    if c is None:
        return HttpResponse("desconhecida")  # outras cobranças da conta Asaas não são do carnê
    if not c.aberta:
        if c.forma_pagamento != Cobranca.Forma.BOLETO:
            from pre_matriculas.mercadopago import _avisar_direcao
            _avisar_direcao(f"Boleto pago de cobrança já fechada – {c.descricao}",
                            f"O boleto da cobrança '{c.descricao}' de {c.matricula.aluno.nome} foi pago no Asaas, mas ela já "
                            f"estava {c.get_situacao_display().lower()} no Financeiro. Confira e devolva se for o caso.\n")
        return HttpResponse("ok")
    try:
        pagamento = _requisitar("GET", f"/payments/{id_pagamento}")
    except Exception:
        log.exception("Webhook do Asaas: erro ao consultar o pagamento %s", id_pagamento)
        return HttpResponse(status=502)  # o Asaas tenta de novo
    if pagamento.get("status") not in ("RECEIVED", "CONFIRMED"):
        return HttpResponse("ignorado")
    try:
        quando = date.fromisoformat(pagamento.get("paymentDate") or pagamento.get("clientPaymentDate") or "")
    except ValueError:
        quando = timezone.localdate()
    resp = c.matricula.aluno.contratante
    c.registrar_pagamento(quando, Cobranca.Forma.BOLETO, observacoes="Pago por boleto (carnê Asaas).",
                          pagador_nome=resp.nome if resp else "", pagador_documento=(resp.cpf if resp else "")[:18],
                          detalhe=f"Boleto Asaas {id_pagamento}")
    return HttpResponse("ok")
