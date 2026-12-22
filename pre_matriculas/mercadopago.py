"""Cobrança da taxa de matrícula pelo Mercado Pago (PIX) e baixa automática pelo webhook.

Sem MERCADOPAGO_ACCESS_TOKEN nada disso é usado: o sistema cai no PIX estático com confirmação manual.

Usa a API de Orders do Mercado Pago (a de Payments, /v1/payments, está sendo descontinuada).

Fluxo: ao aceitar o pedido, criamos uma order com um pagamento PIX (POST /v1/orders) e guardamos o
"copia e cola". Quando o PIX é pago, o Mercado Pago avisa o webhook (tipo "order"); ele só dá a baixa depois
de consultar a order na API (status "processed") — então uma notificação falsa não consegue marcar nada como pago.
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
    """O PIX vence junto com a reserva da vaga."""
    return _duracao(solicitacao.reserva_expira_em)


def _duracao(alvo=None):
    """Duração ISO 8601 até `alvo` (o Mercado Pago aceita de 30 minutos a 30 dias; aqui 35 min a 29 dias)."""
    agora = timezone.now()
    alvo = alvo or agora + timedelta(hours=48)
    minutos = int((min(max(alvo, agora + timedelta(minutes=35)), agora + timedelta(days=29)) - agora).total_seconds() // 60)
    dias, resto = divmod(minutos, 1440)
    return f"P{dias}DT{resto // 60}H{resto % 60}M"


def _dados_pix(order):
    pagamentos = (order.get("transactions") or {}).get("payments") or [{}]
    return pagamentos[0].get("payment_method") or {}


def criar_order_pix(*, valor, referencia, descricao, email, expiracao, chave):
    """Cria uma order com pagamento PIX. Devolve (id, ticket_url, qr_code); levanta exceção se falhar."""
    corpo = {
        "type": "online", "processing_mode": "automatic", "total_amount": valor,
        "external_reference": referencia, "description": descricao,
        "payer": {"email": email},
        "transactions": {"payments": [{
            "amount": valor, "payment_method": {"id": "pix", "type": "bank_transfer"},
            "expiration_time": expiracao,
        }]},
    }
    order = _requisitar("POST", "/v1/orders", idempotencia=chave, json=corpo)
    dados = _dados_pix(order)
    if order.get("id") and not dados.get("qr_code"):  # processamento assíncrono: tenta ler de novo
        order = _requisitar("GET", f"/v1/orders/{order['id']}")
        dados = _dados_pix(order)
    if not order.get("id") or not dados.get("qr_code"):
        raise ErroApi(200, "resposta sem id ou qr_code")
    return str(order["id"]), dados.get("ticket_url", ""), dados["qr_code"]


def criar_order_cartao(*, valor, referencia, descricao, email, retorno, max_parcelas, sem_juros_ate, chave):
    """Cria uma order do Checkout Pro só para cartões. Devolve (id, checkout_url); levanta exceção se falhar.

    O comprador digita o cartão na página do Mercado Pago (o site nunca vê os dados do cartão).
    `sem_juros_ate` > 0: a escola assume os juros até essa parcela; 0: os juros do parcelamento ficam com a família.
    """
    pagamento = {
        "max_installments": max_parcelas,
        # só cartões (crédito, débito e pré-pago): PIX já tem o QR Code na própria página do link
        "not_allowed_types": ["bank_transfer", "ticket", "atm", "account_money", "digital_currency"],
        "installments": {"interest_free": (
            {"type": "range", "values": [1, sem_juros_ate]} if sem_juros_ate > 1 else {"type": "none"})},
    }
    corpo = {
        "type": "online", "processing_mode": "manual", "total_amount": valor,
        "external_reference": referencia, "description": descricao, "expiration_time": "P30D",
        "payer": {"email": email},
        "items": [{"title": descricao[:256], "unit_price": valor, "quantity": 1}],
        "config": {"online": {"success_url": retorno, "failure_url": retorno, "pending_url": retorno,
                              "auto_return": "approved"},
                   "payment_method": pagamento},
    }
    order = _requisitar("POST", "/v1/orders", idempotencia=chave, json=corpo)
    if not order.get("id") or not order.get("checkout_url"):
        raise ErroApi(200, "resposta sem id ou checkout_url")
    return str(order["id"]), order["checkout_url"]


def criar_cobranca_pix(solicitacao):
    """Cria a order com pagamento PIX e guarda id, link e copia e cola. Devolve True se deu certo."""
    if not configurado() or not solicitacao.aguardando_pagamento:
        return False
    valor = f"{solicitacao.taxa_valor:.2f}"
    # Mesma chave para a mesma reserva: se a chamada for repetida, o Mercado Pago não cria outra cobrança.
    chave = f"matricula-{solicitacao.pk}-{int((solicitacao.reserva_expira_em or timezone.now()).timestamp())}-{valor}"
    try:
        id_order, url, qr_code = criar_order_pix(
            valor=valor, referencia=solicitacao.protocolo, chave=chave, expiracao=_vencimento(solicitacao),
            descricao=f"Taxa de matrícula {solicitacao.link.ano_letivo.ano} — {solicitacao.nome_crianca}",
            email=solicitacao.email or f"pagador+{solicitacao.protocolo.lower()}@margaretschool.com.br")
    except Exception:
        log.exception("Falha ao criar a cobrança no Mercado Pago (pedido %s)", solicitacao.pk)
        return False
    solicitacao.cobranca_id = id_order
    solicitacao.cobranca_url = url
    solicitacao.pix_copia_cola = qr_code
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
    """O Mercado Pago chama aqui quando uma order muda. Se o PIX foi pago, dá a baixa e avisa direção e família."""
    try:
        corpo = json.loads(request.body or b"{}")
    except ValueError:
        return HttpResponse(status=400)
    if not isinstance(corpo, dict):
        return HttpResponse(status=400)
    id_order = str(request.GET.get("data.id") or (corpo.get("data") or {}).get("id") or "")
    tipo = request.GET.get("type") or corpo.get("type") or ""
    if settings.MERCADOPAGO_WEBHOOK_SECRET:
        if not assinatura_valida(request, request.GET.get("data.id") or id_order):
            return HttpResponseForbidden()
    else:
        log.warning("MERCADOPAGO_WEBHOOK_SECRET não definido: confiando só na consulta à API do Mercado Pago.")
    if tipo != "order" or not (id_order.isalnum() and id_order.upper().startswith("ORD")) or not configurado():
        return HttpResponse("ignorado")

    from .avisos import avisar_pagamento_recebido
    from .models import SolicitacaoPreMatricula as S

    try:
        order = _requisitar("GET", f"/v1/orders/{id_order}")
    except ErroApi as erro:
        if erro.status == 404:
            return HttpResponse("desconhecida")
        log.exception("Webhook do Mercado Pago: erro ao consultar a order %s", id_order)
        return HttpResponse(status=502)  # o Mercado Pago tenta de novo mais tarde
    except requests.RequestException:
        log.exception("Webhook do Mercado Pago: sem resposta ao consultar a order %s", id_order)
        return HttpResponse(status=502)
    if order.get("status") != "processed":  # action_required, expired, canceled, failed...: nada a fazer
        return HttpResponse("ignorado")
    if str(order.get("external_reference", "")).startswith("LP-"):
        return _baixa_link_pagamento(order, id_order, request)
    solicitacao = S.objects.select_related("link__ano_letivo", "turma_desejada").filter(
        cobranca_id__iexact=str(order.get("id", ""))).first()
    if solicitacao is None or order.get("external_reference") != solicitacao.protocolo:
        log.warning("Webhook do Mercado Pago para order desconhecida: %s", id_order)
        return HttpResponse("desconhecida")
    if solicitacao.pagamento_status == S.Pagamento.PAGO:
        return HttpResponse("ok")
    try:
        pago = float(order.get("total_paid_amount") or 0)
    except ValueError:
        pago = 0.0
    if pago + 0.005 < float(solicitacao.taxa_valor):
        log.error("Order %s processada com valor menor que a taxa do pedido %s", id_order, solicitacao.pk)
        return HttpResponse("valor divergente")
    reserva_vencida = not solicitacao.reserva_ativa
    solicitacao.pagamento_status = S.Pagamento.PAGO
    solicitacao.pago_em = timezone.now()
    solicitacao.pagamento_forma = FORMA
    solicitacao.save(update_fields=["pagamento_status", "pago_em", "pagamento_forma"])
    avisar_pagamento_recebido(solicitacao, request, reserva_vencida)
    return HttpResponse("ok")


def _baixa_link_pagamento(order, id_order, request):
    """Order de um link de pagamento avulso (financeiro.LinkPagamento), por PIX ou cartão: confere e dá a baixa."""
    from django.db.models import Q

    from financeiro.models import LinkPagamento as L
    id_ = str(order.get("id", ""))
    link = L.objects.filter(Q(pix_order_id__iexact=id_) | Q(cartao_order_id__iexact=id_)).first()
    if link is None or order.get("external_reference") not in (link.referencia, link.referencia + "-C"):
        log.warning("Webhook do Mercado Pago para order desconhecida: %s", id_order)
        return HttpResponse("desconhecida")
    cartao = link.cartao_order_id.lower() == id_.lower()
    forma = "cartão de crédito" if cartao else "PIX"
    if link.status == L.Status.PAGO:
        if link.pago_order_id.lower() != id_.lower():  # a pessoa pagou por PIX e também pelo cartão
            _avisar_direcao(f"Pagamento em duplicidade – {link.descricao}",
                            f"O link '{link.descricao}' já tinha sido pago ({link.pago_forma}) e recebeu outro pagamento "
                            f"por {forma} (order {id_}). Devolva um deles pelo painel do Mercado Pago.\n")
        return HttpResponse("ok")
    try:
        pago = float(order.get("total_paid_amount") or 0)
    except ValueError:
        pago = 0.0
    if pago + 0.005 < float(link.valor):  # com juros de parcelamento pagos pela família, o total pago é maior
        log.error("Order %s processada com valor menor que o link %s", id_order, link.pk)
        return HttpResponse("valor divergente")
    from financeiro import links as financeiro_links
    if not financeiro_links.baixar_cobranca(link, cartao, id_):  # a mensalidade já estava paga ou foi cancelada
        _avisar_direcao(f"Pagamento recebido para cobrança já fechada – {link.descricao}",
                        f"O link '{link.descricao}' foi pago por {forma} (order {id_}), mas a cobrança no Financeiro "
                        f"não está mais em aberto. Confira e, se for o caso, devolva o valor pelo painel do Mercado Pago.\n")
    link.status = L.Status.PAGO
    link.pago_em = timezone.now()
    link.valor_pago = pago
    link.pago_order_id = id_
    link.pago_forma = forma
    link.save(update_fields=["status", "pago_em", "valor_pago", "pago_order_id", "pago_forma"])
    if link.solicitacao_id:  # taxa de matrícula de um pedido: a baixa é do pedido; o Financeiro recebe quando a matrícula for criada
        financeiro_links.baixar_solicitacao(link, request, "cartao" if cartao else "pix", id_)
    _avisar_direcao(f"Pagamento recebido – {link.descricao}",
                    f"Pagamento recebido pelo link avulso.\n\n{link.descricao}\nForma: {forma}\n"
                    f"Valor pago: R$ {pago:.2f}\nPagador: {link.pagador_nome or 'não informado'}\n")
    return HttpResponse("ok")


def _avisar_direcao(assunto, texto):
    from django.utils.html import escape

    from core.emails import avisar, enderecos_da_direcao
    try:
        avisar(enderecos_da_direcao(), assunto, texto, "<p>" + escape(texto).replace("\n", "<br>") + "</p>")
    except Exception:
        log.exception("Falha ao avisar a direção: %s", assunto)
