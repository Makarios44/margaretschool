from django.contrib.auth import get_user_model
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from matriculas.models import AnoLetivo, Turma

from .models import DocumentoPreMatricula, LinkPreMatricula, SolicitacaoPreMatricula
from .tests_vagas_taxa import LOCMEM, dados

PDF = b"%PDF-1.4 teste"


@override_settings(**LOCMEM)
class PedirDocumentosTests(TestCase):
    def setUp(self):
        self.ano = AnoLetivo.objects.create(ano=2027, atual=True)
        self.turma = Turma.objects.create(nome="Jardim I", ano_letivo=self.ano, turno="manha", vagas=3)
        self.link = LinkPreMatricula.objects.create(ano_letivo=self.ano, origem="site")
        self.client.post(reverse("pre_matricula_publica", args=[self.link.token]), dados(self.turma))
        self.s = SolicitacaoPreMatricula.objects.get()
        self.url = reverse("pre_matricula_analisar", args=[self.s.pk])
        self.client.force_login(get_user_model().objects.create_user("sec", password="x", is_staff=True))
        mail.outbox.clear()

    def pedir(self, **corpo):
        return self.client.post(self.url, {"acao": "pedir_documentos", **corpo}, follow=True)

    def test_painel_mostra_o_que_foi_e_o_que_nao_foi_enviado(self):
        DocumentoPreMatricula.objects.create(solicitacao=self.s, tipo="certidao", arquivo="x.pdf", nome_original="cert.pdf")
        r = self.client.get(self.url)
        self.assertContains(r, "Certidão de nascimento da criança")
        faltando = {c for c, _ in self.s.documentos_faltando}
        self.assertEqual(faltando, {"vacina", "responsavel", "residencia"})
        self.assertContains(r, "3 pendentes")

    def test_pede_so_os_documentos_marcados_e_extras_por_email(self):
        r = self.pedir(docs=["vacina"], outros="Laudo médico\n  Declaração   da escola anterior \nLaudo médico")
        self.s.refresh_from_db()
        self.assertEqual(self.s.documentos_pedidos, ["vacina", "outro:Laudo médico", "outro:Declaração da escola anterior"])
        self.assertEqual([r_ for _, r_ in self.s.documentos_faltando],
                         ["Cartão de vacina", "Laudo médico", "Declaração da escola anterior"])
        self.assertEqual(len(mail.outbox), 1)
        corpo = mail.outbox[0].body
        self.assertIn("Laudo médico", corpo)
        self.assertIn("Cartão de vacina", corpo)
        self.assertNotIn("Certidão de nascimento", corpo)

    def test_nada_marcado_nao_envia(self):
        r = self.pedir()
        self.assertContains(r, "Marque pelo menos um documento")
        self.assertEqual(len(mail.outbox), 0)

    def test_so_registrar_nao_envia_email(self):
        self.pedir(docs=["certidao"], enviar="link")
        self.assertEqual(len(mail.outbox), 0)
        self.s.refresh_from_db()
        self.assertEqual(self.s.documentos_pedidos, ["certidao"])

    def test_familia_envia_documento_extra_pelo_link(self):
        self.pedir(outros="Laudo médico")
        pagina = self.client.logout() or self.client.get(reverse("pre_matricula_pedido", args=[self.link.token]))
        self.assertContains(pagina, "Laudo médico")
        r = self.client.post(reverse("pre_matricula_documentos", args=[self.link.token]),
                             {"doc_outro_0": SimpleUploadedFile("laudo.pdf", PDF, content_type="application/pdf")}, follow=True)
        self.assertEqual(r.status_code, 200)
        doc = self.s.documentos.get()
        self.assertEqual((doc.tipo, doc.rotulo, doc.titulo), ("outro", "Laudo médico", "Laudo médico"))
        self.s.refresh_from_db()
        self.assertEqual(self.s.documentos_faltando, [])

    def test_pedido_aprovado_tambem_pode_cobrar_documentos(self):
        self.s.status = SolicitacaoPreMatricula.Status.APROVADA
        self.s.save(update_fields=["status"])
        self.assertContains(self.client.get(self.url), "Pedir documentos à família")
        self.pedir(docs=["certidao", "vacina"])
        self.assertEqual(len(mail.outbox), 1)
        self.client.logout()
        pagina = self.client.get(reverse("pre_matricula_pedido", args=[self.link.token]))
        self.assertContains(pagina, "Faltam 2 documentos")

    def test_rematricula_pode_pedir_documentos(self):
        self.link.tipo = LinkPreMatricula.Tipo.REMATRICULA
        self.link.save(update_fields=["tipo"])
        self.assertEqual(self.s.documentos_faltando, [])
        # (sem seguir o redirecionamento: esta tela de rematrícula exige um aluno já cadastrado, que o teste não cria)
        self.client.post(self.url, {"acao": "pedir_documentos", "outros": "Declaração de vínculo"})
        self.assertEqual(len(mail.outbox), 1)
        self.s.refresh_from_db()
        self.assertEqual([r for _, r in self.s.documentos_faltando], ["Declaração de vínculo"])

    def test_pedido_rejeitado_nao_aceita_pedido_de_documentos(self):
        self.s.status = SolicitacaoPreMatricula.Status.REJEITADA
        self.s.save(update_fields=["status"])
        self.pedir(docs=["vacina"])
        self.s.refresh_from_db()
        self.assertEqual(self.s.documentos_pedidos, [])
