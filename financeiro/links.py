"""Links de pagamento (PIX e cartão pelo Mercado Pago): geração, ligação com as mensalidades e envio por e-mail."""
import logging
from datetime import timedelta

from django.conf import settings
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from core.emails import enviar
from pre_matriculas import mercadopago

from .models import Cobranca, LinkPagamento

log = logging.getLogger(__name__)


def gerar_pix(link):
    """Cria (ou renova) o PIX do link. Devolve True se o link tem um PIX vigente."""
    if link.status != LinkPagamento.Status.ABERTO or not mercadopago.configurado():
        return link.pix_vigente
    if link.pix_vigente:
        return True
    expira = timezone.now() + timedelta(days=1)
    chave = f"link-{link.pk}-{int(expira.timestamp())}-{link.valor}"
    try:
        id_order, url, qr = mercadopago.criar_order_pix(
            valor=f"{link.valor:.2f}", referencia=link.referencia, chave=chave, expiracao=mercadopago._duracao(expira),
            descricao=link.descricao[:120], email=link.pagador_email or f"pagador+lp{link.pk}@margaretschool.com.br")
    except Exception:
        log.exception("Falha ao criar o PIX do link de pagamento %s", link.pk)
        return False
    link.pix_order_id, link.cobranca_url, link.pix_copia_cola, link.pix_expira_em = id_order, url, qr, expira
    link.save(update_fields=["pix_order_id", "cobranca_url", "pix_copia_cola", "pix_expira_em"])
    return True


def gerar_cartao(link, base_url):
    """Cria (ou renova) a order de cartão do link. Devolve True se o link tem um checkout de cartão vigente."""
    if not link.aceita_cartao or link.status != LinkPagamento.Status.ABERTO or not mercadopago.configurado():
        return link.cartao_vigente
    if link.cartao_vigente:
        return True
    expira = timezone.now() + timedelta(days=29)
    valor = f"{link.valor:.2f}"
    chave = f"linkc-{link.pk}-{int(expira.timestamp())}-{valor}-{link.max_parcelas}-{link.sem_juros_ate}"
    retorno = base_url + reverse("link_pagamento_publico", args=[link.token])
    try:
        id_order, url = mercadopago.criar_order_cartao(
            valor=valor, referencia=link.referencia + "-C", chave=chave, retorno=retorno, descricao=link.descricao[:120],
            email=link.pagador_email or f"pagador+lp{link.pk}@margaretschool.com.br",
            max_parcelas=link.max_parcelas, sem_juros_ate=link.sem_juros_ate)
    except Exception:
        log.exception("Falha ao criar o checkout de cartão do link de pagamento %s", link.pk)
        return False
    link.cartao_order_id, link.cartao_url, link.cartao_expira_em = id_order, url, expira
    link.save(update_fields=["cartao_order_id", "cartao_url", "cartao_expira_em"])
    return True


def preparar_link(link, base_url):
    """Gera PIX e cartão. True só se tudo o que o link oferece foi gerado."""
    pix_ok = gerar_pix(link)
    return pix_ok and (gerar_cartao(link, base_url) if link.aceita_cartao else True)


def url_publica(link, base_url):
    return base_url + reverse("link_pagamento_publico", args=[link.token])


# ---------- mensalidades ----------

def responsavel_com_email(aluno):
    """Responsável que recebe a cobrança: o contratante; se ele não tem e-mail, outro responsável que tenha."""
    contratante = aluno.contratante
    if contratante and contratante.email:
        return contratante
    return next((r for r in aluno.responsaveis.all() if r.email), None)


def link_da_cobranca(cobranca, usuario=None):
    """Link aberto da cobrança com o valor de hoje (multa e juros incluídos). Reaproveita o existente se o valor é o mesmo."""
    multa, juros = cobranca.calcular_encargos()
    valor = cobranca.valor_liquido + multa + juros
    abertos = list(cobranca.links_pagamento.filter(status=LinkPagamento.Status.ABERTO))
    for link in abertos:
        if link.valor == valor:
            return link
    for link in abertos:  # valor mudou (atraso, desconto): o link velho deixa de ser oferecido
        link.status = LinkPagamento.Status.CANCELADO
        link.save(update_fields=["status"])
    resp = responsavel_com_email(cobranca.matricula.aluno)
    return LinkPagamento.objects.create(
        cobranca=cobranca, descricao=f"{cobranca.descricao} — {cobranca.matricula.aluno.nome}"[:120], valor=valor,
        multa=multa, juros=juros, pagador_nome=resp.nome if resp else "", pagador_email=resp.email if resp else "",
        aceita_cartao=True, criado_por=usuario if getattr(usuario, "pk", None) else None)


def enviar_link_por_email(cobranca, base_url, usuario=None, repetir=True):
    """Gera o link da cobrança e manda ao responsável. Devolve (ok, destino_ou_motivo)."""
    resp = responsavel_com_email(cobranca.matricula.aluno)
    if resp is None:
        return False, f"{cobranca.matricula.aluno.nome} não tem responsável com e-mail cadastrado."
    link = link_da_cobranca(cobranca, usuario)
    if not repetir and link.email_enviado_em:
        return False, "já enviado"
    preparar_link(link, base_url)
    url = url_publica(link, base_url)
    escola = settings.ESCOLA["nome"]
    aluno = cobranca.matricula.aluno.nome
    venc = cobranca.vencimento.strftime("%d/%m/%Y")
    valor = f"R$ {link.valor:.2f}".replace(".", ",")
    texto = (f"Olá, {resp.nome}!\n\n{cobranca.descricao} de {aluno} — vencimento {venc}.\nValor: {valor}\n\n"
             f"Pague pelo link (PIX, cartão de crédito ou débito):\n{url}\n\n"
             f"Se já pagou, desconsidere este e-mail.\n\n{escola}")
    html = (f"<p>Olá, <strong>{escape(resp.nome)}</strong>!</p>"
            f"<p>{escape(cobranca.descricao)} de <strong>{escape(aluno)}</strong> — vencimento {venc}.<br>Valor: <strong>{valor}</strong></p>"
            f'<p><a href="{url}" style="background:#007CFC;color:#fff;padding:12px 22px;border-radius:10px;'
            f'text-decoration:none;font-weight:bold">Pagar agora</a></p>'
            f"<p>Você pode pagar por PIX, cartão de crédito ou débito.</p>"
            f'<p style="color:#666">Se já pagou, desconsidere este e-mail.<br>{escape(escola)}</p>')
    try:
        enviar(f"{cobranca.descricao} – {aluno}", texto, html, [resp.email])
    except Exception:
        log.exception("Falha ao enviar o link da cobrança %s", cobranca.pk)
        return False, "Não foi possível enviar o e-mail agora. Tente de novo em instantes."
    link.email_enviado_em, link.email_enviado_para = timezone.now(), resp.email
    link.save(update_fields=["email_enviado_em", "email_enviado_para"])
    return True, resp.email


def enviar_em_lote(cobrancas, base_url, usuario=None):
    r = {"enviados": 0, "ja_enviados": 0, "sem_email": 0, "falhas": 0, "nomes_sem_email": []}
    for c in cobrancas:
        ok, detalhe = enviar_link_por_email(c, base_url, usuario, repetir=False)
        if ok:
            r["enviados"] += 1
        elif detalhe == "já enviado":
            r["ja_enviados"] += 1
        elif "não tem responsável" in detalhe:
            r["sem_email"] += 1
            r["nomes_sem_email"].append(c.matricula.aluno.nome)
        else:
            r["falhas"] += 1
    return r


def baixar_cobranca(link, cartao):
    """Chamado pelo webhook quando o link de uma cobrança é pago: registra o pagamento no Financeiro.
    Devolve False se a cobrança já não estava em aberto (pagamento em duplicidade ou cobrança cancelada)."""
    c = link.cobranca
    if c is None:
        return True
    c.refresh_from_db()
    if not c.aberta:
        return False
    c.registrar_pagamento(timezone.localdate(), Cobranca.Forma.CARTAO if cartao else Cobranca.Forma.PIX,
                          multa=link.multa, juros=link.juros, observacoes="Pago pelo link de pagamento.")
    return True
