"""Quantas vagas cada turma ainda tem, contando também os pedidos online que seguram uma vaga."""
from django.db.models import Q
from django.utils import timezone

from matriculas.models import AnoLetivo, Matricula, Turma

from .models import SolicitacaoPreMatricula

Status = SolicitacaoPreMatricula.Status
Pagamento = SolicitacaoPreMatricula.Pagamento


def seguradas(turma):
    """Pedidos aceitos pela escola e ainda não efetivados que ocupam uma vaga: sem cobrança, pagos ou com a
    reserva ainda valendo. Pedido que só foi enviado, sem aceite, não segura vaga."""
    return SolicitacaoPreMatricula.objects.filter(
        turma_desejada=turma, status__in=[Status.RECEBIDA, Status.EM_ANALISE], aceita_em__isnull=False,
    ).filter(
        Q(pagamento_status__in=[Pagamento.NAO_EXIGIDO, Pagamento.PAGO])
        | Q(pagamento_status=Pagamento.PENDENTE, reserva_expira_em__gt=timezone.now())
    ).count()


def ocupadas(turma):
    return turma.matriculas.filter(situacao=Matricula.Situacao.ATIVO).count() + seguradas(turma)


def disponiveis(turma):
    """None = sem limite de vagas; 0 = esgotada."""
    if turma.vagas is None:
        return None
    return max(0, turma.vagas - ocupadas(turma))


def tem_vaga(turma):
    restantes = disponiveis(turma)
    return restantes is None or restantes > 0


def ano_das_matriculas():
    from administracao import configuracao

    return (configuracao.matricula_online()["ano"]
            or AnoLetivo.objects.filter(atual=True).first()
            or AnoLetivo.objects.order_by("-ano").first())


def turmas_do_ano(ano):
    """Turmas do ano com o que a família precisa ver: vagas restantes e se dá para escolher."""
    itens = []
    for turma in Turma.objects.filter(ano_letivo=ano).order_by("nome", "turno"):
        restantes = disponiveis(turma)
        itens.append({"turma": turma, "restantes": restantes, "disponivel": restantes is None or restantes > 0})
    return itens
