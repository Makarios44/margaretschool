"""Aviso por e-mail aos administradores quando uma família envia uma solicitação."""
from django.conf import settings
from django.urls import reverse
from django.utils import timezone

from core.emails import avisar, enderecos_da_direcao


def notificar_solicitacao(request, solicitacao):
    destinatarios = enderecos_da_direcao()
    tipo = "Rematrícula" if solicitacao.link.e_rematricula else "Pré-matrícula"
    url = request.build_absolute_uri(reverse("pre_matricula_analisar", args=[solicitacao.pk]))
    escola = settings.ESCOLA["nome"]
    texto = (
        f"{tipo} recebida pelo link online.\n\n"
        f"Criança: {solicitacao.nome_crianca}\n"
        f"Responsável: {solicitacao.nome_responsavel} ({solicitacao.telefone})\n"
        f"Ano letivo: {solicitacao.link.ano_letivo.ano}\n"
        f"Taxa de matrícula: {_taxa(solicitacao)}\n"
        f"Documentos: {_docs(solicitacao)}\n\n"
        f"Para analisar, entre no sistema e abra:\n{url}\n\n{escola}"
    )
    html = (
        f'<p><strong>{tipo}</strong> recebida pelo link online.</p>'
        f'<p>Criança: <strong>{_e(solicitacao.nome_crianca)}</strong><br>'
        f'Responsável: {_e(solicitacao.nome_responsavel)} ({_e(solicitacao.telefone)})<br>'
        f'Ano letivo: {solicitacao.link.ano_letivo.ano}<br>'
        f'Taxa de matrícula: {_e(_taxa(solicitacao))}<br>'
        f'Documentos: {_e(_docs(solicitacao))}</p>'
        f'<p><a href="{url}" style="background:#007CFC;color:#fff;padding:10px 18px;border-radius:10px;'
        f'text-decoration:none;font-weight:bold">Abrir e analisar</a></p><p style="color:#666">{_e(escola)}</p>'
    )
    avisar(destinatarios, f"{tipo} recebida – {solicitacao.nome_crianca}", texto, html)


def _docs(solicitacao):
    if solicitacao.link.e_rematricula:
        return "não se aplica (rematrícula)"
    faltando = solicitacao.documentos_faltando
    if not faltando:
        return "completos"
    return f"{4 - len(faltando)} de 4 enviados — faltam: " + "; ".join(r for _, r in faltando)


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
    faltando = solicitacao.documentos_faltando
    if faltando:
        link_docs = (request.build_absolute_uri(reverse("pre_matricula_pedido", args=[solicitacao.link.token])) + "#documentos") if request else ""
        docs_txt = ("\nDocumentos que ainda faltam:\n" + "\n".join(f"- {r}" for _, r in faltando)
                    + f"\nEnvie fotos ou PDF por aqui: {link_docs}\n")
        docs_html = ("<p><strong>Documentos que ainda faltam:</strong></p><ul>" + "".join(f"<li>{_e(r)}</li>" for _, r in faltando)
                     + f'</ul><p><a href="{link_docs}">Enviar documentos</a></p>')
    else:
        docs_txt = docs_html = ""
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
        f"Número do pedido: {solicitacao.protocolo}\n{pagar_txt}{docs_txt}\n"
        f"Próximo passo: a secretaria vai analisar e entrar em contato pelo telefone {solicitacao.telefone}. "
        f"Esta mensagem não significa que a vaga já está confirmada.\n\n"
        f"Dúvidas? Fale com a escola: {settings.ESCOLA['telefone']}\n\n{escola}"
    )
    html = (
        f'<p>Olá, <strong>{_e(solicitacao.nome_responsavel.split()[0])}</strong>!</p>'
        f'<p>Recebemos o pedido de {tipo} de <strong>{_e(solicitacao.nome_crianca)}</strong> para {solicitacao.link.ano_letivo.ano}.</p>'
        f'<p style="font-size:18px">Número do pedido: <strong>{solicitacao.protocolo}</strong></p>{pagar_html}{docs_html}'
        f'<p>Próximo passo: a secretaria vai analisar e entrar em contato pelo telefone {_e(solicitacao.telefone)}. '
        f'Esta mensagem não significa que a vaga já está confirmada.</p>'
        f'<p>Dúvidas? Fale com a escola: {_e(settings.ESCOLA["telefone"])}</p><p style="color:#666">{_e(escola)}</p>'
    )
    avisar([solicitacao.email], f"Recebemos o pedido de {tipo} – {escola}", texto, html)


def avisar_pagamento_recebido(solicitacao, request, reserva_vencida=False):
    """Pagamento caiu (webhook): avisa a direção e agradece a família."""
    valor = f"R$ {solicitacao.taxa_valor:.2f}".replace(".", ",")
    escola = settings.ESCOLA["nome"]
    url = request.build_absolute_uri(reverse("pre_matricula_analisar", args=[solicitacao.pk]))
    alerta = ("\nATENÇÃO: o pagamento chegou depois do fim da reserva. Confira se a turma ainda tem vaga.\n"
              if reserva_vencida else "")
    texto = (f"Pagamento recebido: taxa de matrícula de {solicitacao.nome_crianca} ({valor}).\n"
             f"Pedido: {solicitacao.protocolo}\nResponsável: {solicitacao.nome_responsavel} ({solicitacao.telefone})\n"
             f"{alerta}\nAbrir o pedido: {url}\n\n{escola}")
    html = (f'<p><strong>Pagamento recebido</strong>: taxa de matrícula de <strong>{_e(solicitacao.nome_crianca)}</strong> ({valor}).</p>'
            f'<p>Pedido {solicitacao.protocolo}<br>Responsável: {_e(solicitacao.nome_responsavel)} ({_e(solicitacao.telefone)})</p>'
            + (f'<p style="color:#b00"><strong>Atenção:</strong> o pagamento chegou depois do fim da reserva. Confira se a turma ainda tem vaga.</p>' if reserva_vencida else "")
            + f'<p><a href="{url}">Abrir o pedido</a></p><p style="color:#666">{_e(escola)}</p>')
    avisar(enderecos_da_direcao(), f"Pagamento recebido – {solicitacao.nome_crianca}", texto, html)
    if solicitacao.email:
        avisar([solicitacao.email], f"Pagamento da matrícula confirmado – {escola}",
               f"Recebemos o pagamento da taxa de matrícula de {solicitacao.nome_crianca} (pedido {solicitacao.protocolo}). "
               f"A secretaria vai entrar em contato para finalizar a matrícula.\n\n{escola}",
               f'<p>Recebemos o pagamento da taxa de matrícula de <strong>{_e(solicitacao.nome_crianca)}</strong> '
               f'(pedido {solicitacao.protocolo}).</p><p>A secretaria vai entrar em contato para finalizar a matrícula.</p>'
               f'<p style="color:#666">{_e(escola)}</p>')


def avisar_documentos_recebidos(solicitacao, request):
    """A família mandou documentos depois do pedido: avisa a direção (e, se completou, agradece a família)."""
    escola = settings.ESCOLA["nome"]
    url = request.build_absolute_uri(reverse("pre_matricula_analisar", args=[solicitacao.pk]))
    situacao = _docs(solicitacao)
    avisar(enderecos_da_direcao(), f"Documentos recebidos – {solicitacao.nome_crianca}",
           f"A família de {solicitacao.nome_crianca} enviou documentos.\nSituação: {situacao}\n\nAbrir o pedido: {url}\n\n{escola}",
           f'<p>A família de <strong>{_e(solicitacao.nome_crianca)}</strong> enviou documentos.</p>'
           f'<p>Situação: {_e(situacao)}</p><p><a href="{url}">Abrir o pedido</a></p><p style="color:#666">{_e(escola)}</p>')
