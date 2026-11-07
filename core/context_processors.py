from administracao import configuracao


def escola(request):
    from django.conf import settings

    return {"escola": configuracao.escola(), "financeiro_cfg": configuracao.financeiro(),
            "portal_familia": settings.PORTAL_FAMILIA}


def avisos_equipe(request):
    """Quantas pré-matrículas/rematrículas aguardam a equipe (selo no menu e aviso na tela)."""
    user = getattr(request, "user", None)
    if not (user and user.is_authenticated and user.is_staff):
        return {}
    from pre_matriculas.models import SolicitacaoPreMatricula

    return {"pre_novas": SolicitacaoPreMatricula.objects.filter(status=SolicitacaoPreMatricula.Status.RECEBIDA).count()}
