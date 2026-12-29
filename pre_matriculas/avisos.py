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
    exigidos = solicitacao.documentos_exigidos
    if not exigidos:
        return "não se aplica (rematrícula)"
    faltando = solicitacao.documentos_faltando
    if not faltando:
        return "completos"
    return f"{len(exigidos) - len(faltando)} de {len(exigidos)} enviados — faltam: " + "; ".join(r for _, r in faltando)


def _taxa(solicitacao):
    if solicitacao.taxa_valor and solicitacao.taxa_valor > 0:
        valor = f"R$ {solicitacao.taxa_valor:.2f}".replace(".", ",")
        if not solicitacao.aceita and solicitacao.pagamento_status != "pago":
            return f"{valor} — será cobrada quando o pedido for aceito"
        return f"{valor} — {solicitacao.get_pagamento_status_display().lower()}"
    return "sem cobrança"


def _e(valor):
    from django.utils.html import escape
    return escape(valor)


def _url_pedido(solicitacao, request, ancora=""):
    if request is None:
        return ""
    return request.build_absolute_uri(reverse("pre_matricula_pedido", args=[solicitacao.link.token])) + ancora


def _bloco_documentos(solicitacao, request):
    """(texto, html) com o que ainda falta enviar; vazio se estiver completo."""
    faltando = solicitacao.documentos_faltando
    if not faltando:
        return "", ""
    link = _url_pedido(solicitacao, request, "#documentos")
    texto = ("\nDocumentos que ainda faltam:\n" + "\n".join(f"- {r}" for _, r in faltando)
             + f"\nEnvie fotos ou PDF por aqui: {link}\n")
    html = ("<p><strong>Documentos que ainda faltam:</strong></p><ul>" + "".join(f"<li>{_e(r)}</li>" for _, r in faltando)
            + f'</ul><p><a href="{link}">Enviar documentos</a></p>')
    return texto, html


def _valor(solicitacao):
    return f"R$ {solicitacao.taxa_valor:.2f}".replace(".", ",")


def confirmar_para_familia(solicitacao, request=None):
    """Confirmação de recebimento ao responsável. A taxa só é cobrada depois que a escola aceitar o pedido."""
    if not solicitacao.email:
        return
    escola = settings.ESCOLA["nome"]
    tipo = "rematrícula" if solicitacao.link.e_rematricula else "matrícula"
    docs_txt, docs_html = _bloco_documentos(solicitacao, request)
    if solicitacao.taxa_em_aberto:
        taxa_txt = (f"\nA escola vai analisar o pedido. Se for aceito, você receberá por e-mail o link para pagar a taxa de "
                    f"matrícula ({_valor(solicitacao)}) e garantir a vaga.\n")
        taxa_html = (f"<p>A escola vai analisar o pedido. Se for aceito, você receberá por e-mail o link para pagar a "
                     f"<strong>taxa de matrícula ({_valor(solicitacao)})</strong> e garantir a vaga.</p>")
    else:
        taxa_txt = taxa_html = ""
    texto = (
        f"Olá, {solicitacao.nome_responsavel.split()[0]}!\n\n"
        f"Recebemos o pedido de {tipo} de {solicitacao.nome_crianca} para {solicitacao.link.ano_letivo.ano}.\n"
        f"Número do pedido: {solicitacao.protocolo}\n{taxa_txt}{docs_txt}\n"
        f"Próximo passo: a secretaria vai analisar e entrar em contato pelo telefone {solicitacao.telefone}. "
        f"Esta mensagem não significa que a vaga já está confirmada.\n\n"
        f"Dúvidas? Fale com a escola: {settings.ESCOLA['telefone']}\n\n{escola}"
    )
    html = (
        f'<p>Olá, <strong>{_e(solicitacao.nome_responsavel.split()[0])}</strong>!</p>'
        f'<p>Recebemos o pedido de {tipo} de <strong>{_e(solicitacao.nome_crianca)}</strong> para {solicitacao.link.ano_letivo.ano}.</p>'
        f'<p style="font-size:18px">Número do pedido: <strong>{solicitacao.protocolo}</strong></p>{taxa_html}{docs_html}'
        f'<p>Próximo passo: a secretaria vai analisar e entrar em contato pelo telefone {_e(solicitacao.telefone)}. '
        f'Esta mensagem não significa que a vaga já está confirmada.</p>'
        f'<p>Dúvidas? Fale com a escola: {_e(settings.ESCOLA["telefone"])}</p><p style="color:#666">{_e(escola)}</p>'
    )
    avisar([solicitacao.email], f"Recebemos o pedido de {tipo} – {escola}", texto, html)


def avisar_aceite(solicitacao, request=None):
    """A escola aceitou o pedido: manda o link de pagamento da taxa (se houver) e cobra os documentos que faltam."""
    escola = settings.ESCOLA["nome"]
    nome = solicitacao.nome_responsavel.split()[0]
    docs_txt, docs_html = _bloco_documentos(solicitacao, request)
    if solicitacao.aguardando_pagamento:
        prazo = timezone.localtime(solicitacao.reserva_expira_em).strftime("%d/%m às %H:%M")
        link = _url_pedido(solicitacao, request, "#pagamento")
        pagar_txt = (f"\nPara garantir a vaga, pague a taxa de matrícula de {_valor(solicitacao)} por PIX até {prazo}:\n{link}\n")
        pagar_html = (f"<p>Para garantir a vaga, pague a <strong>taxa de matrícula de {_valor(solicitacao)}</strong> por PIX "
                      f"até <strong>{prazo}</strong>.</p>"
                      f'<p><a href="{link}" style="background:#01C058;color:#fff;padding:12px 20px;border-radius:10px;'
                      f'text-decoration:none;font-weight:bold">Pagar por PIX</a></p>')
    else:
        pagar_txt = pagar_html = ""
    texto = (f"Olá, {nome}!\n\nBoas notícias: o pedido de matrícula de {solicitacao.nome_crianca} "
             f"(nº {solicitacao.protocolo}) foi aceito pela {escola}.\n{pagar_txt}{docs_txt}\n"
             f"Dúvidas? Fale com a escola: {settings.ESCOLA['telefone']}\n\n{escola}")
    html = (f"<p>Olá, <strong>{_e(nome)}</strong>!</p>"
            f"<p>Boas notícias: o pedido de matrícula de <strong>{_e(solicitacao.nome_crianca)}</strong> "
            f"(nº {solicitacao.protocolo}) foi <strong>aceito</strong> pela {_e(escola)}.</p>{pagar_html}{docs_html}"
            f'<p>Dúvidas? Fale com a escola: {_e(settings.ESCOLA["telefone"])}</p><p style="color:#666">{_e(escola)}</p>')
    avisar([solicitacao.email], f"Pedido aceito – {escola}", texto, html)


def enviar_link_taxa(solicitacao, url):
    """A secretaria manda à família o link para pagar a taxa de matrícula (PIX, cartão de crédito ou débito)."""
    escola = settings.ESCOLA["nome"]
    nome = solicitacao.nome_responsavel.split()[0]
    valor = _valor(solicitacao)
    texto = (f"Olá, {nome}!\n\nSegue o link para pagar a taxa de matrícula de {solicitacao.nome_crianca} "
             f"(pedido {solicitacao.protocolo}), no valor de {valor}.\nVocê pode pagar por PIX, cartão de crédito ou débito:\n{url}\n\n"
             f"Se já pagou, desconsidere este e-mail.\n\n{escola}")
    html = (f"<p>Olá, <strong>{_e(nome)}</strong>!</p>"
            f"<p>Segue o link para pagar a <strong>taxa de matrícula de {_e(solicitacao.nome_crianca)}</strong> "
            f"(pedido {solicitacao.protocolo}), no valor de <strong>{valor}</strong>.</p>"
            f'<p><a href="{url}" style="background:#01C058;color:#fff;padding:12px 20px;border-radius:10px;'
            f'text-decoration:none;font-weight:bold">Pagar a taxa</a></p>'
            f"<p>Você pode pagar por PIX, cartão de crédito ou débito.</p>"
            f'<p style="color:#666">Se já pagou, desconsidere este e-mail.<br>{_e(escola)}</p>')
    avisar([solicitacao.email], f"Link para pagar a taxa de matrícula – {escola}", texto, html)


def cobrar_documentos(solicitacao, request=None):
    """A secretaria cobra, por e-mail, os documentos que faltam."""
    escola = settings.ESCOLA["nome"]
    nome = solicitacao.nome_responsavel.split()[0]
    docs_txt, docs_html = _bloco_documentos(solicitacao, request)
    texto = (f"Olá, {nome}!\n\nPara seguir com a matrícula de {solicitacao.nome_crianca} (nº {solicitacao.protocolo}), "
             f"precisamos dos documentos abaixo.\n{docs_txt}\nDúvidas? Fale com a escola: {settings.ESCOLA['telefone']}\n\n{escola}")
    html = (f"<p>Olá, <strong>{_e(nome)}</strong>!</p><p>Para seguir com a matrícula de <strong>{_e(solicitacao.nome_crianca)}</strong> "
            f"(nº {solicitacao.protocolo}), precisamos dos documentos abaixo.</p>{docs_html}"
            f'<p>Dúvidas? Fale com a escola: {_e(settings.ESCOLA["telefone"])}</p><p style="color:#666">{_e(escola)}</p>')
    avisar([solicitacao.email], f"Documentos da matrícula – {escola}", texto, html)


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


def enviar_pre_matricula_reserva(nome, email, valor, url, prazo):
    """Depois de pagar a reserva da vaga, a família recebe o link para preencher a pré-matrícula e enviar os documentos."""
    escola = settings.ESCOLA["nome"]
    primeiro = (nome or "").split()[0] if nome else "família"
    valor_txt = f"R$ {valor:.2f}".replace(".", ",")
    texto = (f"Olá, {primeiro}!\n\nRecebemos o pagamento da reserva da vaga ({valor_txt}). Obrigado!\n\n"
             f"Para concluir a matrícula, preencha os dados da criança e envie os documentos (certidão de nascimento, "
             f"cartão de vacina, RG e CPF do responsável e comprovante de residência) em um só envio:\n{url}\n\n"
             f"O link vale até {prazo}.\nDúvidas? Fale com a escola: {settings.ESCOLA['telefone']}\n\n{escola}")
    html = (f"<p>Olá, <strong>{_e(primeiro)}</strong>!</p>"
            f"<p>Recebemos o pagamento da <strong>reserva da vaga ({valor_txt})</strong>. Obrigado!</p>"
            f"<p>Para concluir a matrícula, preencha os dados da criança e envie os documentos (certidão de nascimento, "
            f"cartão de vacina, RG e CPF do responsável e comprovante de residência) <strong>em um só envio</strong>.</p>"
            f'<p><a href="{url}" style="background:#01C058;color:#fff;padding:12px 20px;border-radius:10px;'
            f'text-decoration:none;font-weight:bold">Preencher a pré-matrícula</a></p>'
            f"<p>O link vale até {prazo}.</p>"
            f'<p>Dúvidas? Fale com a escola: {_e(settings.ESCOLA["telefone"])}</p><p style="color:#666">{_e(escola)}</p>')
    avisar([email], f"Reserva paga: conclua a matrícula – {escola}", texto, html)
