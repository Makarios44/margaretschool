"""E-mail para a família confirmando a matrícula, enviado pela secretaria quando ela quiser."""
from django.conf import settings
from django.utils import timezone
from django.utils.html import escape, linebreaks

from core.emails import enderecos_da_direcao, enviar


def enviar_matricula_confirmada(matricula, destinatario, mensagem=""):
    """Manda o e-mail de matrícula confirmada. Levanta exceção se o envio falhar (a view avisa a secretaria)."""
    escola = settings.ESCOLA
    aluno, turma = matricula.aluno.nome, matricula.turma
    primeiro = (destinatario_nome(matricula, destinatario) or "").split(" ")[0]
    saudacao = f"Olá, {primeiro}!" if primeiro else "Olá!"
    linhas = [
        f"Aluno(a): {aluno}",
        f"Turma: {turma.nome} — {matricula.get_turno_display()}",
        f"Ano letivo: {matricula.ano_letivo.ano}",
        f"Tipo: {matricula.get_tipo_display()}",
    ]
    extra = mensagem.strip()
    texto = (
        f"{saudacao}\n\nÉ com alegria que confirmamos a matrícula de {aluno} na {escola['nome']}.\n\n"
        + "\n".join(linhas) + (f"\n\n{extra}" if extra else "")
        + f"\n\nQualquer dúvida, fale com a secretaria: {escola['telefone']}.\n\n{escola['nome']}"
    )
    html = (
        f"<p>{escape(saudacao)}</p><p>É com alegria que confirmamos a matrícula de <strong>{escape(aluno)}</strong> "
        f"na {escape(escola['nome'])}.</p><ul>" + "".join(f"<li>{escape(l)}</li>" for l in linhas) + "</ul>"
        + (linebreaks(escape(extra)) if extra else "")
        + f"<p>Qualquer dúvida, fale com a secretaria: <strong>{escape(escola['telefone'])}</strong>.</p>"
        f'<p style="color:#666">{escape(escola["nome"])}</p>'
    )
    responder = (enderecos_da_direcao() or [None])[0]
    enviar(f"Matrícula confirmada – {aluno}", texto, html, [destinatario], responder_para=responder)
    matricula.email_confirmacao_em = timezone.now()
    matricula.email_confirmacao_para = destinatario
    matricula.save(update_fields=["email_confirmacao_em", "email_confirmacao_para"])


def destinatario_nome(matricula, email):
    for r in matricula.aluno.responsaveis.all():
        if r.email.lower() == email.lower():
            return r.nome
    return ""
