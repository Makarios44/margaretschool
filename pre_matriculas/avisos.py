"""Aviso por e-mail aos administradores quando uma família envia uma solicitação."""
from django.conf import settings
from django.urls import reverse
from django.utils import timezone

from core.emails import avisar, enderecos_dos_administradores


def notificar_solicitacao(request, solicitacao):
    destinatarios = enderecos_dos_administradores()
    tipo = "Rematrícula" if solicitacao.link.e_rematricula else "Pré-matrícula"
    url = request.build_absolute_uri(reverse("pre_matricula_analisar", args=[solicitacao.pk]))
    escola = settings.ESCOLA["nome"]
    texto = (
        f"{tipo} recebida pelo link online.\n\n"
        f"Criança: {solicitacao.nome_crianca}\n"
        f"Responsável: {solicitacao.nome_responsavel} ({solicitacao.telefone})\n"
        f"Ano letivo: {solicitacao.link.ano_letivo.ano}\n"
        f"Taxa de matrícula: {_taxa(solicitacao)}\n\n"
        f"Para analisar, entre no sistema e abra:\n{url}\n\n{escola}"
    )
    html = (
        f'<p><strong>{tipo}</strong> recebida pelo link online.</p>'
        f'<p>Criança: <strong>{_e(solicitacao.nome_crianca)}</strong><br>'
        f'Responsável: {_e(solicitacao.nome_responsavel)} ({_e(solicitacao.telefone)})<br>'
        f'Ano letivo: {solicitacao.link.ano_letivo.ano}<br>'
        f'Taxa de matrícula: {_e(_taxa(solicitacao))}</p>'
        f'<p><a href="{url}" style="background:#007CFC;color:#fff;padding:10px 18px;border-radius:10px;'
        f'text-decoration:none;font-weight:bold">Abrir e analisar</a></p><p style="color:#666">{_e(escola)}</p>'
    )
    avisar(destinatarios, f"{tipo} recebida – {solicitacao.nome_crianca}", texto, html)


def _taxa(solicitacao):
    if solicitacao.taxa_valor and solicitacao.taxa_valor > 0:
        valor = f"R$ {solicitacao.taxa_valor:.2f}".replace(".", ",")
        return f"{valor} — {solicitacao.get_pagamento_status_display().lower()}"
    return "sem cobrança"


def _e(valor):
    from django.utils.html import escape
    return escape(valor)


def confirmar_para_familia(solicitacao, request=None):
    """Confirmação ao responsável (se informou e-mail e o envio estiver configurado)."""
    if not solicitacao.email:
        return
    escola = settings.ESCOLA["nome"]
    rematricula = solicitacao.link.e_rematricula
    tipo = "rematrícula" if rematricula else "matrícula"
    cobranca = solicitacao.aguardando_pagamento
    if cobranca:
        valor = f"R$ {solicitacao.taxa_valor:.2f}".replace(".", ",")
        prazo = timezone.localtime(solicitacao.reserva_expira_em).strftime("%d/%m às %H:%M")
        link_pagar = (request.build_absolute_uri(reverse("pre_matricula_pedido", args=[solicitacao.link.token]))
                      if request else "")
        pagar_txt = (f"\nTaxa de matrícula: {valor}. A vaga fica reservada até {prazo}. "
                     f"Para pagar por PIX, abra: {link_pagar}\n")
        pagar_html = (f'<p><strong>Taxa de matrícula: {valor}.</strong> A vaga fica reservada até {prazo}.</p>'
                      f'<p><a href="{link_pagar}" style="background:#01C058;color:#fff;padding:10px 18px;border-radius:10px;'
                      f'text-decoration:none;font-weight:bold">Pagar por PIX</a></p>')
    else:
        pagar_txt = pagar_html = ""
    texto = (
        f"Olá, {solicitacao.nome_responsavel.split()[0]}!\n\n"
        f"Recebemos o pedido de {tipo} de {solicitacao.nome_crianca} para {solicitacao.link.ano_letivo.ano}.\n"
        f"Número do pedido: {solicitacao.protocolo}\n{pagar_txt}\n"
        f"Próximo passo: a secretaria vai analisar e entrar em contato pelo telefone {solicitacao.telefone}. "
        f"Esta mensagem não significa que a vaga já está confirmada.\n\n"
        f"Dúvidas? Fale com a escola: {settings.ESCOLA['telefone']}\n\n{escola}"
    )
    html = (
        f'<p>Olá, <strong>{_e(solicitacao.nome_responsavel.split()[0])}</strong>!</p>'
        f'<p>Recebemos o pedido de {tipo} de <strong>{_e(solicitacao.nome_crianca)}</strong> para {solicitacao.link.ano_letivo.ano}.</p>'
        f'<p style="font-size:18px">Número do pedido: <strong>{solicitacao.protocolo}</strong></p>{pagar_html}'
        f'<p>Próximo passo: a secretaria vai analisar e entrar em contato pelo telefone {_e(solicitacao.telefone)}. '
        f'Esta mensagem não significa que a vaga já está confirmada.</p>'
        f'<p>Dúvidas? Fale com a escola: {_e(settings.ESCOLA["telefone"])}</p><p style="color:#666">{_e(escola)}</p>'
    )
    avisar([solicitacao.email], f"Recebemos o pedido de {tipo} – {escola}", texto, html)
