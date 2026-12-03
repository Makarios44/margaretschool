"""Cobrança da taxa de matrícula pelo Asaas (PIX) e baixa automática pelo webhook.

Sem ASAAS_API_KEY nada disso é usado: o sistema cai no PIX estático com confirmação manual.
"""
import hmac
import json
import logging

import requests
from django.conf import settings
from django.http import HttpResponse, HttpResponseForbidden
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

log = logging.getLogger(__name__)
TEMPO_LIMITE = 10


def configurado():
    return bool(settings.ASAAS_API_KEY)


def _base():
    chave = settings.ASAAS_API_KEY
    sandbox = settings.ASAAS_SANDBOX if settings.ASAAS_SANDBOX is not None else "hmlg" in chave
    return "https://api-sandbox.asaas.com/v3" if sandbox else "https://api.asaas.com/v3"


def _requisitar(metodo, caminho, **kwargs):
    resposta = requests.request(
        metodo, _base() + caminho, timeout=TEMPO_LIMITE,
        headers={"access_token": settings.ASAAS_API_KEY, "User-Agent": "MargaretSchool/1.0",
                 "Content-Type": "application/json"}, **kwargs)
    if resposta.status_code >= 400:
        raise RuntimeError(f"Asaas {resposta.status_code}: {resposta.text[:300]}")
    return resposta.json()


def _digitos(texto):
    return "".join(c for c in texto or "" if c.isdigit())


def criar_cobranca_pix(solicitacao):
    """Cria cliente + cobrança PIX no Asaas e guarda id, link e copia e cola. Devolve True se deu certo."""
    if not configurado() or not solicitacao.aguardando_pagamento:
        return False
    try:
        cliente = _requisitar("POST", "/customers", json={
            "name": solicitacao.nome_responsavel, "cpfCnpj": _digitos(solicitacao.cpf_responsavel),
            "email": solicitacao.email or None, "mobilePhone": _digitos(solicitacao.telefone),
            "externalReference": solicitacao.protocolo, "notificationDisabled": True,
        })
        vencimento = timezone.localtime(solicitacao.reserva_expira_em).date()
        cobranca = _requisitar("POST", "/payments", json={
            "customer": cliente["id"], "billingType": "PIX", "value": float(solicitacao.taxa_valor),
            "dueDate": max(vencimento, timezone.localdate()).isoformat(),
            "description": f"Taxa de matrícula {solicitacao.link.ano_letivo.ano} — {solicitacao.nome_crianca}",
            "externalReference": solicitacao.protocolo,
        })
        qr = _requisitar("GET", f"/payments/{cobranca['id']}/pixQrCode")
    except Exception:
        log.exception("Falha ao criar a cobrança no Asaas (pedido %s)", solicitacao.pk)
        return False
    solicitacao.asaas_cobranca_id = cobranca["id"]
    solicitacao.asaas_url = cobranca.get("invoiceUrl", "")
    solicitacao.pix_copia_cola = qr.get("payload", "")
    solicitacao.save(update_fields=["asaas_cobranca_id", "asaas_url", "pix_copia_cola"])
    return True


def _token_valido(recebido):
    esperado = settings.ASAAS_WEBHOOK_TOKEN
    return bool(esperado) and hmac.compare_digest((recebido or "").encode(), esperado.encode())


@csrf_exempt
@require_POST
def webhook(request):
    """O Asaas chama aqui quando um PIX é pago. Marca o pedido como pago e avisa a direção e a família."""
    if not _token_valido(request.headers.get("asaas-access-token")):
        return HttpResponseForbidden()
    try:
        dados = json.loads(request.body)
    except ValueError:
        return HttpResponse(status=400)
    if dados.get("event") not in ("PAYMENT_RECEIVED", "PAYMENT_CONFIRMED"):
        return HttpResponse("ignorado")
    from .avisos import avisar_pagamento_recebido
    from .models import SolicitacaoPreMatricula as S

    id_cobranca = (dados.get("payment") or {}).get("id", "")
    solicitacao = S.objects.select_related("link__ano_letivo", "turma_desejada").filter(
        asaas_cobranca_id=id_cobranca).first() if id_cobranca else None
    if solicitacao is None:
        log.warning("Webhook do Asaas para cobrança desconhecida: %s", id_cobranca)
        return HttpResponse("desconhecida")
    if solicitacao.pagamento_status == S.Pagamento.PAGO:
        return HttpResponse("ok")
    reserva_vencida = not solicitacao.reserva_ativa
    solicitacao.pagamento_status = S.Pagamento.PAGO
    solicitacao.pago_em = timezone.now()
    solicitacao.pagamento_forma = "asaas-pix"
    solicitacao.save(update_fields=["pagamento_status", "pago_em", "pagamento_forma"])
    avisar_pagamento_recebido(solicitacao, request, reserva_vencida)
    return HttpResponse("ok")
