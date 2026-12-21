"""Cobrança da taxa de matrícula pelo Mercado Pago (PIX) e baixa automática pelo webhook.

Sem MERCADOPAGO_ACCESS_TOKEN nada disso é usado: o sistema cai no PIX estático com confirmação manual.

Fluxo: ao aceitar o pedido, criamos um pagamento PIX (POST /v1/payments) e guardamos o "copia e cola".
Quando o PIX é pago, o Mercado Pago avisa o webhook; ele só dá a baixa depois de consultar o pagamento na
API (status "approved") — então uma notificação falsa não consegue marcar nada como pago.
"""
import hashlib
import hmac
import json
import logging
import uuid
from datetime import timedelta

import requests
from django.conf import settings
from django.http import HttpResponse, HttpResponseForbidden
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

log = logging.getLogger(__name__)
BASE = "https://api.mercadopago.com"
TEMPO_LIMITE = 10
FORMA = "mercadopago-pix"


class ErroApi(RuntimeError):
    def __init__(self, status, texto=""):
        super().__init__(f"Mercado Pago {status}: {texto[:300]}")
        self.status = status


def configurado():
    return bool(settings.MERCADOPAGO_ACCESS_TOKEN)


def _requisitar(metodo, caminho, idempotencia=None, **kwargs):
    cabecalhos = {"Authorization": f"Bearer {settings.MERCADOPAGO_ACCESS_TOKEN}",
                  "Content-Type": "application/json", "User-Agent": "MargaretSchool/1.0"}
    if metodo != "GET":
        cabecalhos["X-Idempotency-Key"] = idempotencia or str(uuid.uuid4())
    resposta = requests.request(metodo, BASE + caminho, headers=cabecalhos, timeout=TEMPO_LIMITE, **kwargs)
    if resposta.status_code >= 400:
        raise ErroApi(resposta.status_code, resposta.text)
    return resposta.json()


def _digitos(texto):
    return "".join(c for c in texto or "" if c.isdigit())


def _vencimento(solicitacao):
    """O PIX vence junto com a reserva da vaga (o Mercado Pago exige entre 30 minutos e 30 dias)."""
    agora = timezone.now()
    alvo = solicitacao.reserva_expira_em or agora + timedelta(hours=48)
    alvo = min(max(alvo, agora + timedelta(minutes=35)), agora + timedelta(days=29))
    return timezone.localtime(alvo).isoformat(timespec="milliseconds")


def criar_cobranca_pix(solicitacao):
    """Cria o pagamento PIX e guarda id, link e copia e cola. Devolve True se deu certo."""
    if not configurado() or not solicitacao.aguardando_pagamento:
        return False
    nome = (solicitacao.nome_responsavel or "").split()
    pagador = {
        "email": solicitacao.email or f"pagador+{solicitacao.protocolo.lower()}@margaretschool.com.br",
        "first_name": nome[0] if nome else "Responsável",
        "last_name": " ".join(nome[1:]) or "-",
    }
    cpf = _digitos(solicitacao.cpf_responsavel)
    if len(cpf) == 11:
        pagador["identification"] = {"type": "CPF", "number": cpf}
    corpo = {
        "transaction_amount": float(solicitacao.taxa_valor), "payment_method_id": "pix",
        "description": f"Taxa de matrícula {solicitacao.link.ano_letivo.ano} — {solicitacao.nome_crianca}",
        "external_reference": solicitacao.protocolo, "date_of_expiration": _vencimento(solicitacao),
        "payer": pagador,
    }
    # Mesma chave para a mesma reserva: se a chamada for repetida, o Mercado Pago não cria outra cobrança.
    chave = f"matricula-{solicitacao.pk}-{int((solicitacao.reserva_expira_em or timezone.now()).timestamp())}"
    try:
        pagamento = _requisitar("POST", "/v1/payments", idempotencia=chave, json=corpo)
        dados = (pagamento.get("point_of_interaction") or {}).get("transaction_data") or {}
        copia = dados.get("qr_code", "")
        if not pagamento.get("id") or not copia:
            raise ErroApi(200, "resposta sem id ou qr_code")
    except Exception:
        log.exception("Falha ao criar a cobrança no Mercado Pago (pedido %s)", solicitacao.pk)
        return False
    solicitacao.cobranca_id = str(pagamento["id"])
    solicitacao.cobranca_url = dados.get("ticket_url", "")
    solicitacao.pix_copia_cola = copia
    solicitacao.save(update_fields=["cobranca_id", "cobranca_url", "pix_copia_cola"])
    return True


def limpar_cobranca(solicitacao):
    """Esquece a cobrança anterior (vencida) para que uma nova seja criada."""
    solicitacao.cobranca_id = solicitacao.cobranca_url = solicitacao.pix_copia_cola = ""
    solicitacao.save(update_fields=["cobranca_id", "cobranca_url", "pix_copia_cola"])


def assinatura_valida(request, id_dado):
    """Confere o cabeçalho x-signature (HMAC-SHA256 de "id:<id>;request-id:<x-request-id>;ts:<ts>;")."""
    segredo = settings.MERCADOPAGO_WEBHOOK_SECRET
    partes = dict(p.strip().split("=", 1) for p in request.headers.get("x-signature", "").split(",") if "=" in p)
    ts, recebida = partes.get("ts"), partes.get("v1")
    if not (segredo and ts and recebida):
        return False
    manifesto = ""
    if id_dado:
        manifesto += f"id:{str(id_dado).lower()};"
    if request.headers.get("x-request-id"):
        manifesto += f"request-id:{request.headers['x-request-id']};"
    manifesto += f"ts:{ts};"
    esperada = hmac.new(segredo.encode(), manifesto.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(esperada, recebida)


@csrf_exempt
@require_POST
def webhook(request):
    """O Mercado Pago chama aqui quando um pagamento muda. Se o PIX foi aprovado, dá a baixa e avisa direção e família."""
    try:
        corpo = json.loads(request.body or b"{}")
    except ValueError:
        return HttpResponse(status=400)
    if not isinstance(corpo, dict):
        return HttpResponse(status=400)
    id_pagamento = str(request.GET.get("data.id") or (corpo.get("data") or {}).get("id") or "")
    tipo = request.GET.get("type") or corpo.get("type") or ""
    if settings.MERCADOPAGO_WEBHOOK_SECRET:
        if not assinatura_valida(request, request.GET.get("data.id") or id_pagamento):
            return HttpResponseForbidden()
    else:
        log.warning("MERCADOPAGO_WEBHOOK_SECRET não definido: confiando só na consulta à API do Mercado Pago.")
    if tipo != "payment" or not id_pagamento.isdigit() or not configurado():
        return HttpResponse("ignorado")

    from .avisos import avisar_pagamento_recebido
    from .models import SolicitacaoPreMatricula as S

    try:
        pagamento = _requisitar("GET", f"/v1/payments/{id_pagamento}")
    except ErroApi as erro:
        if erro.status == 404:
            return HttpResponse("desconhecida")
        log.exception("Webhook do Mercado Pago: erro ao consultar o pagamento %s", id_pagamento)
        return HttpResponse(status=502)  # o Mercado Pago tenta de novo mais tarde
    except requests.RequestException:
        log.exception("Webhook do Mercado Pago: sem resposta ao consultar o pagamento %s", id_pagamento)
        return HttpResponse(status=502)
    if pagamento.get("status") != "approved":
        return HttpResponse("ignorado")
    solicitacao = S.objects.select_related("link__ano_letivo", "turma_desejada").filter(
        cobranca_id=str(pagamento.get("id", ""))).first()
    if solicitacao is None:
        log.warning("Webhook do Mercado Pago para pagamento desconhecido: %s", id_pagamento)
        return HttpResponse("desconhecida")
    if solicitacao.pagamento_status == S.Pagamento.PAGO:
        return HttpResponse("ok")
    if float(pagamento.get("transaction_amount") or 0) + 0.005 < float(solicitacao.taxa_valor):
        log.error("Pagamento %s aprovado com valor menor que a taxa do pedido %s", id_pagamento, solicitacao.pk)
        return HttpResponse("valor divergente")
    reserva_vencida = not solicitacao.reserva_ativa
    solicitacao.pagamento_status = S.Pagamento.PAGO
    solicitacao.pago_em = timezone.now()
    solicitacao.pagamento_forma = FORMA
    solicitacao.save(update_fields=["pagamento_status", "pago_em", "pagamento_forma"])
    avisar_pagamento_recebido(solicitacao, request, reserva_vencida)
    return HttpResponse("ok")
