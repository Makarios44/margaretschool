import json
from datetime import date

from django import forms
from django.core.exceptions import ValidationError

from core.forms import BootstrapFormMixin
from matriculas.models import Turma

from .models import SolicitacaoPreMatricula
from .arquivos import CampoArquivos
from administracao.configuracao import mensalidades_por_turma
from .vagas import tem_vaga
from .validadores import cpf_valido, formatar_cpf, formatar_telefone, nome_completo


class SolicitacaoPreMatriculaForm(BootstrapFormMixin, forms.ModelForm):
    confirmar_dados = forms.BooleanField(
        label="Confirmo que as informações fornecidas são verdadeiras e autorizo seu uso para análise da solicitação de matrícula.",
        required=True,
    )

    cep = forms.CharField(
        label="CEP", required=False, max_length=9,
        help_text="Digite o CEP e o endereço é preenchido sozinho (você pode corrigir).")
    tem_cuidados = forms.ChoiceField(
        label="A criança tem alergia, restrição alimentar, usa medicação ou precisa de algum cuidado especial?",
        choices=(("nao", "Não"), ("sim", "Sim")), widget=forms.RadioSelect, initial=None)

    class Meta:
        model = SolicitacaoPreMatricula
        fields = [
            "nome_crianca", "data_nascimento", "sexo", "naturalidade", "certidao_nascimento",
            "endereco", "bairro", "cidade", "alergias", "observacoes_cuidado",
            "nome_responsavel", "parentesco", "cpf_responsavel", "telefone", "email", "profissao",
            "responsavel_legal", "responsavel_financeiro",
            "contato_emergencia_nome", "contato_emergencia_parentesco", "contato_emergencia_telefone",
            "contato_pode_buscar", "turma_desejada", "observacoes_familia",
        ]
        widgets = {
            "data_nascimento": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "alergias": forms.Textarea(attrs={"rows": 2}),
            "observacoes_cuidado": forms.Textarea(attrs={"rows": 2}),
            "observacoes_familia": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, ano_letivo=None, aluno=None, ignora_vagas=False, exigir_turma=False, **kwargs):
        self.ignora_vagas = ignora_vagas or aluno is not None
        if aluno is not None:  # rematrícula: já traz o que a escola conhece da criança
            inicial = {
                "nome_crianca": aluno.nome, "data_nascimento": aluno.data_nascimento, "sexo": aluno.sexo,
                "naturalidade": aluno.naturalidade, "certidao_nascimento": aluno.certidao_nascimento,
                "endereco": aluno.endereco, "bairro": aluno.bairro, "cidade": aluno.cidade,
                "alergias": aluno.alergias, "observacoes_cuidado": aluno.observacoes_cuidado,
            }
            resp = aluno.responsaveis.filter(responsavel_financeiro=True).first() or aluno.responsaveis.first()
            if resp:
                inicial.update(nome_responsavel=resp.nome, parentesco=resp.parentesco)
            kwargs["initial"] = {**inicial, **kwargs.get("initial", {})}
        super().__init__(*args, **kwargs)
        self.aluno = aluno
        if aluno is not None:  # nome e nascimento não mudam por aqui: quem é a criança é decidido pela escola
            for campo in ("nome_crianca", "data_nascimento", "sexo"):
                self.fields[campo].disabled = True
        self.order_fields([
            "nome_crianca", "data_nascimento", "sexo", "naturalidade", "certidao_nascimento",
            "endereco", "bairro", "cidade", "alergias", "observacoes_cuidado",
            "nome_responsavel", "parentesco", "cpf_responsavel", "telefone", "email", "profissao",
            "responsavel_legal", "responsavel_financeiro",
            "contato_emergencia_nome", "contato_emergencia_parentesco", "contato_emergencia_telefone",
            "contato_pode_buscar", "turma_desejada", "observacoes_familia", "confirmar_dados",
        ])
        for campo in ("contato_emergencia_nome", "contato_emergencia_parentesco", "contato_emergencia_telefone"):
            self.fields[campo].required = True
        self.fields["turma_desejada"].required = exigir_turma
        if ano_letivo:
            turmas = Turma.objects.filter(ano_letivo=ano_letivo).order_by("nome", "turno")
            if not self.ignora_vagas:  # turma lotada não aparece, a não ser que o link seja de vaga extra
                turmas = turmas.filter(pk__in=[t.pk for t in turmas if tem_vaga(t)])
            self.fields["turma_desejada"].queryset = turmas
            self.fields["turma_desejada"].help_text = (
                "A preferência será analisada pela secretaria e não garante vaga."
                if not exigir_turma else "A vaga fica reservada para você quando o pedido é enviado.")
        self.fields["responsavel_legal"].initial = True
        self.fields["responsavel_financeiro"].initial = True
        self._ajustar_campos(aluno)

    def _ajustar_campos(self, aluno):
        """Dados essenciais obrigatórios, dicas claras e atributos que o celular usa para ajudar a digitar."""
        for campo in ("endereco", "cidade", "cpf_responsavel", "email", "parentesco"):
            self.fields[campo].required = True
        self.fields["tem_cuidados"].widget.attrs["class"] = "form-check-input"
        if aluno is not None and (aluno.alergias or aluno.observacoes_cuidado):
            self.fields["tem_cuidados"].initial = "sim"
        rotulos = {
            "nome_crianca": "Nome completo da criança", "nome_responsavel": "Nome completo do responsável",
            "cpf_responsavel": "CPF do responsável", "telefone": "Telefone / WhatsApp do responsável",
            "email": "E-mail do responsável", "endereco": "Rua e número", "cidade": "Cidade",
            "contato_emergencia_nome": "Nome do contato de emergência",
            "contato_emergencia_telefone": "Telefone do contato de emergência",
            "certidao_nascimento": "Nº da certidão de nascimento (se tiver à mão)",
            "profissao": "Profissão (opcional)", "naturalidade": "Cidade onde nasceu (opcional)",
            "alergias": "Quais alergias ou restrições?", "observacoes_cuidado": "Medicação ou outro cuidado (opcional)",
            "observacoes_familia": "Quer nos contar mais alguma coisa? (opcional)",
            "responsavel_financeiro": "Eu sou quem paga as mensalidades",
            "responsavel_legal": "Eu sou responsável legal pela criança",
        }
        for campo, rotulo in rotulos.items():
            self.fields[campo].label = rotulo
        dicas = {
            "cpf_responsavel": "Só números. É usado no contrato e na cobrança das mensalidades.",
            "telefone": "Com DDD. A secretaria fala com você por aqui.",
            "email": "Você recebe a confirmação e, depois, os avisos da escola.",
            "contato_emergencia_nome": "Outra pessoa que a escola possa chamar se não falar com você.",
            "certidao_nascimento": "Se não tiver agora, pode deixar em branco e entregar na secretaria.",
        }
        for campo, dica in dicas.items():
            self.fields[campo].help_text = dica
        attrs = {
            "nome_crianca": {"autocomplete": "off", "autocapitalize": "words"},
            "nome_responsavel": {"autocomplete": "name", "autocapitalize": "words"},
            "cpf_responsavel": {"inputmode": "numeric", "autocomplete": "off", "placeholder": "000.000.000-00", "maxlength": "14", "data-mascara": "cpf"},
            "telefone": {"inputmode": "tel", "autocomplete": "tel-national", "placeholder": "(84) 99999-9999", "maxlength": "16", "data-mascara": "telefone"},
            "email": {"inputmode": "email", "autocomplete": "email", "placeholder": "nome@email.com"},
            "contato_emergencia_telefone": {"inputmode": "tel", "autocomplete": "off", "placeholder": "(84) 99999-9999", "maxlength": "16", "data-mascara": "telefone"},
            "cep": {"inputmode": "numeric", "autocomplete": "postal-code", "placeholder": "00000-000", "maxlength": "9", "data-mascara": "cep"},
            "endereco": {"autocomplete": "address-line1"},
            "bairro": {"autocomplete": "address-level3"},
            "cidade": {"autocomplete": "address-level2"},
        }
        for campo, valores in attrs.items():
            self.fields[campo].widget.attrs.update(valores)

    def clean_nome_crianca(self):
        return nome_completo(self.cleaned_data["nome_crianca"], "nome da criança")

    def clean_nome_responsavel(self):
        return nome_completo(self.cleaned_data["nome_responsavel"], "nome do responsável")

    def clean_cpf_responsavel(self):
        cpf = self.cleaned_data["cpf_responsavel"]
        if not cpf_valido(cpf):
            raise ValidationError("CPF inválido. Confira os 11 números.")
        return formatar_cpf(cpf)

    def clean_telefone(self):
        return formatar_telefone(self.cleaned_data["telefone"])

    def clean_contato_emergencia_telefone(self):
        return formatar_telefone(self.cleaned_data["contato_emergencia_telefone"])

    def clean_data_nascimento(self):
        nascimento = self.cleaned_data["data_nascimento"]
        hoje = date.today()
        if nascimento > hoje:
            raise ValidationError("A data de nascimento não pode estar no futuro.")
        if nascimento.year < hoje.year - 18:
            raise ValidationError("Confira o ano de nascimento: a escola atende crianças.")
        return nascimento

    def clean(self):
        dados = super().clean()
        if dados.get("tem_cuidados") == "sim" and not (dados.get("alergias", "").strip() or dados.get("observacoes_cuidado", "").strip()):
            self.add_error("alergias", "Conte qual é a alergia, restrição ou cuidado.")
        if dados.get("tem_cuidados") == "nao":
            dados["alergias"] = ""
            dados["observacoes_cuidado"] = ""
        return dados


class DocumentosForm(BootstrapFormMixin, forms.Form):
    """Documentos da criança e da família. Podem ser enviados junto com o pedido ou depois, pelo link."""
    doc_certidao = CampoArquivos(label="Certidão de nascimento da criança")
    doc_vacina = CampoArquivos(label="Cartão de vacina")
    doc_responsavel = CampoArquivos(label="RG e CPF do responsável", help_text="Pode enviar frente e verso, ou os dois documentos.")
    doc_residencia = CampoArquivos(label="Comprovante de residência", help_text="Conta de água, luz ou telefone recente.")

    CAMPOS = {"doc_certidao": "certidao", "doc_vacina": "vacina", "doc_responsavel": "responsavel", "doc_residencia": "residencia"}

    def __init__(self, *args, solicitacao=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.campos = dict(self.CAMPOS)  # nome do campo -> chave do documento ("certidao" ou "outro:Rótulo")
        if solicitacao is not None:  # documentos extras pedidos pela secretaria
            extras = [c for c in solicitacao.documentos_pedidos if c.startswith("outro:")]
            for i, chave in enumerate(extras):
                nome = f"doc_outro_{i}"
                self.fields[nome] = CampoArquivos(label=chave.split(":", 1)[1])
                self.campos[nome] = chave

    def arquivos(self):
        """[(chave, arquivo)] de tudo o que foi anexado."""
        return [(chave, a) for campo, chave in self.campos.items() for a in self.cleaned_data.get(campo, [])]

    def campo_de(self, chave):
        return next((self[nome] for nome, c in self.campos.items() if c == chave), None)


class AprovarPreMatriculaForm(BootstrapFormMixin, forms.Form):
    turma = forms.ModelChoiceField(queryset=Turma.objects.none(), label="Turma confirmada")
    mensalidade = forms.DecimalField(max_digits=8, decimal_places=2, min_value=0, label="Mensalidade (R$)")
    taxa_matricula = forms.DecimalField(max_digits=8, decimal_places=2, min_value=0, initial=0, label="Taxa de matrícula (R$)")
    dia_vencimento = forms.IntegerField(min_value=1, max_value=28, initial=10, label="Dia de vencimento")
    tipo = forms.ChoiceField(choices=(("nova", "Matrícula nova"), ("rematricula", "Rematrícula")), initial="nova", label="Tipo")
    usar_aluno_existente = forms.BooleanField(
        required=False, label="Usar o cadastro existente deste aluno (não criar outro)",
        help_text="Só aparece quando já existe um aluno com o mesmo nome e data de nascimento.",
    )

    def __init__(self, *args, ano_letivo=None, **kwargs):
        super().__init__(*args, **kwargs)
        qs = Turma.objects.select_related("ano_letivo").order_by("nome", "turno")
        if ano_letivo:
            qs = qs.filter(ano_letivo=ano_letivo)
        self.fields["turma"].queryset = qs
        self.fields["mensalidade"].widget.attrs["data-valores"] = json.dumps(mensalidades_por_turma(qs))
        self.fields["mensalidade"].help_text = "Sugerida pela tabela de valores da escola; pode ajustar."
