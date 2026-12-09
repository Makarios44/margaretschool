from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from alunos.models import Aluno, Responsavel
from matriculas.models import AnoLetivo, Matricula, Turma

LOCMEM = {"EMAIL_BACKEND": "django.core.mail.backends.locmem.EmailBackend"}


@override_settings(**LOCMEM)
class EmailMatriculaConfirmadaTests(TestCase):
    def setUp(self):
        ano = AnoLetivo.objects.create(ano=2027, atual=True)
        turma = Turma.objects.create(nome="Jardim I", ano_letivo=ano, turno="manha")
        self.aluno = Aluno.objects.create(nome="Helena Costa", data_nascimento=date(2022, 3, 1))
        Responsavel.objects.create(aluno=self.aluno, nome="Paula Costa", parentesco="mae", telefone="84999990000",
                                   email="paula@example.com", responsavel_financeiro=True)
        Responsavel.objects.create(aluno=self.aluno, nome="Sem Email", parentesco="pai", telefone="84999990001")
        self.m = Matricula.objects.create(aluno=self.aluno, ano_letivo=ano, turma=turma, mensalidade=Decimal("500"))
        self.sec = get_user_model().objects.create_user("sec", password="x", is_staff=True)
        self.url = reverse("matricula_enviar_email", args=[self.m.pk])

    def test_detalhe_lista_so_responsaveis_com_email(self):
        self.client.force_login(self.sec)
        r = self.client.get(reverse("matricula_detail", args=[self.m.pk]))
        self.assertContains(r, "paula@example.com")
        self.assertNotContains(r, "Sem Email (")
        self.assertContains(r, "Ainda não enviado")

    def test_envia_para_o_responsavel_e_registra(self):
        self.client.force_login(self.sec)
        r = self.client.post(self.url, {"destinatario": "paula@example.com", "mensagem": "Aulas começam dia 5."})
        self.assertRedirects(r, reverse("matricula_detail", args=[self.m.pk]))
        self.assertEqual(len(mail.outbox), 1)
        e = mail.outbox[0]
        self.assertEqual(e.to, ["paula@example.com"])
        self.assertEqual(e.reply_to, ["direcao@margaretschool.com.br"])
        self.assertIn("Helena Costa", e.subject)
        self.assertIn("Olá, Paula!", e.body)
        self.assertIn("Jardim I", e.body)
        self.assertIn("Aulas começam dia 5.", e.body)
        self.m.refresh_from_db()
        self.assertEqual(self.m.email_confirmacao_para, "paula@example.com")
        self.assertIsNotNone(self.m.email_confirmacao_em)

    def test_outro_email_tem_prioridade(self):
        self.client.force_login(self.sec)
        self.client.post(self.url, {"destinatario": "paula@example.com", "outro_email": "avo@example.com"})
        self.assertEqual(mail.outbox[0].to, ["avo@example.com"])

    def test_email_invalido_nao_envia(self):
        self.client.force_login(self.sec)
        self.client.post(self.url, {"destinatario": "", "outro_email": "isso-nao-e-email"})
        self.assertEqual(len(mail.outbox), 0)
        self.m.refresh_from_db()
        self.assertIsNone(self.m.email_confirmacao_em)

    def test_falha_de_envio_avisa_sem_registrar(self):
        self.client.force_login(self.sec)
        with override_settings(EMAIL_BACKEND="nao.existe.Backend"):
            r = self.client.post(self.url, {"destinatario": "paula@example.com"}, follow=True)
        self.assertContains(r, "Não foi possível enviar")
        self.m.refresh_from_db()
        self.assertIsNone(self.m.email_confirmacao_em)

    def test_exige_login_de_equipe_e_post(self):
        self.assertEqual(self.client.post(self.url, {"destinatario": "paula@example.com"}).status_code, 302)
        self.assertEqual(len(mail.outbox), 0)
        self.client.force_login(self.sec)
        self.assertEqual(self.client.get(self.url).status_code, 405)

    def test_html_escapa_recado(self):
        self.client.force_login(self.sec)
        self.client.post(self.url, {"destinatario": "paula@example.com", "mensagem": "<script>x</script>"})
        html = mail.outbox[0].alternatives[0][0]
        self.assertNotIn("<script>", html)
