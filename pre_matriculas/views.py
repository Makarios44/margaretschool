from datetime import date, timedelta
from decimal import Decimal

from django.contrib import messages
from django.core.paginator import Paginator
from pathlib import PurePath

from django.http import FileResponse, JsonResponse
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

from administracao import configuracao
from matriculas.models import Turma

from . import mercadopago, pix, vagas
from .arquivos import salvar_documentos
from .avisos import avisar_aceite, cobrar_documentos, confirmar_para_familia, enviar_link_taxa, notificar_solicitacao
from .forms import AprovarPreMatriculaForm, DocumentosForm, SolicitacaoPreMatriculaForm
from .models import DocumentoPreMatricula, LinkPreMatricula, SolicitacaoPreMatricula

Status = SolicitacaoPreMatricula.Status
Pag = SolicitacaoPreMatricula.Pagamento


def _url_publica(request, link):
    return request.build_absolute_uri(reverse("pre_matricula_publica", args=[link.token]))


# ---------- links (equipe) ----------
@staff_required
def criar_link(request):
    if request.method == "POST":
        ano = get_object_or_404(AnoLetivo, pk=request.POST.get("ano_letivo"))
        bruto = request.POST.get("valor_taxa", "").strip().replace(",", ".")
        try:
            valor = Decimal(bruto).quantize(Decimal("0.01")) if bruto else None
            if valor is not None and not (0 <= valor <= 100000):
                raise ArithmeticError
        except (ArithmeticError, ValueError):  # Decimal inválido levanta InvalidOperation (um ArithmeticError)
            messages.error(request, "Valor da taxa inválido. Use números, como 150 ou 150,00.")
            return redirect("pre_matricula_criar_link")
        link = LinkPreMatricula.objects.create(
            ano_letivo=ano,
            criado_por=request.user,
            expira_em=timezone.now() + timedelta(days=14),
            observacoes_internas=request.POST.get("observacoes_internas", "")[:250],
            ignora_vagas=request.POST.get("vaga_extra") == "on",
            valor_taxa=valor,
        )
        return render(request, "pre_matriculas/link_criado.html", {"link": link, "url": _url_publica(request, link)})
    return render(request, "pre_matriculas/criar_link.html", {
        "anos": AnoLetivo.objects.order_by("-ano"), "taxa_padrao": configuracao.matricula_online()["taxa"]})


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
    pagina = Paginator(
        LinkPreMatricula.objects.select_related("ano_letivo", "criado_por")
        .exclude(origem=LinkPreMatricula.Origem.SITE, usado_em__isnull=True), 25).get_page(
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


# ---------- matrícula pelo site (família) ----------
@require_http_methods(["GET", "POST"])
def matricula_online(request):
    """Página pública: mostra as turmas com vagas e, ao escolher uma, abre o formulário."""
    regras = configuracao.matricula_online()
    ano = vagas.ano_das_matriculas()
    turmas = vagas.turmas_do_ano(ano) if ano and regras["aberta"] else []
    if request.method == "POST" and ano and regras["aberta"]:
        turma = get_object_or_404(Turma, pk=request.POST.get("turma") or 0, ano_letivo=ano)
        if not vagas.tem_vaga(turma):
            messages.error(request, "Esta turma acabou de ficar sem vagas. Consulte a escola.")
            return redirect("matricula_online")
        link = LinkPreMatricula.objects.create(
            ano_letivo=ano, origem=LinkPreMatricula.Origem.SITE, expira_em=timezone.now() + timedelta(days=7))
        return redirect(f"{reverse('pre_matricula_publica', args=[link.token])}?turma={turma.pk}")
    return render(request, "pre_matriculas/matricula_online.html", {
        "ano": ano, "regras": regras, "turmas": turmas,
        "algum_disponivel": any(t["disponivel"] for t in turmas),
        "taxa": regras["taxa"],
    })


def _contexto_pagamento(solicitacao):
    """Dados para a família pagar: valor, prazo e PIX copia e cola com QR Code (se a escola cadastrou a chave)."""
    if not solicitacao.aguardando_pagamento:
        return None
    regras = configuracao.matricula_online()
    contexto = {"valor": solicitacao.taxa_valor, "expira_em": solicitacao.reserva_expira_em}
    if solicitacao.pix_copia_cola:  # cobrança criada no Mercado Pago: baixa automática
        contexto.update(copia_e_cola=solicitacao.pix_copia_cola, qr=pix.qr_svg(solicitacao.pix_copia_cola),
                        automatico=True)
    elif regras["pix_chave"]:
        codigo = pix.codigo_pix(
            regras["pix_chave"], solicitacao.taxa_valor,
            regras["pix_beneficiario"] or configuracao.escola()["nome"], regras["pix_cidade"] or "Pipa",
            solicitacao.protocolo)
        contexto.update(copia_e_cola=codigo, qr=pix.qr_svg(codigo))
    return contexto


@require_http_methods(["GET"])
def pedido_publico(request, token):
    """A família volta aqui (pelo link do e-mail ou do WhatsApp) para ver o protocolo e pagar a taxa."""
    link = get_object_or_404(LinkPreMatricula.objects.select_related("ano_letivo"), token=token)
    solicitacao = SolicitacaoPreMatricula.objects.filter(link=link).select_related("link__ano_letivo", "turma_desejada").first()
    if solicitacao is None:
        return redirect("pre_matricula_publica", token=token)
    reserva_perdida = False
    if solicitacao.aguardando_pagamento and not solicitacao.reserva_ativa and solicitacao.status in (Status.RECEBIDA, Status.EM_ANALISE):
        with transaction.atomic():  # prazo vencido: renova se ainda houver vaga, senão avisa
            turma = solicitacao.turma_desejada
            if turma:
                Turma.objects.select_for_update().get(pk=turma.pk)
            if turma is None or vagas.tem_vaga(turma) or solicitacao.link.ignora_vagas:
                solicitacao.reserva_expira_em = timezone.now() + timedelta(hours=configuracao.matricula_online()["reserva_horas"])
                solicitacao.save(update_fields=["reserva_expira_em"])
            else:
                reserva_perdida = True
    return render(request, "pre_matriculas/enviado.html", {
        "solicitacao": solicitacao, "pagamento": _contexto_pagamento(solicitacao), "reserva_perdida": reserva_perdida,
        **_contexto_documentos(solicitacao)})


def _contexto_documentos(solicitacao, docs_form=None):
    form = docs_form or DocumentosForm(solicitacao=solicitacao)
    faltando = solicitacao.documentos_faltando
    # Sem pedido da secretaria, só a matrícula nova em andamento recebe documentos; com pedido, vale até depois da aprovação.
    aceita = solicitacao.status != Status.REJEITADA and (
        bool(solicitacao.documentos_pedidos)
        or (not solicitacao.link.e_rematricula and solicitacao.status in (Status.RECEBIDA, Status.EM_ANALISE)))
    return {
        "faltando": faltando,
        "campos_docs": [c for c in (form.campo_de(chave) for chave, _ in faltando) if c is not None],
        "documentos": solicitacao.documentos.all(),
        "docs_form": form,
        "aceita_documentos": aceita,
    }


@require_http_methods(["POST"])
def enviar_documentos(request, token):
    """A família envia (ou completa) os documentos depois de ter feito o pedido."""
    link = get_object_or_404(LinkPreMatricula, token=token)
    solicitacao = get_object_or_404(SolicitacaoPreMatricula.objects.select_related("link__ano_letivo", "turma_desejada"), link=link)
    contexto = _contexto_documentos(solicitacao, DocumentosForm(request.POST, request.FILES, solicitacao=solicitacao))
    if not contexto["aceita_documentos"]:
        return redirect("pre_matricula_pedido", token=token)
    form = contexto["docs_form"]
    if not form.is_valid() or not form.arquivos():
        if form.is_valid():
            form.add_error(None, "Escolha pelo menos um arquivo para enviar.")
        return render(request, "pre_matriculas/enviado.html", {
            "solicitacao": solicitacao, "pagamento": _contexto_pagamento(solicitacao), **contexto}, status=400)
    salvos = salvar_documentos(solicitacao, form)
    messages.success(request, f"{salvos} arquivo{'s' if salvos != 1 else ''} recebido{'s' if salvos != 1 else ''}. Obrigado!")
    from .avisos import avisar_documentos_recebidos
    avisar_documentos_recebidos(solicitacao, request)
    return redirect("pre_matricula_pedido", token=token)


@staff_required
def documento_arquivo(request, pk):
    """Entrega o documento só para a equipe logada. Nunca é público nem fica no cache do navegador."""
    doc = get_object_or_404(DocumentoPreMatricula, pk=pk)
    resposta = FileResponse(doc.arquivo.open("rb"), content_type=doc.content_type)
    resposta["Content-Disposition"] = f'inline; filename="{doc.solicitacao.protocolo}-{doc.tipo}{PurePath(doc.arquivo.name).suffix}"'
    resposta["Cache-Control"] = "private, no-store"
    resposta["X-Content-Type-Options"] = "nosniff"
    return resposta


# ---------- formulário público (família) ----------
def _preparar_cobranca(solicitacao, link):
    """Só registra a taxa prevista. A cobrança acontece depois que a escola analisa e aceita o pedido."""
    solicitacao.taxa_valor = link.taxa_efetiva
    reserva = getattr(link, "reserva_paga", None)  # link gerado a partir de uma reserva de vaga já paga
    if reserva is not None and reserva.status == "pago":
        solicitacao.taxa_valor = reserva.valor_pago or reserva.valor
        solicitacao.pagamento_status = SolicitacaoPreMatricula.Pagamento.PAGO
        solicitacao.pago_em = reserva.pago_em or timezone.now()
        solicitacao.pagamento_forma = "mercadopago-cartao" if "cartão" in reserva.pago_forma else "mercadopago-pix"


@require_http_methods(["GET", "POST"])
def formulario_publico(request, token):
    link = get_object_or_404(LinkPreMatricula.objects.select_related("ano_letivo"), token=token)
    if link.usado_em and SolicitacaoPreMatricula.objects.filter(link=link).exists():
        return redirect("pre_matricula_pedido", token=token)  # quem já enviou vê o pedido e pode mandar documentos
    if not link.valido:
        return render(request, "pre_matriculas/link_indisponivel.html", status=410)
    aluno = link.aluno if link.e_rematricula else None
    site = link.origem == LinkPreMatricula.Origem.SITE
    opcoes = {"ano_letivo": link.ano_letivo, "aluno": aluno, "ignora_vagas": link.ignora_vagas, "exigir_turma": site}
    if request.method == "POST":
        form = SolicitacaoPreMatriculaForm(request.POST, **opcoes)
        docs = DocumentosForm(request.POST, request.FILES) if aluno is None else None
        if form.is_valid() and (docs is None or docs.is_valid()):
            lotada = False
            try:
                with transaction.atomic():
                    link = LinkPreMatricula.objects.select_for_update().get(pk=link.pk)
                    if not link.valido:
                        return render(request, "pre_matriculas/link_indisponivel.html", status=410)
                    turma = form.cleaned_data.get("turma_desejada")
                    if turma and not form.ignora_vagas:
                        Turma.objects.select_for_update().get(pk=turma.pk)  # duas famílias não levam a mesma última vaga
                        lotada = not vagas.tem_vaga(turma)
                    if not lotada:
                        solicitacao = form.save(commit=False)
                        solicitacao.link = link
                        _preparar_cobranca(solicitacao, link)
                        solicitacao.save()
                        reserva = getattr(link, "reserva_paga", None)
                        if reserva is not None:
                            reserva.solicitacao = solicitacao
                            reserva.save(update_fields=["solicitacao"])
                        link.usado_em = timezone.now()
                        link.save(update_fields=["usado_em"])
                        if docs is not None:
                            salvar_documentos(solicitacao, docs)
            except IntegrityError:  # duas pessoas enviaram ao mesmo tempo com o mesmo link
                return render(request, "pre_matriculas/link_indisponivel.html", status=410)
            if lotada:
                form.add_error("turma_desejada", "Esta turma acabou de ficar sem vagas. Escolha outra ou consulte a escola.")
            else:
                notificar_solicitacao(request, solicitacao)
                confirmar_para_familia(solicitacao, request)
                return render(request, "pre_matriculas/enviado.html", {
                    "solicitacao": solicitacao, "pagamento": _contexto_pagamento(solicitacao),
                    **_contexto_documentos(solicitacao)})
    else:
        inicial = {}
        if request.GET.get("turma", "").isdigit():
            inicial["turma_desejada"] = int(request.GET["turma"])
        form = SolicitacaoPreMatriculaForm(**opcoes, initial=inicial)
        docs = DocumentosForm() if aluno is None else None
    return render(request, "pre_matriculas/formulario.html", {
        "form": form, "docs": docs, "link": link, "taxa": link.taxa_efetiva,
        "reserva_paga": getattr(link, "reserva_paga", None)})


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


FORMAS_FINANCEIRO = {"mercadopago-pix": Cobranca.Forma.PIX, "mercadopago-cartao": Cobranca.Forma.CARTAO,
                     "pix": Cobranca.Forma.PIX}


def _lancar_taxa_paga(matricula, solicitacao):
    """Cria a cobrança da taxa já paga online e a registra como recebida, com quem pagou e como."""
    quando = timezone.localtime(solicitacao.pago_em).date() if solicitacao.pago_em else date.today()
    forma = FORMAS_FINANCEIRO.get(solicitacao.pagamento_forma, Cobranca.Forma.PIX)
    matricula.taxa_matricula = solicitacao.taxa_valor
    matricula.save(update_fields=["taxa_matricula"])
    pago = solicitacao.links_pagamento.filter(status="pago").order_by("-pago_em").first()
    c = Cobranca.objects.create(
        matricula=matricula, tipo=Cobranca.Tipo.TAXA_MATRICULA,
        descricao=(pago.descricao if pago else "Taxa de matrícula")[:120], vencimento=quando,
        valor=solicitacao.taxa_valor, observacoes=f"Paga pelo site na pré-matrícula {solicitacao.protocolo}.")
    c.registrar_pagamento(
        quando, forma, multa=Decimal("0.00"), juros=Decimal("0.00"), observacoes=c.observacoes,
        pagador_nome=solicitacao.nome_responsavel, pagador_documento=solicitacao.cpf_responsavel,
        detalhe=f"Pré-matrícula {solicitacao.protocolo} · {solicitacao.pagamento_forma or 'confirmada pela secretaria'}"
                + (f" · order Mercado Pago {solicitacao.cobranca_id}" if solicitacao.cobranca_id else ""))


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
    if solicitacao.pagamento_status == Pag.PAGO and solicitacao.taxa_valor > Decimal("0.00"):
        _lancar_taxa_paga(matricula, solicitacao)  # a taxa já foi paga pelo site: entra no Financeiro como recebida
    elif d["taxa_matricula"] > Decimal("0.00"):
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


def _aceitar(request, solicitacao):
    """Aceita o pedido: reserva a vaga, cobra a taxa (se houver) e deixa pronto o e-mail com o link de pagamento."""
    Pag = SolicitacaoPreMatricula.Pagamento
    turma = solicitacao.turma_desejada
    with transaction.atomic():
        if turma:
            Turma.objects.select_for_update().get(pk=turma.pk)
            if not solicitacao.link.ignora_vagas and not vagas.tem_vaga(turma):
                messages.error(request, f"A turma {turma.nome} não tem vagas. Use um link de vaga extra ou escolha outra turma.")
                return False
        solicitacao.aceita_em = timezone.now()
        solicitacao.status = Status.EM_ANALISE
        campos = ["aceita_em", "status"]
        if solicitacao.taxa_valor and solicitacao.taxa_valor > 0 and solicitacao.pagamento_status != Pag.PAGO:
            solicitacao.pagamento_status = Pag.PENDENTE
            solicitacao.reserva_expira_em = timezone.now() + timedelta(hours=configuracao.matricula_online()["reserva_horas"])
            campos += ["pagamento_status", "reserva_expira_em"]
        solicitacao.save(update_fields=campos)
    if solicitacao.aguardando_pagamento:
        mercadopago.criar_cobranca_pix(solicitacao)
    return True


def _reabrir_reserva(request, solicitacao):
    """Reenvio do aviso com a reserva vencida: renova o prazo se ainda houver vaga."""
    if solicitacao.aguardando_pagamento and not solicitacao.reserva_ativa:
        turma = solicitacao.turma_desejada
        with transaction.atomic():
            if turma:
                Turma.objects.select_for_update().get(pk=turma.pk)
                if not solicitacao.link.ignora_vagas and not vagas.tem_vaga(turma):
                    messages.error(request, f"A reserva venceu e a turma {turma.nome} já não tem vagas.")
                    return False
            solicitacao.reserva_expira_em = timezone.now() + timedelta(hours=configuracao.matricula_online()["reserva_horas"])
            solicitacao.save(update_fields=["reserva_expira_em"])
        if solicitacao.cobranca_id:  # o PIX anterior venceu com a reserva
            mercadopago.limpar_cobranca(solicitacao)
    if solicitacao.aguardando_pagamento and not solicitacao.cobranca_id:
        mercadopago.criar_cobranca_pix(solicitacao)
    return True


MAXIMO_DOCUMENTOS_EXTRAS = 10


def _contexto_painel_documentos(request, solicitacao):
    return {"docs_situacao": solicitacao.documentos_situacao,
            "outros_pendentes": "\n".join(r for c, r in solicitacao.documentos_faltando if c.startswith("outro:")),
            "link_docs": request.build_absolute_uri(reverse("pre_matricula_pedido", args=[solicitacao.link.token])) + "#documentos"}


def _pedir_documentos(request, solicitacao):
    """A secretaria escolhe quais documentos quer (os padrão que faltam e/ou outros, um por linha) e a família recebe o e-mail."""
    validos = {v for v, _ in DocumentoPreMatricula.Tipo.choices if v != DocumentoPreMatricula.Tipo.OUTRO}
    chaves = [c for c in request.POST.getlist("docs") if c in validos and not solicitacao.documento_enviado(c)]
    extras = []
    for linha in request.POST.get("outros", "").splitlines():
        nome = " ".join(linha.split())[:80]
        chave = f"outro:{nome}"
        if nome and chave not in extras and not solicitacao.documento_enviado(chave):
            extras.append(chave)
    if len(extras) > MAXIMO_DOCUMENTOS_EXTRAS:
        messages.error(request, f"Peça no máximo {MAXIMO_DOCUMENTOS_EXTRAS} documentos extras de uma vez.")
        return
    if not chaves and not extras:
        messages.error(request, "Marque pelo menos um documento que falta ou escreva o nome de outro documento.")
        return
    solicitacao.documentos_pedidos = chaves + extras
    solicitacao.save(update_fields=["documentos_pedidos"])
    if request.POST.get("enviar") == "link":
        messages.success(request, "Pedido de documentos registrado. Copie o link e envie para a família por WhatsApp.")
    elif solicitacao.email:
        cobrar_documentos(solicitacao, request)
        messages.success(request, f"E-mail pedindo {len(chaves) + len(extras)} documento(s) enviado para {solicitacao.email}.")
    else:
        messages.warning(request, "Pedido registrado, mas a família não informou e-mail. Copie o link e envie por WhatsApp.")


@staff_required
@require_http_methods(["GET", "POST"])
def analisar_solicitacao(request, pk):
    solicitacao = get_object_or_404(
        SolicitacaoPreMatricula.objects.select_related(
            "link__ano_letivo", "turma_desejada", "aluno_criado", "matricula_criada"), pk=pk)
    ano = solicitacao.link.ano_letivo

    if request.method == "POST" and request.POST.get("acao") == "pedir_documentos" and solicitacao.status != Status.REJEITADA:
        _pedir_documentos(request, solicitacao)
        return redirect(f"{reverse('pre_matricula_analisar', args=[pk])}#documentos")

    if solicitacao.status == Status.APROVADA:  # só leitura, com atalhos para o que foi criado
        return render(request, "pre_matriculas/analisar.html", {
            "solicitacao": solicitacao, "somente_leitura": True, **_contexto_painel_documentos(request, solicitacao)})

    acao = request.POST.get("acao") if request.method == "POST" else None
    if acao == "em_analise":
        if solicitacao.status == Status.RECEBIDA:
            solicitacao.status = Status.EM_ANALISE
            solicitacao.save(update_fields=["status"])
            messages.success(request, "Solicitação marcada como em análise.")
        return redirect("pre_matricula_analisar", pk=pk)
    em_andamento = solicitacao.status in (Status.RECEBIDA, Status.EM_ANALISE)
    if acao == "aceitar" and em_andamento and not solicitacao.aceita:
        if _aceitar(request, solicitacao):
            if solicitacao.email:
                avisar_aceite(solicitacao, request)
                messages.success(request, f"Pedido aceito. E-mail enviado para {solicitacao.email}"
                                 + (" com o link de pagamento." if solicitacao.aguardando_pagamento else "."))
            else:
                messages.warning(request, "Pedido aceito, mas a família não informou e-mail. Copie o link do pedido e envie por WhatsApp.")
        return redirect("pre_matricula_analisar", pk=pk)
    if acao == "reenviar_aceite" and em_andamento and solicitacao.aceita:
        if solicitacao.email and _reabrir_reserva(request, solicitacao):
            avisar_aceite(solicitacao, request)
            messages.success(request, f"E-mail reenviado para {solicitacao.email}.")
        elif not solicitacao.email:
            messages.warning(request, "A família não informou e-mail.")
        return redirect("pre_matricula_analisar", pk=pk)
    if acao == "cobrar_documentos" and em_andamento and solicitacao.documentos_faltando:
        if solicitacao.email:
            cobrar_documentos(solicitacao, request)
            messages.success(request, f"Cobrança de documentos enviada para {solicitacao.email}.")
        else:
            messages.warning(request, "A família não informou e-mail. Copie o link dos documentos e envie por WhatsApp.")
        return redirect("pre_matricula_analisar", pk=pk)
    if acao in ("confirmar_pagamento", "dispensar_taxa") and (
            solicitacao.aguardando_pagamento or (acao == "dispensar_taxa" and solicitacao.taxa_em_aberto)):
        Pag = SolicitacaoPreMatricula.Pagamento
        if acao == "confirmar_pagamento":
            solicitacao.pagamento_status, solicitacao.pago_em, solicitacao.pagamento_forma = Pag.PAGO, timezone.now(), "pix"
            aviso = "Pagamento confirmado. A vaga está garantida para esta família."
        else:
            solicitacao.pagamento_status, solicitacao.taxa_valor, solicitacao.reserva_expira_em = Pag.NAO_EXIGIDO, 0, None
            aviso = "Taxa dispensada para esta família."
        solicitacao.save(update_fields=["pagamento_status", "pago_em", "pagamento_forma", "taxa_valor", "reserva_expira_em"])
        messages.success(request, aviso)
        return redirect("pre_matricula_analisar", pk=pk)
    if acao in ("gerar_link_pagamento", "enviar_link_pagamento") and em_andamento and solicitacao.aceita and solicitacao.taxa_em_aberto:
        from financeiro import links
        base = f"{request.scheme}://{request.get_host()}"
        link = links.link_da_solicitacao(solicitacao, request.user)
        links.preparar_link(link, base)
        if acao == "enviar_link_pagamento":
            if solicitacao.email:
                enviar_link_taxa(solicitacao, links.url_publica(link, base))
                messages.success(request, f"Link de pagamento enviado para {solicitacao.email}.")
            else:
                messages.warning(request, "A família não informou e-mail. Copie o link e envie por WhatsApp.")
        else:
            messages.success(request, "Link de pagamento pronto: copie o endereço abaixo e envie para a família.")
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
            elif (turma.vagas is not None and turma.ocupacao >= turma.vagas
                  and not solicitacao.link.ignora_vagas):
                form.add_error("turma", "Esta turma não possui vagas disponíveis.")
            elif solicitacao.taxa_em_aberto and not request.POST.get("aprovar_sem_pagamento"):
                form.add_error(None, "A taxa de matrícula ainda não foi paga. Aceite o pedido para enviar o link de pagamento, "
                                     "confirme o pagamento, dispense a taxa ou marque que quer aprovar mesmo assim.")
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
                                 "Falta gerar as mensalidades na seção Financeiro desta matrícula. "
                                 "Quando quiser avisar a família, use o botão \"Enviar e-mail\" nesta página.")
                    return redirect("matricula_detail", pk=matricula.pk)
    else:
        form = AprovarPreMatriculaForm(
            ano_letivo=ano,
            initial={"turma": solicitacao.turma_desejada,
                     "mensalidade": configuracao.mensalidade_sugerida(solicitacao.turma_desejada) or "0.00", "taxa_matricula": "0.00",
                     "tipo": "rematricula" if rematricula else "nova", "usar_aluno_existente": rematricula},
        )
    link_pag = solicitacao.links_pagamento.filter(status="aberto").first() if solicitacao.taxa_em_aberto else None
    return render(request, "pre_matriculas/analisar.html", {
        "solicitacao": solicitacao, "form": form, "existente": existente, "somente_leitura": False,
        "rematricula": rematricula, "link_pagamento": link_pag, **_contexto_painel_documentos(request, solicitacao),
        "link_pagamento_url": request.build_absolute_uri(reverse("link_pagamento_publico", args=[link_pag.token])) if link_pag else "",
    })
