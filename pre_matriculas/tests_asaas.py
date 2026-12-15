import json
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from administracao.models import ConfiguracaoEscola
from matriculas.models import AnoLetivo, Turma

from . import asaas
from .models import LinkPreMatricula, SolicitacaoPreMatricula
from .tests_vagas_taxa import LOCMEM, dados

TOKEN = "t" * 40
ASAAS = {"ASAAS_API_KEY": "$aact_hmlg_teste", "ASAAS_WEBHOOK_TOKEN": TOKEN, "ASAAS_SANDBOX": None, **LOCMEM}
COPIA = "00020126asaas-copia-e-cola6304ABCD"


def falso_asaas(metodo, caminho, **kw):
    if caminho == "/customers":
        return {"id": "cus_1"}
    if caminho == "/payments":
        assert kw["json"]["billingType"] == "PIX" and kw["json"]["value"] == 150.0
        assert kw["json"]["customer"] == "cus_1"
        return {"id": "pay_1", "invoiceUrl": "https://sandbox.asaas.com/i/pay_1"}
    if caminho == "/payments/pay_1/pixQrCode":
        return {"payload": COPIA, "encodedImage": "x"}
    raise AssertionError(caminho)


@override_settings(**ASAAS)
class AsaasTests(TestCase):
    def setUp(self):
        self.ano = AnoLetivo.objects.create(ano=2027, atual=True)
        self.turma = Turma.objects.create(nome="Jardim I", ano_letivo=self.ano, turno="manha", vagas=2)
        ConfiguracaoEscola.objects.create(taxa_matricula_online=Decimal("150"))

    def enviar(self, falso=falso_asaas):
        """Família envia o pedido e a secretaria aceita (é aí que a cobrança é criada no Asaas)."""
        link = LinkPreMatricula.objects.create(ano_letivo=self.ano, origem="site")
        self.client.post(reverse("pre_matricula_publica", args=[link.token]), dados(self.turma))
        staff = get_user_model().objects.create_user(f"sec{LinkPreMatricula.objects.count()}", password="x", is_staff=True)
        self.client.force_login(staff)
        with mock.patch.object(asaas, "_requisitar", side_effect=falso) as m:
            self.client.post(reverse("pre_matricula_analisar", args=[link.solicitacao.pk]), {"acao": "aceitar"})
        self.client.logout()
        link = LinkPreMatricula.objects.get(pk=link.pk)  # recarrega: a solicitação mudou com o aceite
        r = self.client.get(reverse("pre_matricula_pedido", args=[link.token]))
        return link, r, m

    def webhook(self, evento="PAYMENT_RECEIVED", id_="pay_1", token=TOKEN):
        return self.client.post(
            reverse("asaas_webhook"), json.dumps({"event": evento, "payment": {"id": id_}}),
            content_type="application/json", headers={"asaas-access-token": token} if token else {})

    def test_cria_cobranca_e_mostra_pix_do_asaas(self):
        link, r, m = self.enviar()
        s = link.solicitacao
        self.assertEqual((s.asaas_cobranca_id, s.pix_copia_cola), ("pay_1", COPIA))
        self.assertContains(r, COPIA)
        self.assertContains(r, "confirmado automaticamente")
        self.assertEqual(m.call_count, 3)

    def test_envio_do_pedido_nao_cria_cobranca(self):
        link = LinkPreMatricula.objects.create(ano_letivo=self.ano, origem="site")
        with mock.patch.object(asaas, "_requisitar") as m:
            self.client.post(reverse("pre_matricula_publica", args=[link.token]), dados(self.turma))
        m.assert_not_called()
        self.assertEqual(link.solicitacao.pagamento_status, "nao_exigido")

    def test_falha_do_asaas_cai_no_pix_estatico(self):
        link, r, _ = self.enviar(falso=RuntimeError("fora do ar"))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(link.solicitacao.asaas_cobranca_id, "")
        self.assertEqual(link.solicitacao.pagamento_status, "pendente")  # aceito e cobrável, pelo PIX estático

    def test_webhook_baixa_o_pagamento_e_avisa(self):
        link, _, _ = self.enviar()
        mail.outbox.clear()
        self.assertEqual(self.webhook().status_code, 200)
        s = link.solicitacao
        s.refresh_from_db()
        self.assertEqual((s.pagamento_status, s.pagamento_forma), ("pago", "asaas-pix"))
        self.assertIsNotNone(s.pago_em)
        destinos = sorted(d for m in mail.outbox for d in m.to)
        self.assertEqual(destinos, ["direcao@margaretschool.com.br", "paula@example.com"])

    def test_webhook_e_idempotente(self):
        self.enviar()
        mail.outbox.clear()
        self.webhook()
        self.webhook("PAYMENT_CONFIRMED")
        self.assertEqual(len(mail.outbox), 2)

    def test_webhook_recusa_token_errado_ou_ausente(self):
        link, _, _ = self.enviar()
        self.assertEqual(self.webhook(token="errado").status_code, 403)
        self.assertEqual(self.webhook(token=None).status_code, 403)
        link.solicitacao.refresh_from_db()
        self.assertEqual(link.solicitacao.pagamento_status, "pendente")

    @override_settings(ASAAS_WEBHOOK_TOKEN="")
    def test_webhook_sem_token_configurado_recusa_tudo(self):
        self.assertEqual(self.webhook(token="").status_code, 403)

    def test_eventos_e_cobrancas_desconhecidos_sao_ignorados(self):
        link, _, _ = self.enviar()
        self.assertEqual(self.webhook("PAYMENT_OVERDUE").status_code, 200)
        self.assertEqual(self.webhook(id_="pay_outra").status_code, 200)
        link.solicitacao.refresh_from_db()
        self.assertEqual(link.solicitacao.pagamento_status, "pendente")

    def test_so_post(self):
        self.assertEqual(self.client.get(reverse("asaas_webhook")).status_code, 405)

    def test_pagamento_apos_reserva_vencida_alerta_a_direcao(self):
        from datetime import timedelta
        from django.utils import timezone
        link, _, _ = self.enviar()
        SolicitacaoPreMatricula.objects.update(reserva_expira_em=timezone.now() - timedelta(hours=1))
        mail.outbox.clear()
        self.webhook()
        direcao = [m for m in mail.outbox if "direcao@margaretschool.com.br" in m.to][0]
        self.assertIn("depois do fim da reserva", direcao.body)

    @override_settings(ASAAS_API_KEY="")
    def test_sem_chave_nao_chama_o_asaas(self):
        with mock.patch.object(asaas, "_requisitar") as m:
            link = LinkPreMatricula.objects.create(ano_letivo=self.ano, origem="site")
            self.client.post(reverse("pre_matricula_publica", args=[link.token]), dados(self.turma))
            staff = get_user_model().objects.create_user("sec", password="x", is_staff=True)
            self.client.force_login(staff)
            self.client.post(reverse("pre_matricula_analisar", args=[link.solicitacao.pk]), {"acao": "aceitar"})
        m.assert_not_called()
        link.solicitacao.refresh_from_db()
        self.assertEqual(link.solicitacao.pagamento_status, "pendente")

    def test_ambiente_pela_chave(self):
        self.assertIn("sandbox", asaas._base())
        with override_settings(ASAAS_API_KEY="$aact_prod_xyz"):
            self.assertEqual(asaas._base(), "https://api.asaas.com/v3")
