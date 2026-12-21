import hashlib
import hmac
import json
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from pre_matriculas import mercadopago

from .models import LinkPagamento

SEGREDO = "segredo-do-webhook"
CONF = {"MERCADOPAGO_ACCESS_TOKEN": "APP_USR-teste", "MERCADOPAGO_WEBHOOK_SECRET": SEGREDO,
        "EMAIL_BACKEND": "django.core.mail.backends.locmem.EmailBackend", "EMAIL_EM_SEGUNDO_PLANO": False,
        "EMAIL_DIRECAO": "direcao@example.com"}
COPIA = "00020126mercadopago-link-6304ABCD"
ORDER = "ORD01LINKTESTE0000000000000"


CARTAO_ID = "ORD01LINKCARTAO000000000000"
CHECKOUT = "https://www.mercadopago.com.br/checkout/v1/redirect?order_id=" + CARTAO_ID
CORPOS = []


def falso(metodo, caminho, **kw):
    assert (metodo, caminho) == ("POST", "/v1/orders"), (metodo, caminho)
    c = kw["json"]
    CORPOS.append(c)
    if "config" in c:  # Checkout Pro (cartão)
        assert c["processing_mode"] == "manual" and c["external_reference"].endswith("-C")
        assert kw["idempotencia"].startswith("linkc-") and c["items"][0]["unit_price"] == c["total_amount"]
        return {"id": CARTAO_ID, "status": "created", "checkout_url": CHECKOUT}
    assert c["external_reference"].startswith("LP-") and c["total_amount"] == "1.00"
    assert kw["idempotencia"].startswith("link-")
    return {"id": ORDER, "status": "action_required", "transactions": {"payments": [{"payment_method": {
        "id": "pix", "type": "bank_transfer", "qr_code": COPIA, "ticket_url": "https://mp.example/ticket"}}]}}


@override_settings(**CONF)
class LinkPagamentoTests(TestCase):
    def setUp(self):
        self.staff = get_user_model().objects.create_user("sec", password="x", is_staff=True)

    def criar(self, falso_=falso, **extra):
        self.client.force_login(self.staff)
        dados = {"descricao": "Teste do PIX", "valor": "1.00", "pagador_nome": "Maria", "pagador_email": "",
                 "taxa_cartao_paga_por": "escola", "taxa_cartao_percentual": "0", "max_parcelas": "1",
                 "juros_parcelas_por": "familia", "parcelas_sem_juros": "1", **extra}
        with mock.patch.object(mercadopago, "_requisitar", side_effect=falso_) as m:
            r = self.client.post(reverse("link_pagamento_list"), dados)
        self.client.logout()
        return r, m

    def webhook(self, status="processed", valor="1.00", referencia=None, order=ORDER):
        link = LinkPagamento.objects.get()
        ts = "1704908010"
        manifesto = f"id:{order.lower()};request-id:r1;ts:{ts};"
        v1 = hmac.new(SEGREDO.encode(), manifesto.encode(), hashlib.sha256).hexdigest()

        def api(metodo, caminho, **kw):
            assert (metodo, caminho) == ("GET", f"/v1/orders/{order}")
            ref = link.referencia + ("-C" if order == CARTAO_ID else "")
            return {"id": order, "status": status, "total_paid_amount": valor, "external_reference": referencia or ref}
        corpo = {"action": "order.processed", "type": "order", "data": {"id": order}}
        with mock.patch.object(mercadopago, "_requisitar", side_effect=api):
            return self.client.post(f"/webhooks/mercadopago/?data.id={order}&type=order", json.dumps(corpo),
                                    content_type="application/json",
                                    HTTP_X_SIGNATURE=f"ts={ts},v1={v1}", HTTP_X_REQUEST_ID="r1")

    def test_so_a_equipe_cria_links(self):
        self.assertEqual(self.client.get(reverse("link_pagamento_list")).status_code, 302)
        user = get_user_model().objects.create_user("pai", password="x")
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse("link_pagamento_list")).status_code, 403)

    def test_cria_link_com_pix_e_pagina_publica_mostra_o_qr(self):
        r, m = self.criar()
        self.assertRedirects(r, reverse("link_pagamento_list"), fetch_redirect_response=False)
        link = LinkPagamento.objects.get()
        self.assertEqual((link.cobranca_id, link.pix_copia_cola, link.status), (ORDER, COPIA, "aberto"))
        self.assertTrue(link.pix_vigente)
        pagina = self.client.get(reverse("link_pagamento_publico", args=[link.token]))  # sem login
        self.assertContains(pagina, COPIA)
        self.assertContains(pagina, "Teste do PIX")
        self.assertContains(pagina, "pix-qr")
        self.assertEqual(pagina["X-Robots-Tag"], "noindex, nofollow")
        self.assertEqual(m.call_count, 1)  # abrir a página não cria outra cobrança

    def test_valor_zero_ou_negativo_e_recusado(self):
        for valor in ("0", "-5"):
            self.criar(valor=valor)
        self.assertFalse(LinkPagamento.objects.exists())

    def test_falha_da_api_cria_o_link_sem_pix_e_a_pagina_avisa(self):
        def erro(*a, **k):
            raise mercadopago.ErroApi(400, "invalid")
        self.criar(erro)
        link = LinkPagamento.objects.get()
        self.assertFalse(link.pix_copia_cola)
        with mock.patch.object(mercadopago, "_requisitar", side_effect=erro):
            pagina = self.client.get(reverse("link_pagamento_publico", args=[link.token]))
        self.assertContains(pagina, "Não foi possível gerar o PIX")

    def test_pix_vencido_e_renovado_ao_abrir_o_link(self):
        self.criar()
        LinkPagamento.objects.update(pix_expira_em="2020-01-01T00:00:00Z")
        link = LinkPagamento.objects.get()
        with mock.patch.object(mercadopago, "_requisitar", side_effect=falso) as m:
            self.client.get(reverse("link_pagamento_publico", args=[link.token]))
        self.assertEqual(m.call_count, 1)
        self.assertTrue(LinkPagamento.objects.get().pix_vigente)

    def test_webhook_da_baixa_e_avisa_a_direcao(self):
        self.criar()
        r = self.webhook()
        self.assertEqual((r.status_code, r.content), (200, b"ok"))
        link = LinkPagamento.objects.get()
        self.assertEqual((link.status, link.valor_pago), ("pago", Decimal("1.00")))
        self.assertIsNotNone(link.pago_em)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["direcao@example.com"])
        self.assertEqual(self.client.get(reverse("link_pagamento_status", args=[link.token])).json(), {"status": "pago"})
        self.assertContains(self.client.get(reverse("link_pagamento_publico", args=[link.token])), "Pagamento confirmado")
        self.webhook()  # repetido: não avisa de novo
        self.assertEqual(len(mail.outbox), 1)

    def test_webhook_ignora_order_nao_processada_valor_menor_e_referencia_errada(self):
        self.criar()
        self.webhook(status="action_required")
        self.webhook(valor="0.50")
        self.webhook(referencia="LP-999")
        self.assertEqual(LinkPagamento.objects.get().status, "aberto")
        self.assertEqual(len(mail.outbox), 0)

    def test_cancelar_link(self):
        self.criar()
        link = LinkPagamento.objects.get()
        self.client.force_login(self.staff)
        self.client.post(reverse("link_pagamento_cancelar", args=[link.pk]))
        self.assertEqual(LinkPagamento.objects.get().status, "cancelado")
        with mock.patch.object(mercadopago, "_requisitar", side_effect=AssertionError):
            self.assertContains(self.client.get(reverse("link_pagamento_publico", args=[link.token])), "cancelado")

    def test_sem_token_do_mercado_pago_a_lista_avisa(self):
        self.client.force_login(self.staff)
        with override_settings(MERCADOPAGO_ACCESS_TOKEN=""):
            self.assertContains(self.client.get(reverse("link_pagamento_list")), "MERCADOPAGO_ACCESS_TOKEN")


    # ---------- cartão ----------

    def test_cartao_desligado_nao_cria_checkout(self):
        CORPOS.clear()
        self.criar()  # o formulário sem "aceita_cartao" marcado
        self.assertEqual(len(CORPOS), 1)
        link = LinkPagamento.objects.get()
        self.assertFalse(link.cartao_url)
        self.assertNotContains(self.client.get(reverse("link_pagamento_publico", args=[link.token])), "Pagar com cartão")

    def cartao(self, **extra):
        CORPOS.clear()
        self.criar(aceita_cartao="on", **extra)
        return LinkPagamento.objects.get(), [c for c in CORPOS if "config" in c][0]

    def test_cartao_escola_paga_taxa_e_juros_ate_6x(self):
        link, c = self.cartao(max_parcelas="10", juros_parcelas_por="escola", parcelas_sem_juros="6")
        self.assertEqual((link.cartao_order_id, link.cartao_url, link.valor_cartao), (CARTAO_ID, CHECKOUT, Decimal("1.00")))
        self.assertEqual(c["total_amount"], "1.00")
        pm = c["config"]["payment_method"]
        self.assertEqual(pm["max_installments"], 10)
        self.assertEqual(pm["installments"]["interest_free"], {"type": "range", "values": [1, 6]})
        self.assertIn("bank_transfer", pm["not_allowed_types"])
        retorno = reverse("link_pagamento_publico", args=[link.token])
        self.assertTrue(c["config"]["online"]["success_url"].endswith(retorno))
        self.assertEqual(c["config"]["online"]["auto_return"], "approved")
        self.assertTrue(c["payer"]["email"])  # obrigatório no Checkout Pro
        pagina = self.client.get(retorno)
        self.assertContains(pagina, CHECKOUT)
        self.assertContains(pagina, "Em até <strong>10x</strong>")
        self.assertContains(pagina, "Sem juros até <strong>6x</strong>")

    def test_cartao_familia_paga_juros_manda_interest_free_none(self):
        link, c = self.cartao(max_parcelas="3", juros_parcelas_por="familia")
        self.assertEqual(c["config"]["payment_method"]["installments"]["interest_free"], {"type": "none"})
        self.assertEqual(link.sem_juros_ate, 0)

    def test_cartao_familia_paga_a_taxa_soma_ao_valor(self):
        link, c = self.cartao(valor="100.00", taxa_cartao_paga_por="familia", taxa_cartao_percentual="4.98")
        self.assertEqual(link.valor_cartao, Decimal("105.25"))  # 100 / (1 - 0,0498) = 105,241…, sempre arredondado para cima
        self.assertEqual(c["total_amount"], "105.25")
        pagina = self.client.get(reverse("link_pagamento_publico", args=[link.token]))
        self.assertContains(pagina, "inclui R$ 5,25 de taxa do cartão")

    def test_formulario_valida_taxa_e_parcelas(self):
        self.criar(aceita_cartao="on", taxa_cartao_paga_por="familia", taxa_cartao_percentual="0")
        self.criar(aceita_cartao="on", max_parcelas="3", parcelas_sem_juros="5", juros_parcelas_por="escola")
        self.assertFalse(LinkPagamento.objects.exists())

    def test_webhook_do_cartao_da_baixa_com_valor_do_cartao(self):
        self.cartao(valor="100.00", taxa_cartao_paga_por="familia", taxa_cartao_percentual="4.98")
        self.webhook(order=CARTAO_ID, valor="100.00")  # menos que o valor do cartão (105,24): ignora
        self.assertEqual(LinkPagamento.objects.get().status, "aberto")
        r = self.webhook(order=CARTAO_ID, valor="120.00")  # com juros de parcelamento o valor pago é maior
        self.assertEqual(r.content, b"ok")
        link = LinkPagamento.objects.get()
        self.assertEqual((link.status, link.pago_forma, link.pago_order_id), ("pago", "cartão de crédito", CARTAO_ID))
        self.assertIn("cartão de crédito", mail.outbox[0].body)

    def test_pagamento_em_duplicidade_avisa_a_direcao(self):
        self.cartao()
        self.webhook(order=ORDER)  # PIX pago
        self.assertEqual(len(mail.outbox), 1)
        self.webhook(order=CARTAO_ID)  # e depois o cartão
        self.assertEqual(len(mail.outbox), 2)
        self.assertIn("duplicidade", mail.outbox[1].subject)
        self.assertEqual(LinkPagamento.objects.get().pago_forma, "PIX")

    def test_falha_so_no_cartao_mantem_o_pix(self):
        def so_pix(metodo, caminho, **kw):
            if "config" in kw["json"]:
                raise mercadopago.ErroApi(400, "invalid_installments")
            return falso(metodo, caminho, **kw)
        self.criar(so_pix, aceita_cartao="on")
        link = LinkPagamento.objects.get()
        self.assertTrue(link.pix_copia_cola and not link.cartao_url)
        with mock.patch.object(mercadopago, "_requisitar", side_effect=so_pix):
            pagina = self.client.get(reverse("link_pagamento_publico", args=[link.token]))
        self.assertContains(pagina, COPIA)
        self.assertNotContains(pagina, "Pagar com cartão")
