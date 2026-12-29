import secrets
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils import timezone

from django.core.files.storage import FileSystemStorage

from alunos.models import Aluno, Responsavel
from matriculas.models import AnoLetivo, Matricula, Turma


def armazenamento_privado():
    """Documentos dos alunos ficam FORA de MEDIA_ROOT e só saem pelo sistema, para a equipe logada."""
    return FileSystemStorage(location=settings.MIDIA_PRIVADA)


def caminho_documento(instance, nome_original):
    from .arquivos import nome_seguro

    return nome_seguro(instance, nome_original)


def gerar_token():
    return secrets.token_urlsafe(32)

def expiracao_padrao():
    return timezone.now() + timedelta(days=14)


class LinkPreMatricula(models.Model):
    class Tipo(models.TextChoices):
        NOVA = "nova", "Matrícula nova"
        REMATRICULA = "rematricula", "Rematrícula"

    class Origem(models.TextChoices):
        EQUIPE = "equipe", "Gerado pela equipe"
        SITE = "site", "Matrícula pelo site"

    tipo = models.CharField(max_length=12, choices=Tipo.choices, default=Tipo.NOVA)
    # Só nos links de rematrícula: o aluno que já está cadastrado.
    aluno = models.ForeignKey(Aluno, null=True, blank=True, on_delete=models.PROTECT, related_name="links_rematricula")
    token = models.CharField(max_length=64, unique=True, default=gerar_token, editable=False)
    ano_letivo = models.ForeignKey(AnoLetivo, on_delete=models.PROTECT, related_name="links_pre_matricula")
    criado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                                   related_name="links_pre_matricula_criados")
    origem = models.CharField(max_length=10, choices=Origem.choices, default=Origem.EQUIPE)
    # Vaga extra: a família consegue enviar mesmo com a turma lotada.
    ignora_vagas = models.BooleanField(default=False)
    # Taxa específica deste link. Em branco = a taxa padrão da escola (só matrícula nova); 0 = isenta.
    valor_taxa = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    expira_em = models.DateTimeField(default=expiracao_padrao)
    usado_em = models.DateTimeField(null=True, blank=True)
    ativo = models.BooleanField(default=True)
    observacoes_internas = models.CharField(max_length=250, blank=True)

    class Meta:
        ordering = ["-criado_em"]
        verbose_name = "link de pré-matrícula"
        verbose_name_plural = "links de pré-matrícula"

    def __str__(self):
        return f"Link para {self.ano_letivo} ({self.criado_em:%d/%m/%Y})"

    @property
    def e_rematricula(self):
        return self.tipo == self.Tipo.REMATRICULA

    @property
    def taxa_efetiva(self):
        """Quanto será cobrado de quem usar este link."""
        from administracao import configuracao

        if self.valor_taxa is not None:
            return self.valor_taxa
        if self.e_rematricula:
            return Decimal("0.00")
        return configuracao.matricula_online()["taxa"]

    @property
    def valido(self):
        return self.ativo and self.usado_em is None and self.expira_em > timezone.now()

    @property
    def situacao(self):
        if not self.ativo:
            return "desativado"
        if self.usado_em:
            return "usado"
        if self.expira_em <= timezone.now():
            return "expirado"
        return "aguardando"

    @property
    def situacao_display(self):
        return {"desativado": "Desativado", "usado": "Usado", "expirado": "Expirado",
                "aguardando": "Aguardando a família"}[self.situacao]


class SolicitacaoPreMatricula(models.Model):
    class Status(models.TextChoices):
        RECEBIDA = "recebida", "Recebida"
        EM_ANALISE = "em_analise", "Em análise"
        APROVADA = "aprovada", "Aprovada"
        REJEITADA = "rejeitada", "Rejeitada"

    class Pagamento(models.TextChoices):
        NAO_EXIGIDO = "nao_exigido", "Sem cobrança"
        PENDENTE = "pendente", "Aguardando pagamento"
        PAGO = "pago", "Pago"

    link = models.OneToOneField(LinkPreMatricula, on_delete=models.PROTECT, related_name="solicitacao")
    # Documentos que a secretaria pediu à família (chaves: "certidao"... ou "outro:Rótulo"). Vazio = o padrão.
    documentos_pedidos = models.JSONField(default=list, blank=True)
    taxa_valor = models.DecimalField("Taxa de matrícula (R$)", max_digits=8, decimal_places=2, default=0)
    pagamento_status = models.CharField(max_length=12, choices=Pagamento.choices, default=Pagamento.NAO_EXIGIDO)
    pago_em = models.DateTimeField(null=True, blank=True)
    pagamento_forma = models.CharField(max_length=20, blank=True)
    # Enquanto o pagamento está pendente, a vaga fica reservada até este momento.
    reserva_expira_em = models.DateTimeField(null=True, blank=True)
    # A escola analisa o pedido e, se aceitar, cobra a taxa e a vaga fica reservada a partir daqui.
    aceita_em = models.DateTimeField(null=True, blank=True)
    # Cobrança PIX no Mercado Pago (vazios quando o pagamento é pelo PIX estático da escola)
    cobranca_id = models.CharField(max_length=40, blank=True, db_index=True)
    cobranca_url = models.URLField(max_length=500, blank=True)
    pix_copia_cola = models.TextField(blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.RECEBIDA)
    enviada_em = models.DateTimeField(auto_now_add=True)

    # Dados da criança
    nome_crianca = models.CharField("Nome completo da criança", max_length=150)
    data_nascimento = models.DateField("Data de nascimento")
    sexo = models.CharField("Sexo", max_length=1, choices=(("F", "Feminino"), ("M", "Masculino")), blank=True)
    naturalidade = models.CharField(max_length=100, blank=True)
    certidao_nascimento = models.CharField(max_length=40, blank=True)
    endereco = models.CharField(max_length=200, blank=True)
    bairro = models.CharField(max_length=80, blank=True)
    cidade = models.CharField(max_length=80, blank=True)
    alergias = models.TextField(blank=True)
    observacoes_cuidado = models.TextField(blank=True)

    # Responsável principal
    nome_responsavel = models.CharField("Nome completo do responsável", max_length=150)
    parentesco = models.CharField(max_length=10, choices=(
        ("mae", "Mãe"), ("pai", "Pai"), ("avo_f", "Avó"), ("avo_m", "Avô"),
        ("tio", "Tio(a)"), ("tutor", "Tutor(a) legal"), ("outro", "Outro"),
    ))
    cpf_responsavel = models.CharField(max_length=14, blank=True)
    telefone = models.CharField(max_length=20)
    email = models.EmailField(blank=True)
    profissao = models.CharField(max_length=80, blank=True)
    endereco_responsavel_diferente = models.BooleanField(default=False)
    responsavel_legal = models.BooleanField(default=True)
    responsavel_financeiro = models.BooleanField(default=True)

    # Contato de emergência (o cadastro do aluno exige ao menos um)
    contato_emergencia_nome = models.CharField("Nome do contato de emergência", max_length=150, blank=True)
    contato_emergencia_parentesco = models.CharField(
        "Relação com a criança", max_length=50, blank=True, help_text="Ex.: tia, vizinha, madrinha")
    contato_emergencia_telefone = models.CharField("Telefone do contato de emergência", max_length=20, blank=True)
    contato_pode_buscar = models.BooleanField("Esta pessoa pode buscar a criança na escola", default=False)

    turma_desejada = models.ForeignKey(Turma, null=True, blank=True, on_delete=models.PROTECT, related_name="solicitacoes_pre_matricula")
    observacoes_familia = models.TextField(blank=True)
    observacoes_secretaria = models.TextField(blank=True)
    aluno_criado = models.ForeignKey(Aluno, null=True, blank=True, on_delete=models.PROTECT, related_name="solicitacoes_pre_matricula")
    matricula_criada = models.ForeignKey(Matricula, null=True, blank=True, on_delete=models.PROTECT, related_name="solicitacoes_origem")

    @property
    def aceita(self):
        return self.aceita_em is not None

    @property
    def taxa_em_aberto(self):
        """Há taxa a receber que ainda não foi paga nem dispensada."""
        return bool(self.taxa_valor and self.taxa_valor > 0 and self.pagamento_status != self.Pagamento.PAGO)

    @property
    def documentos_exigidos(self):
        """[(chave, rótulo)] do que a escola exige deste pedido.

        Sem pedido específico da secretaria: os 4 documentos da matrícula nova (rematrícula não exige nenhum).
        Com `documentos_pedidos`: exatamente o que a secretaria marcou, mais os documentos extras ("outro:Rótulo").
        """
        padrao = [(v, r) for v, r in DocumentoPreMatricula.Tipo.choices if v != DocumentoPreMatricula.Tipo.OUTRO]
        if not self.documentos_pedidos:
            return [] if self.link.e_rematricula else padrao
        nomes = dict(padrao)
        return [(c, nomes[c] if c in nomes else c.split(":", 1)[1]) for c in self.documentos_pedidos
                if c in nomes or c.startswith("outro:")]

    def documento_enviado(self, chave):
        if chave.startswith("outro:"):
            return self.documentos.filter(tipo=DocumentoPreMatricula.Tipo.OUTRO, rotulo=chave.split(":", 1)[1]).exists()
        return self.documentos.filter(tipo=chave).exists()

    @property
    def documentos_faltando(self):
        """Documentos exigidos que ainda não foram enviados, como [(chave, rótulo)]."""
        return [(c, r) for c, r in self.documentos_exigidos if not self.documento_enviado(c)]

    @property
    def documentos_situacao(self):
        """Para a tela da secretaria: os 4 documentos padrão e os extras, cada um com enviado/exigido."""
        exigidos = {c for c, _ in self.documentos_exigidos}
        itens = [(v, r) for v, r in DocumentoPreMatricula.Tipo.choices if v != DocumentoPreMatricula.Tipo.OUTRO]
        itens += [(c, c.split(":", 1)[1]) for c in self.documentos_pedidos if c.startswith("outro:")]
        return [{"chave": c, "rotulo": r, "enviado": self.documento_enviado(c), "exigido": c in exigidos} for c, r in itens]

    @property
    def documentos_completos(self):
        return not self.documentos_faltando

    @property
    def reserva_ativa(self):
        return bool(self.reserva_expira_em and self.reserva_expira_em > timezone.now())

    @property
    def aguardando_pagamento(self):
        return self.pagamento_status == self.Pagamento.PENDENTE

    @property
    def protocolo(self):
        """Número que a família guarda para falar com a secretaria. Ex.: MS2027-00012"""
        return f"MS{self.link.ano_letivo.ano}-{self.pk:05d}"

    class Meta:
        ordering = ["-enviada_em"]
        verbose_name = "solicitação de pré-matrícula"
        verbose_name_plural = "solicitações de pré-matrícula"

    def __str__(self):
        return f"{self.nome_crianca} — {self.get_status_display()}"


class DocumentoPreMatricula(models.Model):
    class Tipo(models.TextChoices):
        CERTIDAO = "certidao", "Certidão de nascimento da criança"
        VACINA = "vacina", "Cartão de vacina"
        RESPONSAVEL = "responsavel", "RG e CPF do responsável"
        RESIDENCIA = "residencia", "Comprovante de residência"
        OUTRO = "outro", "Outro documento"

    solicitacao = models.ForeignKey(SolicitacaoPreMatricula, on_delete=models.CASCADE, related_name="documentos")
    tipo = models.CharField(max_length=12, choices=Tipo.choices)
    rotulo = models.CharField(max_length=80, blank=True)  # nome do documento quando o tipo é "outro"
    arquivo = models.FileField(upload_to=caminho_documento, storage=armazenamento_privado, max_length=150)
    nome_original = models.CharField(max_length=150)
    content_type = models.CharField(max_length=40)
    tamanho = models.PositiveIntegerField(default=0)
    enviado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["tipo", "enviado_em"]

    @property
    def titulo(self):
        return self.rotulo if self.tipo == self.Tipo.OUTRO and self.rotulo else self.get_tipo_display()

    def __str__(self):
        return f"{self.titulo} — {self.nome_original}"
