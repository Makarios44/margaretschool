import hashlib
import hmac
import json
from datetime import timedelta
from decimal import Decimal
from unittest import mock

import requests
from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from administracao.models import ConfiguracaoEscola
from matriculas.models import AnoLetivo, Turma

from . import mercadopago
from .models import LinkPreMatricula, SolicitacaoPreMatricula
from .tests_vagas_taxa import LOCMEM, dados

SEGREDO = "segredo-do-webhook"
MP = {"MERCADOPAGO_ACCESS_TOKEN": "APP_USR-teste", "MERCADOPAGO_WEBHOOK_SECRET": SEGREDO, **LOCMEM}
COPIA = "00020126mercadopago-copia-e-cola6304ABCD"
ORDER = "ORD01JYH1Z1YJN4HZ8J3Q0RB3YP6D"


def falso_mp(metodo, caminho, **kw):
    if metodo == "POST" and caminho == "/v1/orders":
        c = kw["json"]
        assert c["type"] == "online" and c["processing_mode"] == "automatic"
        assert c["total_amount"] == "150.00" and c["transactions"]["payments"][0]["amount"] == "150.00"
        assert c["transactions"]["payments"][0]["payment_method"] == {"id": "pix", "type": "bank_transfer"}
        assert c["transactions"]["payments"][0]["expiration_time"].startswith("P")
        assert c["external_reference"].startswith("MS2027-") and c["payer"]["email"] == "paula@example.com"
        assert kw["idempotencia"].startswith("matricula-")
        return {"id": ORDER, "status": "action_required", "status_detail": "waiting_transfer",
                "transactions": {"payments": [{"id": "PAY1", "payment_method": {
                    "id": "pix", "type": "bank_transfer", "qr_code": COPIA, "qr_code_base64": "x",
                    "ticket_url": "https://www.mercadopago.com.br/sandbox/ticket"}}]}}
    raise AssertionError((metodo, caminho))


def consulta(status="processed", valor="150.00", id_=ORDER, referencia=None):
    def _f(metodo, caminho, **kw):
        assert metodo == "GET" and caminho == f"/v1/orders/{id_}", (metodo, caminho)
        pedido = SolicitacaoPreMatricula.objects.first()
        return {"id": id_, "status": status, "status_detail": "accredited", "total_paid_amount": valor,
                "external_reference": referencia or (pedido.protocolo if pedido else "")}
    return _f


@override_settings(**MP)
class MercadoPagoTests(TestCase):
    def setUp(self):
        self.ano = AnoLetivo.objects.create(ano=2027, atual=True)
        self.turma = Turma.objects.create(nome="Jardim I", ano_letivo=self.ano, turno="manha", vagas=2)
        ConfiguracaoEscola.objects.create(taxa_matricula_online=Decimal("150"))

    def enviar(self, falso=falso_mp):
        """Família envia o pedido e a secretaria aceita (é aí que a cobrança é criada)."""
        link = LinkPreMatricula.objects.create(ano_letivo=self.ano, origem="site")
        self.client.post(reverse("pre_matricula_publica", args=[link.token]), dados(self.turma))
        staff = get_user_model().objects.create_user(f"sec{LinkPreMatricula.objects.count()}", password="x", is_staff=True)
        self.client.force_login(staff)
        with mock.patch.object(mercadopago, "_requisitar", side_effect=falso) as m:
            self.client.post(reverse("pre_matricula_analisar", args=[link.solicitacao.pk]), {"acao": "aceitar"})
        self.client.logout()
        link = LinkPreMatricula.objects.get(pk=link.pk)  # recarrega: a solicitação mudou com o aceite
        r = self.client.get(reverse("pre_matricula_pedido", args=[link.token]))
        return link, r, m

    def webhook(self, id_=ORDER, tipo="order", assinar=True, segredo=SEGREDO, api=None, request_id="req-1"):
        ts = "1704908010"
        cabecalhos = {"x-request-id": request_id}
        if assinar:
            manifesto = f"id:{str(id_).lower()};request-id:{request_id};ts:{ts};"
            v1 = hmac.new(segredo.encode(), manifesto.encode(), hashlib.sha256).hexdigest()
            cabecalhos["x-signature"] = f"ts={ts},v1={v1}"
        corpo = json.dumps({"type": tipo, "action": "order.processed", "data": {"id": str(id_)}})
        with mock.patch.object(mercadopago, "_requisitar", side_effect=api or consulta()) as m:
            r = self.client.post(f"{reverse('mercadopago_webhook')}?data.id={id_}&type={tipo}", corpo,
                                 content_type="application/json", headers=cabecalhos)
        self.webhook_chamadas = m.call_count
        return r

    def test_cria_cobranca_e_mostra_pix_do_mercado_pago(self):
        link, r, m = self.enviar()
        s = link.solicitacao
        self.assertEqual((s.cobranca_id, s.pix_copia_cola), (ORDER, COPIA))
        self.assertIn("mercadopago.com.br", s.cobranca_url)
        self.assertContains(r, COPIA)
        self.assertContains(r, "confirmado automaticamente")
        self.assertEqual(m.call_count, 1)

    def test_envio_do_pedido_nao_cria_cobranca(self):
        link = LinkPreMatricula.objects.create(ano_letivo=self.ano, origem="site")
        with mock.patch.object(mercadopago, "_requisitar") as m:
            self.client.post(reverse("pre_matricula_publica", args=[link.token]), dados(self.turma))
        m.assert_not_called()
        self.assertEqual(link.solicitacao.pagamento_status, "nao_exigido")

    def test_falha_do_mercado_pago_cai_no_pix_estatico(self):
        link, r, _ = self.enviar(falso=RuntimeError("fora do ar"))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(link.solicitacao.cobranca_id, "")
        self.assertEqual(link.solicitacao.pagamento_status, "pendente")  # aceito e cobrável, pelo PIX estático

    def test_order_sem_qr_code_na_criacao_e_lida_de_novo(self):
        def falso(metodo, caminho, **kw):
            if metodo == "POST":
                return {"id": ORDER, "status": "created", "transactions": {"payments": [{}]}}
            assert (metodo, caminho) == ("GET", f"/v1/orders/{ORDER}")
            return falso_mp("POST", "/v1/orders", idempotencia="matricula-x", json={
                "type": "online", "processing_mode": "automatic", "total_amount": "150.00",
                "external_reference": "MS2027-00001", "payer": {"email": "paula@example.com"},
                "transactions": {"payments": [{"amount": "150.00", "payment_method": {"id": "pix", "type": "bank_transfer"},
                                               "expiration_time": "P2DT0H0M"}]}})
        link, _, m = self.enviar(falso=falso)
        self.assertEqual((link.solicitacao.cobranca_id, link.solicitacao.pix_copia_cola), (ORDER, COPIA))
        self.assertEqual(m.call_count, 2)

    def test_resposta_sem_qr_code_nao_vira_cobranca(self):
        link, _, _ = self.enviar(falso=lambda *a, **k: {"id": 1, "point_of_interaction": {}})
        self.assertEqual((link.solicitacao.cobranca_id, link.solicitacao.pix_copia_cola), ("", ""))

    def test_webhook_baixa_o_pagamento_e_avisa(self):
        link, _, _ = self.enviar()
        mail.outbox.clear()
        self.assertEqual(self.webhook().status_code, 200)
        s = link.solicitacao
        s.refresh_from_db()
        self.assertEqual((s.pagamento_status, s.pagamento_forma), ("pago", "mercadopago-pix"))
        self.assertIsNotNone(s.pago_em)
        destinos = sorted(d for m in mail.outbox for d in m.to)
        self.assertEqual(destinos, ["direcao@margaretschool.com.br", "paula@example.com"])

    def test_webhook_e_idempotente(self):
        self.enviar()
        mail.outbox.clear()
        self.webhook()
        self.webhook(request_id="req-2")
        self.assertEqual(len(mail.outbox), 2)

    def test_webhook_recusa_assinatura_errada_ou_ausente(self):
        link, _, _ = self.enviar()
        self.assertEqual(self.webhook(segredo="outro").status_code, 403)
        self.assertEqual(self.webhook(assinar=False).status_code, 403)
        self.assertEqual(self.webhook_chamadas, 0)  # nem consulta a API
        link.solicitacao.refresh_from_db()
        self.assertEqual(link.solicitacao.pagamento_status, "pendente")

    def test_assinatura_usa_id_em_minusculas(self):
        link, _, _ = self.enviar()
        ts, rid = "1", "r"
        v1 = hmac.new(SEGREDO.encode(), f"id:abc123;request-id:{rid};ts:{ts};".encode(), hashlib.sha256).hexdigest()
        req = mock.Mock(headers={"x-signature": f"ts={ts},v1={v1}", "x-request-id": rid})
        self.assertTrue(mercadopago.assinatura_valida(req, "ABC123"))

    @override_settings(MERCADOPAGO_WEBHOOK_SECRET="")
    def test_sem_segredo_confia_so_na_consulta_a_api(self):
        link, _, _ = self.enviar()
        self.assertEqual(self.webhook(assinar=False).status_code, 200)
        link.solicitacao.refresh_from_db()
        self.assertEqual(link.solicitacao.pagamento_status, "pago")

    def test_pagamento_nao_aprovado_e_ignorado(self):
        link, _, _ = self.enviar()
        for status in ("action_required", "expired", "canceled", "failed"):
            self.assertEqual(self.webhook(api=consulta(status)).status_code, 200)
        link.solicitacao.refresh_from_db()
        self.assertEqual(link.solicitacao.pagamento_status, "pendente")

    def test_valor_menor_que_a_taxa_nao_da_baixa(self):
        link, _, _ = self.enviar()
        self.webhook(api=consulta(valor="10.00"))
        link.solicitacao.refresh_from_db()
        self.assertEqual(link.solicitacao.pagamento_status, "pendente")

    def test_pagamentos_e_eventos_desconhecidos_sao_ignorados(self):
        link, _, _ = self.enviar()
        self.assertEqual(self.webhook(tipo="payment").status_code, 200)  # evento de outro tipo
        self.assertEqual(self.webhook(id_="ORDOUTRA999", api=consulta(id_="ORDOUTRA999")).status_code, 200)  # processada, mas não é nossa
        self.assertEqual(self.webhook(id_="abc").status_code, 200)  # formato inválido: nem consulta
        link.solicitacao.refresh_from_db()
        self.assertEqual(link.solicitacao.pagamento_status, "pendente")

    def test_notificacao_de_teste_do_painel_nao_quebra(self):
        def nao_achou(*a, **k):
            raise mercadopago.ErroApi(404, "not found")
        self.assertEqual(self.webhook(id_="ORD00TESTE", api=nao_achou).status_code, 200)

    def test_erro_ao_consultar_pede_nova_tentativa(self):
        self.enviar()
        def cai(*a, **k):
            raise mercadopago.ErroApi(500, "boom")
        self.assertEqual(self.webhook(api=cai).status_code, 502)
        def timeout(*a, **k):
            raise requests.Timeout()
        self.assertEqual(self.webhook(api=timeout).status_code, 502)

    def test_so_post(self):
        self.assertEqual(self.client.get(reverse("mercadopago_webhook")).status_code, 405)

    def test_pagamento_apos_reserva_vencida_alerta_a_direcao(self):
        self.enviar()
        SolicitacaoPreMatricula.objects.update(reserva_expira_em=timezone.now() - timedelta(hours=1))
        mail.outbox.clear()
        self.webhook()
        direcao = [m for m in mail.outbox if "direcao@margaretschool.com.br" in m.to][0]
        self.assertIn("depois do fim da reserva", direcao.body)

    @override_settings(MERCADOPAGO_ACCESS_TOKEN="")
    def test_sem_token_nao_chama_o_mercado_pago(self):
        with mock.patch.object(mercadopago, "_requisitar") as m:
            link = LinkPreMatricula.objects.create(ano_letivo=self.ano, origem="site")
            self.client.post(reverse("pre_matricula_publica", args=[link.token]), dados(self.turma))
            staff = get_user_model().objects.create_user("sec", password="x", is_staff=True)
            self.client.force_login(staff)
            self.client.post(reverse("pre_matricula_analisar", args=[link.solicitacao.pk]), {"acao": "aceitar"})
        m.assert_not_called()
        link.solicitacao.refresh_from_db()
        self.assertEqual(link.solicitacao.pagamento_status, "pendente")

    def test_reenvio_cria_cobranca_quando_a_primeira_falhou(self):
        link, _, _ = self.enviar(falso=RuntimeError("fora do ar"))
        self.assertEqual(link.solicitacao.cobranca_id, "")
        staff = get_user_model().objects.create_user("sec9", password="x", is_staff=True)
        self.client.force_login(staff)
        with mock.patch.object(mercadopago, "_requisitar", side_effect=falso_mp):
            self.client.post(reverse("pre_matricula_analisar", args=[link.solicitacao.pk]), {"acao": "reenviar_aceite"})
        link.solicitacao.refresh_from_db()
        self.assertEqual(link.solicitacao.cobranca_id, ORDER)

    def test_reenvio_com_reserva_vencida_troca_a_cobranca(self):
        link, _, _ = self.enviar()
        SolicitacaoPreMatricula.objects.update(reserva_expira_em=timezone.now() - timedelta(hours=1))
        staff = get_user_model().objects.create_user("sec9", password="x", is_staff=True)
        self.client.force_login(staff)
        with mock.patch.object(mercadopago, "_requisitar", side_effect=falso_mp) as m:
            self.client.post(reverse("pre_matricula_analisar", args=[link.solicitacao.pk]), {"acao": "reenviar_aceite"})
        self.assertEqual(m.call_count, 1)  # uma cobrança nova, com novo prazo
        link.solicitacao.refresh_from_db()
        self.assertTrue(link.solicitacao.reserva_ativa)
        self.assertEqual(link.solicitacao.cobranca_id, ORDER)

    def test_vencimento_respeita_os_limites_do_mercado_pago(self):
        import re
        link, _, _ = self.enviar()
        s = link.solicitacao

        def minutos(texto):
            d, h, m = map(int, re.fullmatch(r"P(\d+)DT(\d+)H(\d+)M", texto).groups())
            return d * 1440 + h * 60 + m

        s.reserva_expira_em = timezone.now() + timedelta(minutes=2)
        self.assertGreaterEqual(minutos(mercadopago._vencimento(s)), 30)  # mínimo do Mercado Pago
        s.reserva_expira_em = timezone.now() + timedelta(days=90)
        self.assertLessEqual(minutos(mercadopago._vencimento(s)), 30 * 1440)  # máximo
        s.reserva_expira_em = timezone.now() + timedelta(hours=48)
        self.assertIn(minutos(mercadopago._vencimento(s)), (2879, 2880))
