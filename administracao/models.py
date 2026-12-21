from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class ConfiguracaoEscola(models.Model):
    """Dados da escola e regras editáveis pela tela de Administração.

    Campos em branco usam o valor padrão de config/settings.py (ou das variáveis de ambiente).
    """

    nome = models.CharField("Nome da escola", max_length=120, blank=True)
    cnpj = models.CharField("CNPJ", max_length=20, blank=True)
    inep = models.CharField("Código INEP", max_length=20, blank=True)
    mantenedora = models.CharField("Mantenedora", max_length=150, blank=True)
    endereco = models.CharField("Endereço", max_length=200, blank=True)
    cidade = models.CharField("Cidade/UF", max_length=80, blank=True,
                              help_text="Aparece na data dos documentos e no foro do contrato. Ex.: Natal/RN")
    telefone = models.CharField("Telefone", max_length=30, blank=True)
    ato_autorizacao = models.CharField(
        "Ato de credenciamento/autorização", max_length=200, blank=True,
        help_text="Ex.: Resolução nº 10/2020 do Conselho Municipal de Educação")
    diretor = models.CharField("Direção (nome)", max_length=120, blank=True)
    diretor_ato = models.CharField("Ato de designação da direção", max_length=150, blank=True)
    secretario = models.CharField("Secretário(a) escolar (nome)", max_length=120, blank=True)
    secretario_ato = models.CharField("Ato de designação do(a) secretário(a)", max_length=150, blank=True)

    instagram = models.CharField("Instagram", max_length=80, blank=True,
                                 help_text="Só o nome do perfil, sem @ e sem endereço. Aparece na página inicial.")
    slogan = models.CharField("Frase de destaque da página inicial", max_length=140, blank=True)
    apresentacao = models.CharField("Texto de apresentação da página inicial", max_length=300, blank=True)

    multa_percentual = models.DecimalField(
        "Multa por atraso (%)", max_digits=5, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        help_text="Use 0 para não cobrar. Deixe em branco para usar o padrão do sistema (2%).")
    juros_mensal_percentual = models.DecimalField(
        "Juros ao mês (%)", max_digits=5, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        help_text="Proporcional aos dias de atraso. Use 0 para não cobrar. Em branco = padrão (1%).")

    calendario_uf = models.CharField("UF do calendário", max_length=2, blank=True,
                                     help_text="Usada para carregar os feriados estaduais. Ex.: RN")
    calendario_municipio = models.CharField("Município do calendário", max_length=80, blank=True,
                                            help_text="Usado para os feriados municipais. Ex.: Natal")

    # Tabela de mensalidades (sugestão ao matricular; o valor final é editável em cada matrícula)
    mensalidade_infantil_integral = models.DecimalField(
        "Educação Infantil — tempo integral (R$)", max_digits=8, decimal_places=2, default=Decimal("898.00"),
        validators=[MinValueValidator(0)])
    mensalidade_fundamental_integral = models.DecimalField(
        "Ensino Fundamental — tempo integral (R$)", max_digits=8, decimal_places=2, default=Decimal("995.00"),
        validators=[MinValueValidator(0)])
    mensalidade_infantil_parcial = models.DecimalField(
        "Educação Infantil — manhã ou tarde (R$)", max_digits=8, decimal_places=2, default=Decimal("459.00"),
        validators=[MinValueValidator(0)])
    mensalidade_fundamental_parcial = models.DecimalField(
        "Ensino Fundamental — manhã ou tarde (R$)", max_digits=8, decimal_places=2, default=Decimal("469.00"),
        validators=[MinValueValidator(0)])

    # Matrícula pelo site
    matricula_online_aberta = models.BooleanField(
        "Matrícula online aberta", default=True,
        help_text="Desmarque para fechar a matrícula pelo site (quem entrar verá a mensagem abaixo).")
    ano_matriculas = models.ForeignKey(
        "matriculas.AnoLetivo", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
        verbose_name="Ano letivo das matrículas online",
        help_text="Em branco = o ano letivo marcado como atual.")
    taxa_matricula_online = models.DecimalField(
        "Taxa de matrícula online (R$)", max_digits=8, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(0)],
        help_text="Cobrada de quem faz a matrícula nova pelo site. Em branco ou 0 = sem cobrança.")
    reserva_horas = models.PositiveSmallIntegerField(
        "Horas para pagar e manter a vaga reservada", default=48,
        validators=[MinValueValidator(1), MaxValueValidator(720)],
        help_text="Passado esse prazo sem pagamento, a vaga volta a ficar disponível para outras famílias.")
    mensagem_sem_vagas = models.CharField(
        "Aviso quando não há vagas", max_length=200, blank=True,
        help_text="Em branco = \"Vagas esgotadas no momento. Consulte diretamente a escola.\"")
    pix_chave = models.CharField(
        "Chave PIX da escola", max_length=100, blank=True,
        help_text="CPF/CNPJ (só números), e-mail, telefone (+55…) ou chave aleatória. Gera o QR Code e o PIX copia e cola.")
    pix_beneficiario = models.CharField("Nome do recebedor no PIX", max_length=25, blank=True,
                                        help_text="Até 25 letras, como no banco. Em branco = nome da escola.")
    pix_cidade = models.CharField("Cidade do recebedor no PIX", max_length=15, blank=True,
                                  help_text="Até 15 letras, sem acento. Em branco = Pipa.")

    cartao_taxa_percentual = models.DecimalField(
        "Taxa do cartão de crédito (%)", max_digits=5, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(0), MaxValueValidator(30)],
        help_text="Percentual que o Mercado Pago desconta de cada venda no cartão (veja no seu painel do Mercado Pago, em Custos). "
                  "Usado nos links de pagamento quando a taxa é repassada à família.")

    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "configuração da escola"
        verbose_name_plural = "configuração da escola"

    def __str__(self):
        return "Configuração da escola"
