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
        pagador_documento=(resp.cpf if resp else "")[:18],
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


def baixar_cobranca(link, cartao, order_id=""):
    """Chamado pelo webhook quando o link de uma cobrança é pago: registra o pagamento no Financeiro.
    Devolve False se a cobrança já não estava em aberto (pagamento em duplicidade ou cobrança cancelada)."""
    c = link.cobranca
    if c is None:
        return True
    c.refresh_from_db()
    if not c.aberta:
        return False
    c.registrar_pagamento(timezone.localdate(), Cobranca.Forma.CARTAO if cartao else Cobranca.Forma.PIX,
                          multa=link.multa, juros=link.juros, observacoes="Pago pelo link de pagamento.",
                          pagador_nome=link.pagador_nome, pagador_documento=link.pagador_documento,
                          detalhe=f"Link de pagamento {link.referencia} · order Mercado Pago {order_id}")
    return True


# ---------- taxa de matrícula das pré-matrículas ----------

def link_da_solicitacao(solicitacao, usuario=None):
    """Link aberto que cobra a taxa de matrícula do pedido (PIX, cartão de crédito e débito)."""
    existente = solicitacao.links_pagamento.filter(status=LinkPagamento.Status.ABERTO, valor=solicitacao.taxa_valor).first()
    if existente:
        return existente
    solicitacao.links_pagamento.filter(status=LinkPagamento.Status.ABERTO).update(status=LinkPagamento.Status.CANCELADO)
    return LinkPagamento.objects.create(
        solicitacao=solicitacao, valor=solicitacao.taxa_valor, aceita_cartao=True,
        descricao=f"Taxa de matrícula {solicitacao.link.ano_letivo.ano} — {solicitacao.nome_crianca}"[:120],
        pagador_nome=solicitacao.nome_responsavel, pagador_email=solicitacao.email,
        pagador_documento=solicitacao.cpf_responsavel[:18], criado_por=usuario if getattr(usuario, "pk", None) else None)


def baixar_solicitacao(link, request, forma, order_id):
    """Chamado pelo webhook quando o link de um pedido é pago: marca a taxa do pedido como paga e avisa."""
    from pre_matriculas.avisos import avisar_pagamento_recebido
    from pre_matriculas.models import SolicitacaoPreMatricula as S
    s = link.solicitacao
    if s is None or s.pagamento_status == S.Pagamento.PAGO:
        return
    reserva_vencida = s.aceita and not s.reserva_ativa
    s.pagamento_status, s.pago_em, s.pagamento_forma = S.Pagamento.PAGO, timezone.now(), f"mercadopago-{forma}"
    s.taxa_valor = link.valor  # o que foi pago é o que consta no pedido (a reserva pode ter valor diferente da taxa padrão)
    s.save(update_fields=["pagamento_status", "pago_em", "pagamento_forma", "taxa_valor"])
    avisar_pagamento_recebido(s, request, reserva_vencida)


def enviar_comprovante(cobranca):
    """E-mail ao responsável com os dados do pagamento e, se existir, a nota fiscal em anexo. Devolve (ok, destino_ou_motivo)."""
    aluno = cobranca.matricula.aluno
    resp = responsavel_com_email(aluno)
    if resp is None:
        return False, f"{aluno.nome} não tem responsável com e-mail cadastrado."
    escola = settings.ESCOLA["nome"]
    valor = f"R$ {cobranca.valor_pago:.2f}".replace(".", ",")
    pagou = cobranca.pagador_nome or resp.nome
    linhas = [("Aluno", aluno.nome), ("Referente a", cobranca.descricao), ("Valor pago", valor),
              ("Data", cobranca.data_pagamento.strftime("%d/%m/%Y")), ("Forma", cobranca.get_forma_pagamento_display()),
              ("Pago por", pagou), ("Recibo nº", cobranca.recibo_numero)]
    anexos = []
    if cobranca.nota_fiscal:
        try:
            with cobranca.nota_fiscal.open("rb") as arquivo:
                nome = cobranca.nota_fiscal.name.rsplit("/", 1)[-1]
                tipo = "application/pdf" if nome.lower().endswith(".pdf") else "application/octet-stream"
                anexos.append((nome, arquivo.read(), tipo))
        except OSError:
            log.exception("Não foi possível abrir a nota fiscal da cobrança %s", cobranca.pk)
    texto = (f"Olá, {resp.nome}!\n\nConfirmamos o pagamento abaixo.\n\n" + "\n".join(f"{k}: {v}" for k, v in linhas)
             + ("\n\nA nota fiscal segue em anexo." if anexos else "") + f"\n\nObrigado!\n{escola}")
    tabela = "".join(f"<tr><td style='padding:2px 12px 2px 0;color:#666'>{escape(k)}</td><td><strong>{escape(str(v))}</strong></td></tr>"
                     for k, v in linhas)
    html = (f"<p>Olá, <strong>{escape(resp.nome)}</strong>!</p><p>Confirmamos o pagamento abaixo.</p><table>{tabela}</table>"
            + ("<p>A nota fiscal segue em anexo.</p>" if anexos else "") + f'<p style="color:#666">Obrigado!<br>{escape(escola)}</p>')
    try:
        enviar(f"Comprovante de pagamento – {escola}", texto, html, [resp.email], anexos=anexos)
    except Exception:
        log.exception("Falha ao enviar o comprovante da cobrança %s", cobranca.pk)
        return False, "Não foi possível enviar o e-mail agora. Tente de novo em instantes."
    return True, resp.email
