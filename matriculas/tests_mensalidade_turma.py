import importlib
from decimal import Decimal

from django.test import TestCase

from administracao import configuracao
from matriculas.models import AnoLetivo, Turma

migracao = importlib.import_module("matriculas.migrations.0006_turma_mensalidade")


class ValorNoNomeTests(TestCase):
    def test_nomes_reais_da_escola(self):
        casos = {
            "Educação Infantil meio periodo (sem refeições)459": "459.00",
            "Educação Fundamental469 meio periodo(sem refeições)": "469.00",
            "Educação Infantil integral(sem refeições) 895": "895.00",
            "Educação fundamental (sem refeições) 995": "995.00",
            "Baby Class": None, "Turma 2027": None, "1º ano": None, "Sala 12": None,
            "Fundamental 1.050,00": None,  # formato não previsto: melhor deixar em branco do que errar
        }
        for nome, esperado in casos.items():
            v = migracao.valor_do_nome(nome)
            self.assertEqual(v, Decimal(esperado) if esperado else None, nome)


class MensalidadeDaTurmaTests(TestCase):
    def setUp(self):
        self.ano = AnoLetivo.objects.create(ano=2027, atual=True)

    def test_valor_da_turma_vence_a_tabela(self):
        t = Turma.objects.create(nome="X", ano_letivo=self.ano, turno="tarde", etapa="infantil_creche",
                                 mensalidade=Decimal("995.00"))
        self.assertEqual(configuracao.mensalidade_sugerida(t), Decimal("995.00"))

    def test_sem_valor_na_turma_usa_a_tabela(self):
        t = Turma.objects.create(nome="Baby Class", ano_letivo=self.ano, turno="tarde", etapa="infantil_creche")
        self.assertEqual(configuracao.mensalidade_sugerida(t), Decimal("459.00"))


class BabyClassTests(TestCase):
    def test_migracao_define_459_so_quando_vazio(self):
        from django.apps import apps
        m7 = importlib.import_module("matriculas.migrations.0007_baby_class_mensalidade")
        ano = AnoLetivo.objects.create(ano=2027, atual=True)
        vazia = Turma.objects.create(nome="Baby Class", ano_letivo=ano, turno="tarde")
        ja_tem = Turma.objects.create(nome="baby class", ano_letivo=ano, turno="manha", mensalidade=Decimal("500"))
        outra = Turma.objects.create(nome="Maternal", ano_letivo=ano, turno="manha")
        m7.definir_valor(apps, None)
        for t in (vazia, ja_tem, outra):
            t.refresh_from_db()
        self.assertEqual((vazia.mensalidade, ja_tem.mensalidade, outra.mensalidade),
                         (Decimal("459.00"), Decimal("500.00"), None))
