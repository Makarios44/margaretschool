"""Aviso por e-mail aos administradores quando uma família envia uma solicitação."""
from django.conf import settings
from django.urls import reverse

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
        f"Ano letivo: {solicitacao.link.ano_letivo.ano}\n\n"
        f"Para analisar, entre no sistema e abra:\n{url}\n\n{escola}"
    )
    html = (
        f'<p><strong>{tipo}</strong> recebida pelo link online.</p>'
        f'<p>Criança: <strong>{_e(solicitacao.nome_crianca)}</strong><br>'
        f'Responsável: {_e(solicitacao.nome_responsavel)} ({_e(solicitacao.telefone)})<br>'
        f'Ano letivo: {solicitacao.link.ano_letivo.ano}</p>'
        f'<p><a href="{url}" style="background:#007CFC;color:#fff;padding:10px 18px;border-radius:10px;'
        f'text-decoration:none;font-weight:bold">Abrir e analisar</a></p><p style="color:#666">{_e(escola)}</p>'
    )
    avisar(destinatarios, f"{tipo} recebida – {solicitacao.nome_crianca}", texto, html)


def _e(valor):
    from django.utils.html import escape
    return escape(valor)


def confirmar_para_familia(solicitacao):
    """Confirmação ao responsável (se informou e-mail e o envio estiver configurado)."""
    if not solicitacao.email:
        return
    escola = settings.ESCOLA["nome"]
    rematricula = solicitacao.link.e_rematricula
    tipo = "rematrícula" if rematricula else "matrícula"
    texto = (
        f"Olá, {solicitacao.nome_responsavel.split()[0]}!\n\n"
        f"Recebemos o pedido de {tipo} de {solicitacao.nome_crianca} para {solicitacao.link.ano_letivo.ano}.\n"
        f"Número do pedido: {solicitacao.protocolo}\n\n"
        f"Próximo passo: a secretaria vai analisar e entrar em contato pelo telefone {solicitacao.telefone}. "
        f"Esta mensagem não significa que a vaga já está confirmada.\n\n"
        f"Dúvidas? Fale com a escola: {settings.ESCOLA['telefone']}\n\n{escola}"
    )
    html = (
        f'<p>Olá, <strong>{_e(solicitacao.nome_responsavel.split()[0])}</strong>!</p>'
        f'<p>Recebemos o pedido de {tipo} de <strong>{_e(solicitacao.nome_crianca)}</strong> para {solicitacao.link.ano_letivo.ano}.</p>'
        f'<p style="font-size:18px">Número do pedido: <strong>{solicitacao.protocolo}</strong></p>'
        f'<p>Próximo passo: a secretaria vai analisar e entrar em contato pelo telefone {_e(solicitacao.telefone)}. '
        f'Esta mensagem não significa que a vaga já está confirmada.</p>'
        f'<p>Dúvidas? Fale com a escola: {_e(settings.ESCOLA["telefone"])}</p><p style="color:#666">{_e(escola)}</p>'
    )
    avisar([solicitacao.email], f"Recebemos o pedido de {tipo} – {escola}", texto, html)
