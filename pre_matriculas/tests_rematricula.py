from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from alunos.models import Aluno, ContatoEmergencia, Responsavel
from matriculas.models import AnoLetivo, Matricula, Turma

from .models import LinkPreMatricula, SolicitacaoPreMatricula

LOCMEM = {"EMAIL_BACKEND": "django.core.mail.backends.locmem.EmailBackend"}
U = get_user_model()


class Base(TestCase):
    def setUp(self):
        self.adm = U.objects.create_superuser("adm", "adm@escola.com", "Admin#12345x")
        self.sec = U.objects.create_user("sec", "sec@escola.com", "x", is_staff=True)
        self.ano_ant = AnoLetivo.objects.create(ano=2026)
        self.ano = AnoLetivo.objects.create(ano=2027, atual=True)
        self.turma_ant = Turma.objects.create(nome="Jardim I", ano_letivo=self.ano_ant, turno="manha")
        self.turma = Turma.objects.create(nome="Jardim II", ano_letivo=self.ano, turno="manha", vagas=5)
        self.aluno = Aluno.objects.create(nome="Helena Costa", data_nascimento="2022-04-10", sexo="F",
                                          endereco="Rua Velha, 1", alergias="Lactose")
        self.resp = Responsavel.objects.create(aluno=self.aluno, nome="Paula Costa", parentesco="mae",
                                               telefone="84 90000-0000", responsavel_financeiro=True)
        Matricula.objects.create(aluno=self.aluno, ano_letivo=self.ano_ant, turma=self.turma_ant, mensalidade=500,
                                 dia_vencimento=10, situacao=Matricula.Situacao.ATIVO)
        self.client.force_login(self.sec)

    def gerar(self, *alunos):
        r = self.client.post(reverse("pre_matricula_links_rematricula"),
                             {"ano_letivo": self.ano.pk, "alunos": [a.pk for a in alunos]})
        self.assertEqual(r.status_code, 200)
        return r


@override_settings(**LOCMEM)
class RematriculaPorLinkTests(Base):
    def dados(self, **kw):
        d = {"endereco": "Rua Nova, 99", "bairro": "Centro", "cidade": "Pipa", "alergias": "Lactose e ovo",
             "nome_responsavel": "Paula Costa", "parentesco": "mae", "telefone": "84 98888-1111",
             "email": "paula@x.com", "cpf_responsavel": "529.982.247-25", "tem_cuidados": "sim", "responsavel_legal": "on", "responsavel_financeiro": "on",
             "contato_emergencia_nome": "Rita", "contato_emergencia_parentesco": "tia",
             "contato_emergencia_telefone": "84 97777-2222", "turma_desejada": self.turma.pk, "confirmar_dados": "on"}
        d.update(kw)
        return d

    def test_gera_link_individual_e_reaproveita(self):
        r = self.gerar(self.aluno)
        self.assertContains(r, "Helena Costa")
        link = LinkPreMatricula.objects.get()
        self.assertTrue(link.e_rematricula)
        self.assertEqual(link.aluno, self.aluno)
        self.gerar(self.aluno)
        self.assertEqual(LinkPreMatricula.objects.count(), 1)

    def test_nao_gera_para_quem_ja_tem_matricula_no_ano(self):
        Matricula.objects.create(aluno=self.aluno, ano_letivo=self.ano, turma=self.turma, mensalidade=1,
                                 dia_vencimento=10, situacao=Matricula.Situacao.ATIVO)
        r = self.client.post(reverse("pre_matricula_links_rematricula"), {"ano_letivo": self.ano.pk, "alunos": [self.aluno.pk]})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(LinkPreMatricula.objects.count(), 0)

    def test_formulario_vem_preenchido_e_nome_nao_muda(self):
        self.gerar(self.aluno)
        link = LinkPreMatricula.objects.get()
        self.client.logout()
        r = self.client.get(reverse("pre_matricula_publica", args=[link.token]))
        self.assertContains(r, "Rematrícula online")
        self.assertContains(r, "Helena Costa")
        self.assertContains(r, "Rua Velha, 1")
        r = self.client.post(reverse("pre_matricula_publica", args=[link.token]),
                             self.dados(nome_crianca="Outro Nome", data_nascimento="2020-01-01"))
        self.assertContains(r, "Rematrícula enviada")
        s = SolicitacaoPreMatricula.objects.get()
        self.assertEqual(s.nome_crianca, "Helena Costa")
        self.assertEqual(str(s.data_nascimento), "2022-04-10")

    def test_aprovar_cria_matricula_de_rematricula_e_atualiza_cadastro(self):
        self.gerar(self.aluno)
        link = LinkPreMatricula.objects.get()
        self.client.logout()
        self.client.post(reverse("pre_matricula_publica", args=[link.token]), self.dados())
        s = SolicitacaoPreMatricula.objects.get()
        self.client.force_login(self.sec)
        r = self.client.get(reverse("pre_matricula_analisar", args=[s.pk]))
        self.assertContains(r, "Rematrícula")
        r = self.client.post(reverse("pre_matricula_analisar", args=[s.pk]), {
            "turma": self.turma.pk, "mensalidade": "600.00", "taxa_matricula": "0", "dia_vencimento": "10"})
        self.assertEqual(r.status_code, 302, getattr(r, "context", None) and r.context["form"].errors)
        self.assertEqual(Aluno.objects.count(), 1)
        m = Matricula.objects.get(ano_letivo=self.ano)
        self.assertEqual((m.aluno, m.tipo), (self.aluno, Matricula.Tipo.REMATRICULA))
        self.aluno.refresh_from_db()
        self.assertEqual((self.aluno.endereco, self.aluno.alergias), ("Rua Nova, 99", "Lactose e ovo"))
        self.resp.refresh_from_db()
        self.assertEqual(self.resp.telefone, "(84) 98888-1111")
        self.assertEqual(self.aluno.responsaveis.count(), 1)
        self.assertTrue(ContatoEmergencia.objects.filter(aluno=self.aluno, nome="Rita").exists())

    def test_link_e_de_uso_unico(self):
        self.gerar(self.aluno)
        link = LinkPreMatricula.objects.get()
        self.client.logout()
        self.client.post(reverse("pre_matricula_publica", args=[link.token]), self.dados())
        r = self.client.get(reverse("pre_matricula_publica", args=[link.token]))
        self.assertRedirects(r, reverse("pre_matricula_pedido", args=[link.token]))  # não abre o formulário de novo


@override_settings(**LOCMEM)
class AvisosDeNovaSolicitacaoTests(Base):
    def enviar(self):
        self.gerar(self.aluno)
        link = LinkPreMatricula.objects.get()
        self.client.logout()
        return self.client.post(reverse("pre_matricula_publica", args=[link.token]), RematriculaPorLinkTests.dados(self))

    def test_email_vai_para_a_caixa_da_direcao(self):
        self.enviar()
        adm = [m for m in mail.outbox if m.to == ["direcao@margaretschool.com.br"]]
        self.assertEqual(len(adm), 1)
        self.assertEqual(len(mail.outbox), 2)  # o outro é a confirmação para a família
        self.assertIn("Helena Costa", adm[0].subject)
        self.assertIn("/pre-matriculas/", adm[0].body)

    def test_falha_de_email_nao_atrapalha_a_familia(self):
        with override_settings(EMAIL_BACKEND="nao.existe.Backend"):
            r = self.enviar()
        self.assertContains(r, "Rematrícula enviada")
        self.assertEqual(SolicitacaoPreMatricula.objects.count(), 1)

    def test_selo_e_json_para_a_equipe(self):
        self.enviar()
        self.client.force_login(self.sec)
        r = self.client.get(reverse("dashboard"))
        self.assertContains(r, 'id="selo-pre-novas"')
        self.assertContains(r, 'id="avisos-equipe"')
        j = self.client.get(reverse("pre_matricula_novas")).json()
        self.assertEqual(j["recebidas"], 1)

    def test_json_so_para_equipe(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse("pre_matricula_novas")).status_code, 302)
        self.client.force_login(U.objects.create_user("pai", password="x"))
        self.assertEqual(self.client.get(reverse("pre_matricula_novas")).status_code, 403)

    def test_sem_solicitacao_nao_ha_selo(self):
        self.assertNotContains(self.client.get(reverse("dashboard")), 'id="selo-pre-novas"')


class PortalDaFamiliaDesligadoTests(TestCase):
    def test_home_e_menu_sem_portal_da_familia(self):
        r = self.client.get(reverse("home"))
        self.assertNotContains(r, "Portal da família")
        self.assertContains(r, reverse("login"))  # a equipe precisa de um botão para entrar
        self.assertContains(r, "Acesso da equipe")

    def test_familia_nao_consegue_entrar_mas_equipe_sim(self):
        U.objects.create_user("pai", password="SenhaPai#123")
        U.objects.create_user("sec", password="SenhaSec#123", is_staff=True)
        r = self.client.post(reverse("login"), {"username": "pai", "password": "SenhaPai#123"})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "desativado por enquanto")
        self.assertNotIn("_auth_user_id", self.client.session)
        r = self.client.post(reverse("login"), {"username": "sec", "password": "SenhaSec#123"})
        self.assertEqual(r.status_code, 302)

    @override_settings(PORTAL_FAMILIA=True)
    def test_religando_a_flag_a_familia_entra(self):
        U.objects.create_user("pai", password="SenhaPai#123")
        r = self.client.post(reverse("login"), {"username": "pai", "password": "SenhaPai#123"})
        self.assertEqual(r.status_code, 302)

    def test_formulario_de_usuario_nao_oferece_perfil_familia(self):
        self.client.force_login(U.objects.create_superuser("adm", password="x"))
        self.assertNotContains(self.client.get(reverse("adm_usuario_novo")), 'value="familia"')
