from datetime import date, timedelta
from decimal import Decimal

from django.contrib import messages
from django.core.paginator import Paginator
from django.http import JsonResponse
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from alunos.models import Aluno, ContatoEmergencia, Responsavel
from alunos.utils import normalizar
from core.mixins import staff_required
from financeiro.models import Cobranca
from matriculas.models import AnoLetivo, Matricula

from .avisos import confirmar_para_familia, notificar_solicitacao
from .forms import AprovarPreMatriculaForm, SolicitacaoPreMatriculaForm
from .models import LinkPreMatricula, SolicitacaoPreMatricula

Status = SolicitacaoPreMatricula.Status


def _url_publica(request, link):
    return request.build_absolute_uri(reverse("pre_matricula_publica", args=[link.token]))


# ---------- links (equipe) ----------
@staff_required
def criar_link(request):
    if request.method == "POST":
        ano = get_object_or_404(AnoLetivo, pk=request.POST.get("ano_letivo"))
        link = LinkPreMatricula.objects.create(
            ano_letivo=ano,
            criado_por=request.user,
            expira_em=timezone.now() + timedelta(days=14),
            observacoes_internas=request.POST.get("observacoes_internas", "")[:250],
        )
        return render(request, "pre_matriculas/link_criado.html", {"link": link, "url": _url_publica(request, link)})
    return render(request, "pre_matriculas/criar_link.html", {"anos": AnoLetivo.objects.order_by("-ano")})


@staff_required
@require_POST
def gerar_links_rematricula(request):
    """Um link individual por aluno marcado na tela de Rematrículas."""
    ano = get_object_or_404(AnoLetivo, pk=request.POST.get("ano_letivo"))
    ids = [i for i in request.POST.getlist("alunos") if i.isdigit()]
    alunos = Aluno.objects.filter(pk__in=ids).exclude(matriculas__ano_letivo=ano).prefetch_related("responsaveis")
    if not alunos:
        messages.error(request, "Marque ao menos um aluno que ainda não tenha matrícula nesse ano.")
        return redirect(f"{reverse('rematricula_list')}?ano={ano.pk}")
    itens = []
    for aluno in alunos:
        link = (LinkPreMatricula.objects.filter(aluno=aluno, ano_letivo=ano, tipo=LinkPreMatricula.Tipo.REMATRICULA,
                                                ativo=True, usado_em__isnull=True, expira_em__gt=timezone.now()).first()
                or LinkPreMatricula.objects.create(
                    ano_letivo=ano, criado_por=request.user, tipo=LinkPreMatricula.Tipo.REMATRICULA, aluno=aluno,
                    expira_em=timezone.now() + timedelta(days=14), observacoes_internas=f"Rematrícula: {aluno.nome}"[:250]))
        resp = next((r for r in aluno.responsaveis.all() if r.responsavel_financeiro), None) or next(iter(aluno.responsaveis.all()), None)
        telefone = "".join(c for c in (resp.telefone if resp else "") if c.isdigit())
        if telefone and len(telefone) <= 11:
            telefone = "55" + telefone
        itens.append({"aluno": aluno, "url": _url_publica(request, link), "telefone": telefone, "responsavel": resp})
    return render(request, "pre_matriculas/links_rematricula.html", {"itens": itens, "ano": ano})


@staff_required
def novas_json(request):
    """Consultado pelo navegador da equipe para avisar de novas solicitações sem recarregar a página."""
    qs = SolicitacaoPreMatricula.objects.filter(status=Status.RECEBIDA)
    ultima = qs.order_by("-pk").values_list("pk", flat=True).first() or 0
    resposta = JsonResponse({"recebidas": qs.count(), "ultima": ultima, "url": reverse("pre_matricula_lista") + "?status=recebida"})
    resposta["Cache-Control"] = "no-store"
    return resposta


@staff_required
def lista_links(request):
    """Links gerados: dá para copiar de novo os que aguardam a família e desativar enviados por engano."""
    pagina = Paginator(LinkPreMatricula.objects.select_related("ano_letivo", "criado_por"), 25).get_page(
        request.GET.get("page"))
    for link in pagina:
        link.url = _url_publica(request, link) if link.valido else ""
    return render(request, "pre_matriculas/links.html", {"page_obj": pagina})


@staff_required
@require_POST
def desativar_link(request, pk):
    link = get_object_or_404(LinkPreMatricula, pk=pk)
    if link.valido:
        link.ativo = False
        link.save(update_fields=["ativo"])
        messages.success(request, "Link desativado: a família não conseguirá mais usá-lo.")
    else:
        messages.error(request, "Este link já não está mais disponível.")
    return redirect("pre_matricula_links")


# ---------- formulário público (família) ----------
@require_http_methods(["GET", "POST"])
def formulario_publico(request, token):
    link = get_object_or_404(LinkPreMatricula.objects.select_related("ano_letivo"), token=token)
    if not link.valido:
        return render(request, "pre_matriculas/link_indisponivel.html", status=410)
    aluno = link.aluno if link.e_rematricula else None
    if request.method == "POST":
        form = SolicitacaoPreMatriculaForm(request.POST, ano_letivo=link.ano_letivo, aluno=aluno)
        if form.is_valid():
            try:
                with transaction.atomic():
                    link = LinkPreMatricula.objects.select_for_update().get(pk=link.pk)
                    if not link.valido:
                        return render(request, "pre_matriculas/link_indisponivel.html", status=410)
                    solicitacao = form.save(commit=False)
                    solicitacao.link = link
                    solicitacao.save()
                    link.usado_em = timezone.now()
                    link.save(update_fields=["usado_em"])
            except IntegrityError:  # duas pessoas enviaram ao mesmo tempo com o mesmo link
                return render(request, "pre_matriculas/link_indisponivel.html", status=410)
            notificar_solicitacao(request, solicitacao)
            confirmar_para_familia(solicitacao)
            return render(request, "pre_matriculas/enviado.html", {"solicitacao": solicitacao})
    else:
        form = SolicitacaoPreMatriculaForm(ano_letivo=link.ano_letivo, aluno=aluno)
    return render(request, "pre_matriculas/formulario.html", {"form": form, "link": link})


# ---------- análise (equipe) ----------
@staff_required
def lista_solicitacoes(request):
    qs = SolicitacaoPreMatricula.objects.select_related("link__ano_letivo", "turma_desejada")
    status = request.GET.get("status", "")
    if status in Status.values:
        qs = qs.filter(status=status)
    params = request.GET.copy()
    params.pop("page", None)
    return render(request, "pre_matriculas/lista.html", {
        "page_obj": Paginator(qs, 25).get_page(request.GET.get("page")),
        "status_atual": status, "status_choices": Status.choices, "qs": params.urlencode(),
    })


def _aluno_existente(s):
    return Aluno.objects.filter(nome_busca=normalizar(s.nome_crianca), data_nascimento=s.data_nascimento).first()


def _atualizar_cadastro(aluno, s):
    """Rematrícula: aplica ao cadastro o que a família confirmou/atualizou (só campos preenchidos)."""
    campos = []
    for campo, valor in (("endereco", s.endereco), ("bairro", s.bairro), ("cidade", s.cidade),
                         ("naturalidade", s.naturalidade), ("certidao_nascimento", s.certidao_nascimento)):
        if valor and getattr(aluno, campo) != valor:
            setattr(aluno, campo, valor)
            campos.append(campo)
    # Saúde: o que a família informa agora substitui o que havia (inclusive "sem alergias" = vazio não altera).
    for campo, valor in (("alergias", s.alergias), ("observacoes_cuidado", s.observacoes_cuidado)):
        if valor.strip() and getattr(aluno, campo) != valor:
            setattr(aluno, campo, valor)
            campos.append(campo)
    if campos:
        aluno.save(update_fields=campos)
    nome = normalizar(s.nome_responsavel)
    resp = next((r for r in aluno.responsaveis.all() if normalizar(r.nome) == nome), None)
    if resp:
        resp.telefone = s.telefone or resp.telefone
        resp.email = s.email or resp.email
        resp.cpf = s.cpf_responsavel or resp.cpf
        resp.profissao = s.profissao or resp.profissao
        resp.save()
    else:
        Responsavel.objects.create(
            aluno=aluno, nome=s.nome_responsavel, parentesco=s.parentesco, cpf=s.cpf_responsavel,
            telefone=s.telefone, email=s.email, profissao=s.profissao,
            responsavel_legal=s.responsavel_legal, responsavel_financeiro=s.responsavel_financeiro)
    if s.contato_emergencia_nome and not aluno.contatos_emergencia.filter(
            nome__iexact=s.contato_emergencia_nome, telefone=s.contato_emergencia_telefone).exists():
        ContatoEmergencia.objects.create(
            aluno=aluno, nome=s.contato_emergencia_nome, parentesco=s.contato_emergencia_parentesco,
            telefone=s.contato_emergencia_telefone, autorizado_buscar=s.contato_pode_buscar)


def _efetivar(solicitacao, d, existente):
    """Cria (numa transação) aluno, responsável, contato, matrícula e a cobrança da taxa."""
    ano = solicitacao.link.ano_letivo
    if existente:
        aluno = existente
        if solicitacao.link.e_rematricula:  # só a rematrícula atualiza o cadastro; "usar existente" não mexe nele
            _atualizar_cadastro(aluno, solicitacao)
    else:
        aluno = Aluno.objects.create(
            nome=solicitacao.nome_crianca, data_nascimento=solicitacao.data_nascimento,
            sexo=solicitacao.sexo, naturalidade=solicitacao.naturalidade,
            certidao_nascimento=solicitacao.certidao_nascimento, endereco=solicitacao.endereco,
            bairro=solicitacao.bairro, cidade=solicitacao.cidade, alergias=solicitacao.alergias,
            observacoes_cuidado=solicitacao.observacoes_cuidado,
        )
        Responsavel.objects.create(
            aluno=aluno, nome=solicitacao.nome_responsavel, parentesco=solicitacao.parentesco,
            cpf=solicitacao.cpf_responsavel, telefone=solicitacao.telefone, email=solicitacao.email,
            profissao=solicitacao.profissao, responsavel_legal=solicitacao.responsavel_legal,
            responsavel_financeiro=solicitacao.responsavel_financeiro,
        )
        if solicitacao.contato_emergencia_nome:
            ContatoEmergencia.objects.create(
                aluno=aluno, nome=solicitacao.contato_emergencia_nome,
                parentesco=solicitacao.contato_emergencia_parentesco,
                telefone=solicitacao.contato_emergencia_telefone,
                autorizado_buscar=solicitacao.contato_pode_buscar,
            )
    matricula = Matricula.objects.create(
        aluno=aluno, ano_letivo=ano, turma=d["turma"], tipo=d["tipo"], data_matricula=date.today(),
        situacao=Matricula.Situacao.ATIVO, taxa_matricula=d["taxa_matricula"], taxa_paga=False,
        mensalidade=d["mensalidade"], dia_vencimento=d["dia_vencimento"],
        observacoes=f"Criada a partir da pré-matrícula #{solicitacao.pk}.",
    )
    if d["taxa_matricula"] > Decimal("0.00"):
        Cobranca.objects.create(
            matricula=matricula, tipo=Cobranca.Tipo.TAXA_MATRICULA, descricao="Taxa de matrícula",
            vencimento=date.today(), valor=d["taxa_matricula"],
            observacoes="Cobrança criada após aprovação de pré-matrícula online.",
        )
    solicitacao.status = Status.APROVADA
    solicitacao.aluno_criado = aluno
    solicitacao.matricula_criada = matricula
    solicitacao.save(update_fields=["status", "aluno_criado", "matricula_criada", "observacoes_secretaria"])
    return matricula


@staff_required
@require_http_methods(["GET", "POST"])
def analisar_solicitacao(request, pk):
    solicitacao = get_object_or_404(
        SolicitacaoPreMatricula.objects.select_related(
            "link__ano_letivo", "turma_desejada", "aluno_criado", "matricula_criada"), pk=pk)
    ano = solicitacao.link.ano_letivo

    if solicitacao.status == Status.APROVADA:  # só leitura, com atalhos para o que foi criado
        return render(request, "pre_matriculas/analisar.html", {"solicitacao": solicitacao, "somente_leitura": True})

    acao = request.POST.get("acao") if request.method == "POST" else None
    if acao == "em_analise":
        if solicitacao.status == Status.RECEBIDA:
            solicitacao.status = Status.EM_ANALISE
            solicitacao.save(update_fields=["status"])
            messages.success(request, "Solicitação marcada como em análise.")
        return redirect("pre_matricula_analisar", pk=pk)
    if acao == "rejeitar":
        solicitacao.status = Status.REJEITADA
        solicitacao.observacoes_secretaria = request.POST.get("observacoes_secretaria", "")
        solicitacao.save(update_fields=["status", "observacoes_secretaria"])
        messages.success(request, "Solicitação marcada como rejeitada.")
        return redirect("pre_matricula_lista")

    rematricula = solicitacao.link.e_rematricula
    existente = solicitacao.link.aluno if rematricula else _aluno_existente(solicitacao)
    if request.method == "POST":
        post = request.POST.copy()
        if rematricula:  # o aluno é o do link; não depende de marcação
            post["usar_aluno_existente"] = "on"
            post["tipo"] = "rematricula"
        form = AprovarPreMatriculaForm(post, ano_letivo=ano)
        if form.is_valid():
            d = form.cleaned_data
            turma = d["turma"]
            if turma.ano_letivo_id != ano.pk:
                form.add_error("turma", "A turma deve pertencer ao ano letivo do link.")
            elif turma.vagas is not None and turma.ocupacao >= turma.vagas:
                form.add_error("turma", "Esta turma não possui vagas disponíveis.")
            elif existente and not d["usar_aluno_existente"]:
                form.add_error(None, f"Já existe um aluno com este nome e data de nascimento ({existente.nome}). "
                                     "Marque \"Usar o cadastro existente\" para só criar a matrícula, "
                                     "ou rejeite a solicitação se for outra criança.")
            elif existente and existente.matriculas.filter(ano_letivo=ano).exists():
                form.add_error(None, f"{existente.nome} já tem matrícula em {ano.ano}.")
            else:
                solicitacao.observacoes_secretaria = request.POST.get("observacoes_secretaria", "")
                try:
                    with transaction.atomic():
                        matricula = _efetivar(solicitacao, d, existente if d["usar_aluno_existente"] else None)
                except IntegrityError:
                    form.add_error(None, "Não foi possível concluir porque algum dado já existe. Recarregue a página.")
                else:
                    messages.success(
                        request, "Pré-matrícula aprovada: aluno e matrícula criados. "
                                 "Falta gerar as mensalidades na seção Financeiro desta matrícula.")
                    return redirect("matricula_detail", pk=matricula.pk)
    else:
        form = AprovarPreMatriculaForm(
            ano_letivo=ano,
            initial={"turma": solicitacao.turma_desejada, "mensalidade": "0.00", "taxa_matricula": "0.00",
                     "tipo": "rematricula" if rematricula else "nova", "usar_aluno_existente": rematricula},
        )
    return render(request, "pre_matriculas/analisar.html", {
        "solicitacao": solicitacao, "form": form, "existente": existente, "somente_leitura": False,
        "rematricula": rematricula,
    })
