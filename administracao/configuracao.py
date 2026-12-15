"""Lê dados da escola: o que foi salvo na tela de Administração vale mais que o padrão de settings.py."""
from asgiref.local import Local
from django.conf import settings
from django.db import DatabaseError

CAMPOS_ESCOLA = [
    "nome", "cnpj", "inep", "mantenedora", "endereco", "cidade", "telefone",
    "ato_autorizacao", "diretor", "diretor_ato", "secretario", "secretario_ato",
    "instagram", "slogan", "apresentacao",
]

_estado = Local()  # dentro de uma requisição, a configuração é lida do banco uma vez só


def _config():
    from .models import ConfiguracaoEscola

    em_requisicao = getattr(_estado, "ativo", False)
    if em_requisicao and hasattr(_estado, "objeto"):
        return _estado.objeto
    try:
        objeto = ConfiguracaoEscola.objects.first()
    except DatabaseError:  # tabela ainda não criada (migrações em andamento)
        objeto = None
    if em_requisicao:
        _estado.objeto = objeto
    return objeto


def iniciar_requisicao():
    _estado.ativo = True
    if hasattr(_estado, "objeto"):
        del _estado.objeto


def encerrar_requisicao():
    _estado.ativo = False
    if hasattr(_estado, "objeto"):
        del _estado.objeto


def escola():
    dados = dict(settings.ESCOLA)
    cfg = _config()
    if cfg:
        for campo in CAMPOS_ESCOLA:
            valor = getattr(cfg, campo)
            if valor:
                dados[campo] = valor
    return dados


def financeiro():
    dados = dict(settings.FINANCEIRO)
    cfg = _config()
    if cfg:
        if cfg.multa_percentual is not None:
            dados["multa_percentual"] = cfg.multa_percentual
        if cfg.juros_mensal_percentual is not None:
            dados["juros_mensal_percentual"] = cfg.juros_mensal_percentual
    return dados


def calendario():
    dados = dict(settings.CALENDARIO)
    cfg = _config()
    if cfg:
        if cfg.calendario_uf:
            dados["uf"] = cfg.calendario_uf.upper()
        if cfg.calendario_municipio:
            dados["municipio"] = cfg.calendario_municipio
    return dados


MENSAGEM_SEM_VAGAS = "Vagas esgotadas no momento. Consulte diretamente a escola."


def matricula_online():
    """Regras da matrícula pelo site: aberta?, ano, taxa, prazo da reserva e dados do PIX."""
    from decimal import Decimal

    cfg = _config()
    dados = {
        "aberta": True, "ano": None, "taxa": Decimal("0.00"), "reserva_horas": 48,
        "mensagem_sem_vagas": MENSAGEM_SEM_VAGAS, "pix_chave": "", "pix_beneficiario": "", "pix_cidade": "",
    }
    if cfg:
        dados.update(
            aberta=cfg.matricula_online_aberta, ano=cfg.ano_matriculas,
            taxa=cfg.taxa_matricula_online or Decimal("0.00"), reserva_horas=cfg.reserva_horas or 48,
            mensagem_sem_vagas=cfg.mensagem_sem_vagas or MENSAGEM_SEM_VAGAS,
            pix_chave=cfg.pix_chave, pix_beneficiario=cfg.pix_beneficiario, pix_cidade=cfg.pix_cidade,
        )
    return dados


def mensalidade_sugerida(turma):
    """Mensalidade da tabela da escola para a turma (etapa + integral ou meio período). None se não houver."""
    from matriculas.models import Etapa, Turno

    from .models import ConfiguracaoEscola

    if turma is None:
        return None
    if turma.mensalidade is not None:  # valor definido na própria turma tem prioridade
        return turma.mensalidade
    cfg = _config() or ConfiguracaoEscola()  # sem cadastro salvo, vale a tabela padrão
    nivel = "fundamental" if turma.etapa == Etapa.FUNDAMENTAL_INICIAIS else "infantil"
    regime = "integral" if turma.turno == Turno.INTEGRAL else "parcial"
    return getattr(cfg, f"mensalidade_{nivel}_{regime}")


def mensalidades_por_turma(turmas):
    """{id_da_turma: "898.00"} para o JavaScript preencher a mensalidade ao escolher a turma."""
    return {t.pk: f"{v:.2f}" for t in turmas if (v := mensalidade_sugerida(t)) is not None}
