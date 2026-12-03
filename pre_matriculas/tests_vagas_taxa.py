from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from administracao.models import ConfiguracaoEscola
from alunos.models import Aluno
from matriculas.models import AnoLetivo, Matricula, Turma

from . import pix, vagas
from .models import LinkPreMatricula, SolicitacaoPreMatricula

LOCMEM = {"EMAIL_BACKEND": "django.core.mail.backends.locmem.EmailBackend"}
Pag = SolicitacaoPreMatricula.Pagamento


def dados(turma, **kw):
    d = {
        "nome_crianca": "Helena Costa", "data_nascimento": "2023-04-10", "sexo": "F",
        "naturalidade": "Natal/RN", "certidao_nascimento": "123", "endereco": "Rua A, 1",
        "bairro": "Centro", "cidade": "Natal", "tem_cuidados": "nao",
        "nome_responsavel": "Paula Costa", "parentesco": "mae", "cpf_responsavel": "529.982.247-25",
        "telefone": "84 99999-0000", "email": "paula@example.com",
        "responsavel_legal": "on", "responsavel_financeiro": "on",
        "contato_emergencia_nome": "Rita Souza", "contato_emergencia_parentesco": "tia",
        "contato_emergencia_telefone": "84 98888-0000", "contato_pode_buscar": "on",
        "turma_desejada": turma.pk if turma else "", "confirmar_dados": "on",
    }
    d.update(kw)
    return d


@override_settings(**LOCMEM)
class VagasETaxaTests(TestCase):
    def setUp(self):
        self.ano = AnoLetivo.objects.create(ano=2027, atual=True)
        self.turma = Turma.objects.create(nome="Jardim I", ano_letivo=self.ano, turno="manha", vagas=1)
        self.livre = Turma.objects.create(nome="Maternal", ano_letivo=self.ano, turno="tarde")  # sem limite
        self.staff = get_user_model().objects.create_user("sec", password="x", is_staff=True, email="sec@example.com")
        self.cfg = ConfiguracaoEscola.objects.create(
            taxa_matricula_online=Decimal("150.00"), pix_chave="12345678000190",
            pix_beneficiario="Margaret School", pix_cidade="Pipa")

    def link_site(self):
        return LinkPreMatricula.objects.create(ano_letivo=self.ano, origem="site")

    def enviar(self, link, turma, **kw):
        return self.client.post(reverse("pre_matricula_publica", args=[link.token]), dados(turma, **kw))

    # ---- página pública
    def test_pagina_mostra_vagas_e_taxa(self):
        r = self.client.get(reverse("matricula_online"))
        self.assertContains(r, "1 vaga")
        self.assertContains(r, "Vagas disponíveis")  # turma sem limite
        self.assertContains(r, "150,00")

    def test_escolher_turma_cria_link_do_site_e_abre_formulario(self):
        r = self.client.post(reverse("matricula_online"), {"turma": self.turma.pk})
        link = LinkPreMatricula.objects.get(origem="site")
        self.assertRedirects(r, f"{reverse('pre_matricula_publica', args=[link.token])}?turma={self.turma.pk}",
                             fetch_redirect_response=False)
        self.assertIsNone(link.criado_por)
        r = self.client.get(f"{reverse('pre_matricula_publica', args=[link.token])}?turma={self.turma.pk}")
        self.assertContains(r, "150,00")
        self.assertEqual(r.context["form"]["turma_desejada"].value(), self.turma.pk)

    def test_matricula_fechada(self):
        self.cfg.matricula_online_aberta = False
        self.cfg.save()
        r = self.client.get(reverse("matricula_online"))
        self.assertContains(r, "encerradas")
        self.assertNotContains(r, "Fazer matrícula")
        self.client.post(reverse("matricula_online"), {"turma": self.turma.pk})
        self.assertFalse(LinkPreMatricula.objects.exists())

    # ---- vagas
    def test_envio_reserva_a_vaga_e_cobra(self):
        r = self.enviar(self.link_site(), self.turma)
        self.assertEqual(r.status_code, 200)
        s = SolicitacaoPreMatricula.objects.get()
        self.assertEqual((s.taxa_valor, s.pagamento_status), (Decimal("150.00"), Pag.PENDENTE))
        self.assertTrue(s.reserva_ativa)
        self.assertEqual(vagas.disponiveis(self.turma), 0)
        self.assertContains(r, "150,00")
        self.assertContains(r, "pix-codigo")  # copia e cola
        self.assertContains(r, "<svg")  # QR Code

    def test_turma_lotada_aparece_indisponivel_e_bloqueia(self):
        self.enviar(self.link_site(), self.turma)
        r = self.client.get(reverse("matricula_online"))
        self.assertContains(r, "Indisponível")
        self.assertContains(r, "Consulte diretamente a escola")
        outro = self.link_site()
        r = self.client.post(reverse("matricula_online"), {"turma": self.turma.pk})
        self.assertRedirects(r, reverse("matricula_online"))
        # mesmo com um link já aberto, o envio é recusado e nada é criado
        r = self.enviar(outro, self.turma, nome_crianca="Outra Criança")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(SolicitacaoPreMatricula.objects.count(), 1)

    def test_reserva_vencida_libera_a_vaga(self):
        self.enviar(self.link_site(), self.turma)
        SolicitacaoPreMatricula.objects.update(reserva_expira_em=timezone.now() - timedelta(minutes=1))
        self.assertEqual(vagas.disponiveis(self.turma), 1)

    def test_pago_continua_segurando_a_vaga_mesmo_vencido(self):
        self.enviar(self.link_site(), self.turma)
        SolicitacaoPreMatricula.objects.update(
            pagamento_status=Pag.PAGO, reserva_expira_em=timezone.now() - timedelta(days=3))
        self.assertEqual(vagas.disponiveis(self.turma), 0)

    def test_matricula_ativa_e_rejeitada(self):
        a = Aluno.objects.create(nome="X", data_nascimento=date(2022, 1, 1))
        Matricula.objects.create(aluno=a, ano_letivo=self.ano, turma=self.turma, mensalidade=Decimal("1"))
        self.assertEqual(vagas.disponiveis(self.turma), 0)
        self.assertIsNone(vagas.disponiveis(self.livre))

    def test_pedido_rejeitado_libera_a_vaga(self):
        self.enviar(self.link_site(), self.turma)
        SolicitacaoPreMatricula.objects.update(status="rejeitada")
        self.assertEqual(vagas.disponiveis(self.turma), 1)

    def test_turma_lotada_nao_aparece_na_lista_do_formulario(self):
        self.enviar(self.link_site(), self.turma)
        r = self.client.get(reverse("pre_matricula_publica", args=[self.link_site().token]))
        self.assertNotIn(self.turma, list(r.context["form"].fields["turma_desejada"].queryset))

    # ---- vaga extra
    def test_link_de_vaga_extra_ignora_o_limite(self):
        self.enviar(self.link_site(), self.turma)
        extra = LinkPreMatricula.objects.create(ano_letivo=self.ano, criado_por=self.staff, ignora_vagas=True)
        r = self.enviar(extra, self.turma, nome_crianca="Beatriz Lima")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(SolicitacaoPreMatricula.objects.count(), 2)
        s = extra.solicitacao
        self.assertEqual((s.taxa_valor, s.pagamento_status), (Decimal("150.00"), Pag.PENDENTE))

    def test_equipe_gera_link_com_vaga_extra_e_taxa_propria(self):
        self.client.force_login(self.staff)
        self.client.post(reverse("pre_matricula_criar_link"),
                         {"ano_letivo": self.ano.pk, "vaga_extra": "on", "valor_taxa": "80,50"})
        link = LinkPreMatricula.objects.get()
        self.assertTrue(link.ignora_vagas)
        self.assertEqual(link.taxa_efetiva, Decimal("80.50"))
        r = self.client.post(reverse("pre_matricula_criar_link"), {"ano_letivo": self.ano.pk, "valor_taxa": "abc"})
        self.assertEqual(LinkPreMatricula.objects.count(), 1)
        self.assertEqual(r.status_code, 302)

    def test_taxa_zero_no_link_isenta(self):
        link = LinkPreMatricula.objects.create(ano_letivo=self.ano, criado_por=self.staff, valor_taxa=Decimal("0"))
        self.enviar(link, self.livre)
        self.assertEqual(link.solicitacao.pagamento_status, Pag.NAO_EXIGIDO)

    def test_sem_taxa_configurada_nao_cobra(self):
        self.cfg.taxa_matricula_online = None
        self.cfg.save()
        self.enviar(self.link_site(), self.livre)
        self.assertEqual(SolicitacaoPreMatricula.objects.get().pagamento_status, Pag.NAO_EXIGIDO)

    # ---- pagamento (família e equipe)
    def test_pagina_do_pedido_e_renovacao_da_reserva(self):
        link = self.link_site()
        self.enviar(link, self.turma)
        SolicitacaoPreMatricula.objects.update(reserva_expira_em=timezone.now() - timedelta(hours=1))
        r = self.client.get(reverse("pre_matricula_pedido", args=[link.token]))
        self.assertContains(r, "Pague a taxa")
        self.assertTrue(link.solicitacao.reserva_ativa)

    def test_reserva_vencida_e_turma_tomada_por_outro(self):
        link = self.link_site()
        self.enviar(link, self.turma)
        SolicitacaoPreMatricula.objects.update(reserva_expira_em=timezone.now() - timedelta(hours=1))
        self.enviar(self.link_site(), self.turma, nome_crianca="Outra Criança")  # pega a vaga liberada
        r = self.client.get(reverse("pre_matricula_pedido", args=[link.token]))
        self.assertContains(r, "sem vagas")
        self.assertNotContains(r, "Pague a taxa")

    def test_equipe_confirma_pagamento(self):
        link = self.link_site()
        self.enviar(link, self.turma)
        s = link.solicitacao
        url = reverse("pre_matricula_analisar", args=[s.pk])
        self.client.force_login(self.staff)
        self.assertContains(self.client.get(url), "Confirmar pagamento recebido")
        self.client.post(url, {"acao": "confirmar_pagamento"})
        s.refresh_from_db()
        self.assertEqual(s.pagamento_status, Pag.PAGO)
        self.assertIsNotNone(s.pago_em)

    def test_aprovar_sem_pagar_exige_confirmacao(self):
        link = self.link_site()
        self.enviar(link, self.livre)
        s = link.solicitacao
        url = reverse("pre_matricula_analisar", args=[s.pk])
        self.client.force_login(self.staff)
        corpo = {"turma": self.livre.pk, "mensalidade": "600", "taxa_matricula": "0", "dia_vencimento": "10", "tipo": "nova"}
        r = self.client.post(url, corpo)
        self.assertContains(r, "ainda não foi paga")
        self.assertFalse(Aluno.objects.exists())
        self.client.post(url, {**corpo, "aprovar_sem_pagamento": "on"})
        self.assertTrue(Aluno.objects.exists())

    def test_dispensar_taxa(self):
        link = self.link_site()
        self.enviar(link, self.livre)
        s = link.solicitacao
        self.client.force_login(self.staff)
        self.client.post(reverse("pre_matricula_analisar", args=[s.pk]), {"acao": "dispensar_taxa"})
        s.refresh_from_db()
        self.assertEqual((s.pagamento_status, s.taxa_valor), (Pag.NAO_EXIGIDO, 0))

    def test_emails_citam_a_taxa(self):
        get_user_model().objects.create_superuser("adm", "sec@example.com", "x")
        self.enviar(self.link_site(), self.turma)
        familia = [m for m in mail.outbox if "paula@example.com" in m.to][0]
        self.assertIn("150,00", familia.body)
        self.assertIn("/pedido/", familia.body)
        equipe = [m for m in mail.outbox if "sec@example.com" in m.to][0]
        self.assertIn("aguardando pagamento", equipe.body)

    def test_links_do_site_nao_usados_ficam_fora_da_lista_da_equipe(self):
        self.link_site()
        self.client.force_login(self.staff)
        r = self.client.get(reverse("pre_matricula_links"))
        self.assertEqual(len(r.context["page_obj"]), 0)


class PixTests(TestCase):
    def test_crc_conhecido(self):
        # Exemplo do manual do BR Code: o CRC16/CCITT-FALSE de "123456789" é 29B1.
        self.assertEqual(pix._crc16("123456789"), "29B1")

    def test_payload(self):
        codigo = pix.codigo_pix("12345678000190", Decimal("150"), "Margaret School", "Praia da Pipa", "MS2027-00012")
        self.assertTrue(codigo.startswith("000201"))
        self.assertIn("br.gov.bcb.pix0114" + "12345678000190", codigo)
        self.assertIn("5406150.00", codigo)
        self.assertIn("5915MARGARET SCHOOL", codigo)
        self.assertIn("6013PRAIA DA PIPA", codigo)
        self.assertIn("0511MS202700012", codigo)
        self.assertEqual(codigo[-4:], pix._crc16(codigo[:-4]))

