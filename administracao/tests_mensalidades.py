import json
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from administracao import configuracao
from administracao.models import ConfiguracaoEscola
from matriculas.models import AnoLetivo, Etapa, Turma


class TabelaMensalidadesTests(TestCase):
    def setUp(self):
        self.ano = AnoLetivo.objects.create(ano=2027, atual=True)

    def turma(self, nome, turno, etapa):
        return Turma.objects.create(nome=nome, ano_letivo=self.ano, turno=turno, etapa=etapa)

    def test_valores_padrao_da_escola(self):
        casos = [
            ("A", "integral", Etapa.INFANTIL_CRECHE, "898.00"), ("B", "integral", Etapa.INFANTIL_PRE, "898.00"),
            ("C", "integral", Etapa.FUNDAMENTAL_INICIAIS, "995.00"),
            ("D", "manha", Etapa.INFANTIL_PRE, "459.00"), ("E", "tarde", Etapa.INFANTIL_CRECHE, "459.00"),
            ("F", "manha", Etapa.FUNDAMENTAL_INICIAIS, "469.00"), ("G", "tarde", Etapa.FUNDAMENTAL_INICIAIS, "469.00"),
        ]
        for nome, turno, etapa, esperado in casos:
            self.assertEqual(configuracao.mensalidade_sugerida(self.turma(nome, turno, etapa)), Decimal(esperado), nome)

    def test_valores_editados_valem(self):
        ConfiguracaoEscola.objects.create(mensalidade_infantil_parcial=Decimal("500"))
        self.assertEqual(configuracao.mensalidade_sugerida(self.turma("D", "manha", Etapa.INFANTIL_PRE)), Decimal("500"))

    def test_formulario_de_matricula_leva_os_valores_para_o_js(self):
        t = self.turma("C", "integral", Etapa.FUNDAMENTAL_INICIAIS)
        sec = get_user_model().objects.create_user("sec", password="x", is_staff=True)
        self.client.force_login(sec)
        r = self.client.get(reverse("matricula_create"))
        self.assertEqual(json.loads(r.context["form"].fields["mensalidade"].widget.attrs["data-valores"]), {str(t.pk): "995.00"})

    def test_aprovacao_ja_vem_com_a_mensalidade_da_turma(self):
        from pre_matriculas.tests_vagas_taxa import dados
        from pre_matriculas.models import LinkPreMatricula
        t = self.turma("D", "manha", Etapa.INFANTIL_PRE)
        link = LinkPreMatricula.objects.create(ano_letivo=self.ano)
        self.client.post(reverse("pre_matricula_publica", args=[link.token]), dados(t))
        sec = get_user_model().objects.create_user("sec", password="x", is_staff=True)
        self.client.force_login(sec)
        r = self.client.get(reverse("pre_matricula_analisar", args=[link.solicitacao.pk]))
        self.assertEqual(r.context["form"].initial["mensalidade"], Decimal("459.00"))

    def test_tela_da_escola_edita_a_tabela(self):
        adm = get_user_model().objects.create_superuser("adm", "a@x.com", "x")
        self.client.force_login(adm)
        r = self.client.get(reverse("adm_escola"))
        self.assertContains(r, "Tabela de mensalidades")
        self.assertContains(r, "898.00")
