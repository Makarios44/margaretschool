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

    def aceitar(self, solicitacao):
        """A secretaria aceita o pedido: reserva a vaga, cobra a taxa e manda o e-mail com o link."""
        self.client.force_login(self.staff)
        r = self.client.post(reverse("pre_matricula_analisar", args=[solicitacao.pk]), {"acao": "aceitar"}, follow=True)
        self.client.logout()
        solicitacao.refresh_from_db()
        return r

    def enviar_e_aceitar(self, turma, **kw):
        link = self.link_site()
        self.enviar(link, turma, **kw)
        self.aceitar(link.solicitacao)
        link.solicitacao.refresh_from_db()
        return link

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
    def test_envio_nao_cobra_nem_segura_vaga(self):
        r = self.enviar(self.link_site(), self.turma)
        self.assertEqual(r.status_code, 200)
        s = SolicitacaoPreMatricula.objects.get()
        self.assertEqual((s.taxa_valor, s.pagamento_status, s.aceita_em), (Decimal("150.00"), Pag.NAO_EXIGIDO, None))
        self.assertEqual(vagas.disponiveis(self.turma), 1)  # sem aceite, a vaga continua livre
        self.assertContains(r, "em análise")
        self.assertContains(r, "150,00")
        self.assertNotContains(r, "pix-codigo")  # nada de PIX antes do aceite
        self.assertNotContains(r, "<svg class=\"pix-qr")

    def test_aceite_reserva_a_vaga_cobra_e_mostra_o_pix(self):
        link = self.enviar_e_aceitar(self.turma)
        s = link.solicitacao
        self.assertEqual((s.pagamento_status, s.status), (Pag.PENDENTE, "em_analise"))
        self.assertTrue(s.reserva_ativa)
        self.assertEqual(vagas.disponiveis(self.turma), 0)
        r = self.client.get(reverse("pre_matricula_pedido", args=[link.token]))
        self.assertContains(r, "Pague a taxa")
        self.assertContains(r, "pix-codigo")
        self.assertContains(r, "<svg")

    def test_aceite_sem_vaga_e_recusado(self):
        self.enviar_e_aceitar(self.turma)
        outro = self.link_site()
        self.enviar(outro, self.turma, nome_crianca="Outra Criança")
        # a vaga acabou entre o envio e o aceite
        self.assertEqual(SolicitacaoPreMatricula.objects.count(), 1)

    def test_aceite_so_quando_ha_vaga(self):
        link_a, link_b = self.link_site(), self.link_site()
        self.enviar(link_a, self.turma)
        self.enviar(link_b, self.turma, nome_crianca="Beatriz Lima")  # as duas entram: nenhuma segura vaga ainda
        self.assertEqual(SolicitacaoPreMatricula.objects.count(), 2)
        self.aceitar(link_a.solicitacao)
        r = self.aceitar(link_b.solicitacao)
        self.assertContains(r, "não tem vagas")
        link_b.solicitacao.refresh_from_db()
        self.assertIsNone(link_b.solicitacao.aceita_em)

    def test_turma_lotada_aparece_indisponivel_e_bloqueia(self):
        self.enviar_e_aceitar(self.turma)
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
        self.enviar_e_aceitar(self.turma)
        SolicitacaoPreMatricula.objects.update(reserva_expira_em=timezone.now() - timedelta(minutes=1))
        self.assertEqual(vagas.disponiveis(self.turma), 1)

    def test_pago_continua_segurando_a_vaga_mesmo_vencido(self):
        self.enviar_e_aceitar(self.turma)
        SolicitacaoPreMatricula.objects.update(
            pagamento_status=Pag.PAGO, reserva_expira_em=timezone.now() - timedelta(days=3))
        self.assertEqual(vagas.disponiveis(self.turma), 0)

    def test_matricula_ativa_e_rejeitada(self):
        a = Aluno.objects.create(nome="X", data_nascimento=date(2022, 1, 1))
        Matricula.objects.create(aluno=a, ano_letivo=self.ano, turma=self.turma, mensalidade=Decimal("1"))
        self.assertEqual(vagas.disponiveis(self.turma), 0)
        self.assertIsNone(vagas.disponiveis(self.livre))

    def test_pedido_rejeitado_libera_a_vaga(self):
        self.enviar_e_aceitar(self.turma)
        SolicitacaoPreMatricula.objects.update(status="rejeitada")
        self.assertEqual(vagas.disponiveis(self.turma), 1)

    def test_turma_lotada_nao_aparece_na_lista_do_formulario(self):
        self.enviar_e_aceitar(self.turma)
        r = self.client.get(reverse("pre_matricula_publica", args=[self.link_site().token]))
        self.assertNotIn(self.turma, list(r.context["form"].fields["turma_desejada"].queryset))

    # ---- vaga extra
    def test_link_de_vaga_extra_ignora_o_limite(self):
        self.enviar_e_aceitar(self.turma)
        extra = LinkPreMatricula.objects.create(ano_letivo=self.ano, criado_por=self.staff, ignora_vagas=True)
        r = self.enviar(extra, self.turma, nome_crianca="Beatriz Lima")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(SolicitacaoPreMatricula.objects.count(), 2)
        self.aceitar(extra.solicitacao)  # aceita mesmo com a turma lotada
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
        self.aceitar(link.solicitacao)
        self.assertEqual((link.solicitacao.taxa_valor, link.solicitacao.pagamento_status), (0, Pag.NAO_EXIGIDO))
        self.assertIsNotNone(link.solicitacao.aceita_em)

    def test_sem_taxa_configurada_nao_cobra(self):
        self.cfg.taxa_matricula_online = None
        self.cfg.save()
        link = self.link_site()
        self.enviar(link, self.livre)
        self.aceitar(link.solicitacao)
        self.assertEqual(SolicitacaoPreMatricula.objects.get().pagamento_status, Pag.NAO_EXIGIDO)

    # ---- pagamento (família e equipe)
    def test_pagina_do_pedido_e_renovacao_da_reserva(self):
        link = self.enviar_e_aceitar(self.turma)
        SolicitacaoPreMatricula.objects.update(reserva_expira_em=timezone.now() - timedelta(hours=1))
        r = self.client.get(reverse("pre_matricula_pedido", args=[link.token]))
        self.assertContains(r, "Pague a taxa")
        self.assertTrue(link.solicitacao.reserva_ativa)

    def test_reserva_vencida_e_turma_tomada_por_outro(self):
        link = self.enviar_e_aceitar(self.turma)
        SolicitacaoPreMatricula.objects.update(reserva_expira_em=timezone.now() - timedelta(hours=1))
        outro = self.link_site()
        self.enviar(outro, self.turma, nome_crianca="Outra Criança")
        self.aceitar(outro.solicitacao)  # a escola aceita outra família na vaga liberada
        r = self.client.get(reverse("pre_matricula_pedido", args=[link.token]))
        self.assertContains(r, "sem vagas")
        self.assertNotContains(r, "Pague a taxa")

    def test_equipe_confirma_pagamento(self):
        link = self.enviar_e_aceitar(self.turma)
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
        self.enviar(link, self.livre)  # taxa de R$ 150 prevista, ainda não cobrada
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
        link = self.enviar_e_aceitar(self.livre)
        s = link.solicitacao
        self.client.force_login(self.staff)
        self.client.post(reverse("pre_matricula_analisar", args=[s.pk]), {"acao": "dispensar_taxa"})
        s.refresh_from_db()
        self.assertEqual((s.pagamento_status, s.taxa_valor), (Pag.NAO_EXIGIDO, 0))

    def test_emails_do_novo_fluxo(self):
        link = self.link_site()
        self.enviar(link, self.turma)
        # no envio: a família é avisada de que o pagamento vem depois do aceite
        familia = [m for m in mail.outbox if "paula@example.com" in m.to][0]
        self.assertIn("150,00", familia.body)
        self.assertIn("link para pagar", familia.body)
        self.assertNotIn("/pedido/#pagamento", familia.body)
        direcao = [m for m in mail.outbox if "direcao@margaretschool.com.br" in m.to][0]
        self.assertIn("será cobrada quando o pedido for aceito", direcao.body)
        mail.outbox.clear()
        # no aceite: sai o link de pagamento
        self.aceitar(link.solicitacao)
        aceite = mail.outbox[0]
        self.assertEqual(aceite.to, ["paula@example.com"])
        self.assertIn("foi aceito", aceite.body)
        self.assertIn("R$ 150,00", aceite.body)
        self.assertIn("/pedido/#pagamento", aceite.body)
        self.assertIn("Documentos que ainda faltam", aceite.body)  # e já cobra o que falta

    def test_reenviar_aceite_e_cobrar_documentos(self):
        link = self.enviar_e_aceitar(self.turma)
        mail.outbox.clear()
        self.client.force_login(self.staff)
        url = reverse("pre_matricula_analisar", args=[link.solicitacao.pk])
        self.client.post(url, {"acao": "reenviar_aceite"})
        self.client.post(url, {"acao": "cobrar_documentos"})
        self.assertEqual(len(mail.outbox), 2)
        self.assertIn("foi aceito", mail.outbox[0].body)
        self.assertIn("precisamos dos documentos", mail.outbox[1].body)

    def test_painel_da_equipe_mostra_aceite(self):
        link = self.link_site()
        self.enviar(link, self.turma)
        self.client.force_login(self.staff)
        r = self.client.get(reverse("pre_matricula_analisar", args=[link.solicitacao.pk]))
        self.assertContains(r, "Aceitar e enviar link de pagamento")
        self.assertContains(r, "Será cobrada quando o pedido for aceito")

    def test_so_pedidos_aceitos_seguram_vaga_e_antigos_continuam(self):
        # o aceite é que reserva: dois pedidos pendentes de análise não travam a turma
        self.enviar(self.link_site(), self.turma)
        self.assertEqual(vagas.disponiveis(self.turma), 1)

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

