import json
from datetime import timedelta
from decimal import Decimal as D
from unittest import mock

from django.core import mail
from django.core.management import call_command
from django.test import override_settings
from django.urls import reverse

from alunos.models import Aluno, Responsavel
from pre_matriculas import mercadopago

from .models import Cobranca, LinkPagamento
from .tests import CFG, HOJE, Base
from .tests_links import CARTAO_ID, CONF, ORDER, SEGREDO, falso

import hashlib
import hmac


@override_settings(FINANCEIRO=CFG, **CONF)
class MensalidadeLinkTests(Base):
    def setUp(self):
        super().setUp()
        self.resp = self.aluno.responsaveis.get()
        self.resp.email = "ana@example.com"
        self.resp.save()

    def mensalidade(self, dias=3, **kw):
        return self.cobranca(dias_para_vencer=dias, tipo="mensalidade", descricao="Mensalidade 12/2026", **kw)

    def gerar(self, c, falso_=falso):
        with mock.patch.object(mercadopago, "_requisitar", side_effect=falso_):
            return self.client.post(reverse("cobranca_gerar_link", args=[c.pk]))

    def webhook(self, order, link):
        ts = "1704908010"
        v1 = hmac.new(SEGREDO.encode(), f"id:{order.lower()};request-id:r1;ts:{ts};".encode(), hashlib.sha256).hexdigest()

        def api(metodo, caminho, **kw):
            ref = link.referencia + ("-C" if order == CARTAO_ID else "")
            return {"id": order, "status": "processed", "total_paid_amount": str(link.valor), "external_reference": ref}
        with mock.patch.object(mercadopago, "_requisitar", side_effect=api):
            return self.client.post(f"/webhooks/mercadopago/?data.id={order}&type=order",
                                    json.dumps({"type": "order", "data": {"id": order}}), content_type="application/json",
                                    HTTP_X_SIGNATURE=f"ts={ts},v1={v1}", HTTP_X_REQUEST_ID="r1")

    def test_link_reaproveitado_e_renovado_quando_o_valor_muda(self):
        from . import links
        c = self.mensalidade(dias=3)
        a = links.link_da_cobranca(c)
        self.assertEqual((a.valor, a.cobranca_id, a.pagador_email), (D("600.00"), c.pk, "ana@example.com"))
        self.assertEqual(links.link_da_cobranca(c).pk, a.pk)  # mesmo valor: reaproveita
        Cobranca.objects.filter(pk=c.pk).update(vencimento=HOJE - timedelta(days=10))
        c.refresh_from_db()
        b = links.link_da_cobranca(c)  # venceu: multa 12,00 + juros 2,00
        self.assertNotEqual(a.pk, b.pk)
        self.assertEqual((b.valor, b.multa, b.juros), (D("614.00"), D("12.00"), D("2.00")))
        a.refresh_from_db()
        self.assertEqual(a.status, "cancelado")

    def test_pagamento_do_link_da_baixa_na_mensalidade(self):
        from . import links
        c = self.mensalidade(dias=-10)
        link = links.link_da_cobranca(c)
        link.pix_order_id, link.pix_copia_cola = ORDER, "x"
        link.save()
        self.client.logout()
        r = self.webhook(ORDER, link)
        self.assertEqual(r.content, b"ok")
        c.refresh_from_db()
        self.assertEqual((c.situacao, c.forma_pagamento, c.valor_pago, c.multa, c.juros),
                         ("paga", "pix", D("614.00"), D("12.00"), D("2.00")))
        self.assertTrue(c.recibo_numero)

    def test_pagamento_no_cartao_registra_forma_cartao(self):
        from . import links
        c = self.mensalidade()
        link = links.link_da_cobranca(c)
        link.cartao_order_id = CARTAO_ID
        link.save()
        self.webhook(CARTAO_ID, link)
        c.refresh_from_db()
        self.assertEqual((c.situacao, c.forma_pagamento), ("paga", "cartao"))

    def test_pagamento_de_cobranca_ja_fechada_avisa_a_direcao(self):
        from . import links
        c = self.mensalidade()
        link = links.link_da_cobranca(c)
        link.pix_order_id = ORDER
        link.save()
        c.registrar_pagamento(HOJE, "dinheiro")  # a secretaria recebeu em mãos antes
        self.webhook(ORDER, link)
        self.assertEqual(len(mail.outbox), 2)
        self.assertTrue(any("já fechada" in m.subject for m in mail.outbox))
        c.refresh_from_db()
        self.assertEqual(c.forma_pagamento, "dinheiro")  # o Financeiro não é sobrescrito

    def test_envia_email_ao_responsavel(self):
        c = self.mensalidade()
        with mock.patch.object(mercadopago, "_requisitar", side_effect=lambda *a, **k: (_ for _ in ()).throw(mercadopago.ErroApi(500, "x"))):
            r = self.client.post(reverse("cobranca_enviar_link", args=[c.pk]), follow=True)
        self.assertContains(r, "E-mail enviado para ana@example.com")
        self.assertEqual(mail.outbox[0].to, ["ana@example.com"])
        link = c.links_pagamento.get()
        self.assertIn(f"/pagar/{link.token}/", mail.outbox[0].body)
        self.assertEqual(link.email_enviado_para, "ana@example.com")

    def test_sem_email_do_responsavel_nao_envia(self):
        Responsavel.objects.filter(pk=self.resp.pk).update(email="")
        c = self.mensalidade()
        r = self.client.post(reverse("cobranca_enviar_link", args=[c.pk]), follow=True)
        self.assertContains(r, "não tem responsável com e-mail")
        self.assertEqual(len(mail.outbox), 0)

    def test_lote_envia_uma_vez_e_conta_quem_ficou_sem_email(self):
        outro = Aluno.objects.create(nome="Maria Souza", data_nascimento=HOJE.replace(year=HOJE.year - 4))
        Responsavel.objects.create(aluno=outro, nome="Paulo", parentesco="pai", telefone="3", responsavel_financeiro=True)
        mat2 = self.mat.__class__.objects.create(aluno=outro, ano_letivo=self.ano, turma=self.turma,
                                                 data_matricula=self.mat.data_matricula, taxa_matricula=D("0"),
                                                 mensalidade=D("600"), dia_vencimento=10)
        venc = HOJE.replace(day=1) + timedelta(days=27)
        self.mensalidade(dias=(venc - HOJE).days)
        Cobranca.objects.create(matricula=mat2, tipo="mensalidade", descricao="Mensalidade", vencimento=venc, valor=D("600"))
        url = reverse("mensalidades_enviar_links")
        with mock.patch.object(mercadopago, "_requisitar", side_effect=mercadopago.ErroApi(500, "x")):
            r = self.client.post(url, {"mes": f"{venc:%Y-%m}"}, follow=True)
            self.assertContains(r, "1 e-mail(s) enviado(s)")
            self.assertContains(r, "1 sem e-mail de responsável: Maria Souza")
            r2 = self.client.post(url, {"mes": f"{venc:%Y-%m}"}, follow=True)
        self.assertContains(r2, "1 já tinham recebido")
        self.assertEqual(len(mail.outbox), 1)

    def test_comando_agendado_envia_as_que_vencem_em_breve(self):
        self.mensalidade(dias=3)
        longe = self.cobranca(dias_para_vencer=30, tipo="mensalidade", descricao="Mensalidade longe",
                              competencia=None)
        with mock.patch.object(mercadopago, "_requisitar", side_effect=mercadopago.ErroApi(500, "x")):
            call_command("enviar_links_mensalidades", "--dias", "5")
            call_command("enviar_links_mensalidades", "--dias", "5")
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("https://margaretschool.com.br/pagar/", mail.outbox[0].body)
        self.assertFalse(longe.links_pagamento.exists())

    def test_pagina_da_cobranca_mostra_o_link(self):
        c = self.mensalidade()
        self.gerar(c, lambda *a, **k: (_ for _ in ()).throw(mercadopago.ErroApi(500, "x")))
        r = self.client.get(reverse("cobranca_detail", args=[c.pk]))
        self.assertContains(r, "/pagar/")
        self.assertContains(r, "Atualizar link")
