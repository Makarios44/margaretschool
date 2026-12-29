import shutil
import tempfile
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from matriculas.models import AnoLetivo, Turma

from . import arquivos
from .models import DocumentoPreMatricula, LinkPreMatricula, SolicitacaoPreMatricula
from .tests_vagas_taxa import LOCMEM, dados

PDF = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n"
JPG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01"


def pdf(nome="a.pdf"):
    return SimpleUploadedFile(nome, PDF, content_type="application/pdf")


@override_settings(**LOCMEM)
class DocumentosTests(TestCase):
    def setUp(self):
        self.pasta = tempfile.mkdtemp()
        campo = DocumentoPreMatricula._meta.get_field("arquivo")
        self._storage = campo.storage
        campo.storage = FileSystemStorage(location=self.pasta)
        self.addCleanup(lambda: (setattr(campo, "storage", self._storage), shutil.rmtree(self.pasta, ignore_errors=True)))
        self.ano = AnoLetivo.objects.create(ano=2027, atual=True)
        self.turma = Turma.objects.create(nome="Jardim I", ano_letivo=self.ano, turno="manha")
        self.staff = get_user_model().objects.create_user("sec", password="x", is_staff=True)

    def enviar(self, link=None, **arquivos_):
        link = link or LinkPreMatricula.objects.create(ano_letivo=self.ano)
        corpo = dados(self.turma)
        corpo.update(arquivos_)
        return link, self.client.post(reverse("pre_matricula_publica", args=[link.token]), corpo)

    # ---- envio junto com o pedido
    def test_formulario_tem_etapa_de_documentos_e_multipart(self):
        link = LinkPreMatricula.objects.create(ano_letivo=self.ano)
        r = self.client.get(reverse("pre_matricula_publica", args=[link.token]))
        self.assertContains(r, 'enctype="multipart/form-data"')
        self.assertContains(r, "Certidão de nascimento da criança")
        self.assertContains(r, "Comprovante de residência")
        self.assertContains(r, "6. Revise e envie")

    def test_pedido_com_todos_os_documentos(self):
        link, r = self.enviar(doc_certidao=pdf("certidão.pdf"), doc_vacina=SimpleUploadedFile("v.jpg", JPG),
                              doc_responsavel=[pdf("rg1.pdf"), pdf("rg2.pdf")], doc_residencia=pdf("conta.pdf"))
        self.assertEqual(r.status_code, 200)
        s = link.solicitacao
        self.assertEqual(s.documentos.count(), 5)
        self.assertTrue(s.documentos_completos)
        d = s.documentos.get(tipo="vacina")
        self.assertEqual(d.content_type, "image/jpeg")
        self.assertEqual(d.nome_original, "v.jpg")
        self.assertNotIn("v.jpg", d.arquivo.name)  # nome aleatório no disco
        self.assertNotIn("Faltam", r.content.decode())

    def test_sem_documentos_o_pedido_entra_como_pendente(self):
        link, r = self.enviar()
        s = link.solicitacao
        self.assertEqual(len(s.documentos_faltando), 4)
        self.assertContains(r, "Faltam 4 documentos")
        self.assertContains(r, "Enviar documentos")
        familia = [m for m in mail.outbox if "paula@example.com" in m.to][0]
        self.assertIn("Documentos que ainda faltam", familia.body)
        self.assertIn("#documentos", familia.body)
        direcao = [m for m in mail.outbox if "direcao@margaretschool.com.br" in m.to][0]
        self.assertIn("0 de 4 enviados", direcao.body)

    # ---- validação do arquivo
    def test_arquivo_falso_e_recusado_e_nada_e_criado(self):
        falso = SimpleUploadedFile("certidao.pdf", b"<html><script>alert(1)</script></html>", content_type="application/pdf")
        link, r = self.enviar(doc_certidao=falso)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "envie uma foto")
        self.assertFalse(SolicitacaoPreMatricula.objects.exists())
        self.assertFalse(DocumentoPreMatricula.objects.exists())

    def test_arquivo_grande_demais(self):
        with mock.patch.object(arquivos, "TAMANHO_MAXIMO", 10):
            link, r = self.enviar(doc_certidao=pdf())
        self.assertContains(r, "maior que 8 MB")
        self.assertFalse(SolicitacaoPreMatricula.objects.exists())

    def test_maximo_de_tres_arquivos_por_documento(self):
        link, r = self.enviar(doc_vacina=[pdf(f"{i}.pdf") for i in range(4)])
        self.assertContains(r, "no máximo 3")
        self.assertFalse(SolicitacaoPreMatricula.objects.exists())

    def test_tipos_reconhecidos_pelo_conteudo(self):
        self.assertEqual(arquivos._tipo_real(PDF)[0], ".pdf")
        self.assertEqual(arquivos._tipo_real(JPG)[0], ".jpg")
        self.assertEqual(arquivos._tipo_real(b"\x89PNG\r\n\x1a\n....")[0], ".png")
        self.assertEqual(arquivos._tipo_real(b"RIFF\x00\x00\x00\x00WEBPVP8 ")[0], ".webp")
        self.assertEqual(arquivos._tipo_real(b"\x00\x00\x00\x18ftypheic\x00\x00")[0], ".heic")
        self.assertIsNone(arquivos._tipo_real(b"MZ\x90\x00 executavel"))
        self.assertIsNone(arquivos._tipo_real(b"GIF89a"))

    # ---- enviar depois, pelo mesmo link
    def test_link_ja_usado_leva_ao_pedido(self):
        link, _ = self.enviar()
        r = self.client.get(reverse("pre_matricula_publica", args=[link.token]))
        self.assertRedirects(r, reverse("pre_matricula_pedido", args=[link.token]))

    def test_familia_completa_os_documentos_depois(self):
        link, _ = self.enviar(doc_certidao=pdf())
        s = link.solicitacao
        mail.outbox.clear()
        url = reverse("pre_matricula_documentos", args=[link.token])
        r = self.client.post(url, {"doc_vacina": pdf(), "doc_responsavel": pdf(), "doc_residencia": pdf()}, follow=True)
        self.assertContains(r, "3 arquivos recebidos")
        self.assertContains(r, "Todos os documentos foram recebidos")
        self.assertTrue(s.documentos_completos)
        self.assertIn("completos", mail.outbox[0].body)

    def test_envio_vazio_pede_arquivo(self):
        link, _ = self.enviar()
        r = self.client.post(reverse("pre_matricula_documentos", args=[link.token]), {})
        self.assertContains(r, "pelo menos um arquivo", status_code=400)

    def test_token_errado_nao_aceita_arquivo(self):
        r = self.client.post(reverse("pre_matricula_documentos", args=["inexistente"]), {"doc_vacina": pdf()})
        self.assertEqual(r.status_code, 404)

    def test_limite_por_documento_vale_tambem_no_envio_posterior(self):
        link, _ = self.enviar(doc_vacina=[pdf(f"{i}.pdf") for i in range(3)])
        self.client.post(reverse("pre_matricula_documentos", args=[link.token]), {"doc_vacina": pdf("extra.pdf")})
        self.assertEqual(link.solicitacao.documentos.filter(tipo="vacina").count(), 3)

    def test_pedido_rejeitado_nao_aceita_mais_documentos(self):
        link, _ = self.enviar()
        SolicitacaoPreMatricula.objects.update(status="rejeitada")
        self.client.post(reverse("pre_matricula_documentos", args=[link.token]), {"doc_vacina": pdf()})
        self.assertFalse(DocumentoPreMatricula.objects.exists())

    # ---- equipe
    def test_equipe_ve_e_abre_documentos(self):
        link, _ = self.enviar(doc_certidao=pdf())
        s = link.solicitacao
        d = s.documentos.get()
        self.client.force_login(self.staff)
        r = self.client.get(reverse("pre_matricula_analisar", args=[s.pk]))
        self.assertContains(r, "3 pendentes")
        self.assertContains(r, "Link para a família enviar os documentos")
        arq = self.client.get(reverse("pre_matricula_documento", args=[d.pk]))
        self.assertEqual(arq.status_code, 200)
        self.assertEqual(arq["Content-Type"], "application/pdf")
        self.assertEqual(arq["X-Content-Type-Options"], "nosniff")
        self.assertIn("no-store", arq["Cache-Control"])
        self.assertEqual(b"".join(arq.streaming_content), PDF)

    def test_documento_so_para_equipe_logada(self):
        link, _ = self.enviar(doc_certidao=pdf())
        d = link.solicitacao.documentos.get()
        r = self.client.get(reverse("pre_matricula_documento", args=[d.pk]))
        self.assertEqual(r.status_code, 302)  # vai para o login
        self.assertIn("/entrar/", r["Location"])

    def test_lista_mostra_pendencia(self):
        self.enviar()
        self.client.force_login(self.staff)
        self.assertContains(self.client.get(reverse("pre_matricula_lista")), "Docs pendentes (4)")

    # ---- rematrícula não pede documentos
    def test_rematricula_nao_tem_etapa_de_documentos(self):
        from alunos.models import Aluno
        from datetime import date
        aluno = Aluno.objects.create(nome="Helena Costa", data_nascimento=date(2022, 3, 1))
        link = LinkPreMatricula.objects.create(ano_letivo=self.ano, criado_por=self.staff, tipo="rematricula", aluno=aluno)
        r = self.client.get(reverse("pre_matricula_publica", args=[link.token]))
        self.assertNotContains(r, "4 documentos")
        self.assertContains(r, "5. Revise e envie")
