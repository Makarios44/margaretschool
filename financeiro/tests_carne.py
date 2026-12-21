import json
from datetime import timedelta
from decimal import Decimal as D
from unittest import mock

from django.core import mail
from django.test import override_settings
from django.urls import reverse

from . import asaas
from .models import Cobranca
from .tests import CFG, HOJE, Base

CONF = {"ASAAS_API_KEY": "$aact_hmlg_teste", "ASAAS_WEBHOOK_TOKEN": "tok-asaas", "ASAAS_SANDBOX": None,
        "EMAIL_BACKEND": "django.core.mail.backends.locmem.EmailBackend", "EMAIL_EM_SEGUNDO_PLANO": False,
        "EMAIL_DIRECAO": "direcao@example.com"}


def meses_seguidos(n):
    """Datas de vencimento no dia 10, a partir do próximo mês."""
    ano, mes = HOJE.year, HOJE.month
    datas = []
    for i in range(1, n + 1):
        m = mes + i
        datas.append(HOJE.replace(year=ano + (m - 1) // 12, month=(m - 1) % 12 + 1, day=10))
    return datas


class FalsoAsaas:
    """Imita as chamadas do Asaas e guarda o que foi enviado."""
    def __init__(self, datas):
        self.datas, self.chamadas = datas, []

    def __call__(self, metodo, caminho, **kw):
        self.chamadas.append((metodo, caminho, kw.get("json")))
        if metodo == "GET" and caminho.startswith("/customers"):
            return {"data": []}
        if metodo == "POST" and caminho == "/customers":
            return {"id": "cus_1"}
        if metodo == "POST" and caminho == "/payments":
            return {"id": "pay_1", "installment": "inst_1", "installmentNumber": 1}
        if metodo == "GET" and caminho.startswith("/installments/inst_1/payments"):
            return {"data": [{"id": f"pay_{i + 1}", "dueDate": d.isoformat(), "bankSlipUrl": f"https://asaas/b/{i + 1}"}
                             for i, d in reversed(list(enumerate(self.datas)))]}
        if metodo == "DELETE":
            return {"deleted": True}
        raise AssertionError((metodo, caminho))


@override_settings(FINANCEIRO=CFG, **CONF)
class CarneTests(Base):
    def setUp(self):
        super().setUp()
        self.resp = self.aluno.responsaveis.get()
        self.resp.cpf, self.resp.email = "123.456.789-09", "ana@example.com"
        self.resp.save()
        self.datas = meses_seguidos(3)
        self.cobs = [self.cobranca(tipo="mensalidade", descricao=f"Mensalidade {d:%m/%Y}", vencimento=d) for d in self.datas]

    def gerar(self, falso=None):
        falso = falso or FalsoAsaas(self.datas)
        with mock.patch.object(asaas, "_requisitar", side_effect=falso):
            r = self.client.post(reverse("carne_gerar", args=[self.mat.pk]), follow=True)
        return r, falso

    def test_gera_carne_e_liga_cada_boleto_a_sua_mensalidade(self):
        r, falso = self.gerar()
        self.assertContains(r, "Carnê gerado com 3 boleto(s)")
        corpo = next(c[2] for c in falso.chamadas if c[:2] == ("POST", "/payments"))
        self.assertEqual((corpo["billingType"], corpo["installmentCount"], corpo["installmentValue"], corpo["dueDate"]),
                         ("BOLETO", 3, 600.0, self.datas[0].isoformat()))
        self.assertEqual((corpo["fine"], corpo["interest"]), ({"value": 2.0}, {"value": 1.0}))
        self.assertEqual(corpo["customer"], "cus_1")
        for i, c in enumerate(self.cobs):
            c.refresh_from_db()
            self.assertEqual((c.asaas_pagamento_id, c.asaas_parcelamento_id, c.boleto_url),
                             (f"pay_{i + 1}", "inst_1", f"https://asaas/b/{i + 1}"))
        self.assertContains(self.client.get(reverse("matricula_detail", args=[self.mat.pk])), "Baixar carnê")

    def test_nao_gera_duas_vezes_as_mesmas_mensalidades(self):
        self.gerar()
        r, falso = self.gerar()
        self.assertContains(r, "Não há mensalidades em aberto")
        self.assertEqual(falso.chamadas, [])

    def test_exige_cpf_valores_iguais_e_meses_seguidos(self):
        self.resp.cpf = ""
        self.resp.save()
        self.assertContains(self.gerar()[0], "Cadastre o CPF")
        self.resp.cpf = "12345678909"
        self.resp.save()
        Cobranca.objects.filter(pk=self.cobs[1].pk).update(desconto=D("50"))
        self.assertContains(self.gerar()[0], "valores diferentes")
        Cobranca.objects.filter(pk=self.cobs[1].pk).update(desconto=0, vencimento=self.datas[1] + timedelta(days=60))
        self.assertContains(self.gerar()[0], "meses seguidos")

    def test_vencimentos_diferentes_no_asaas_nao_ligam_nada(self):
        falso = FalsoAsaas([d + timedelta(days=1) for d in self.datas])
        r, _ = self.gerar(falso)
        self.assertContains(r, "Não foi possível gerar o carnê")
        self.assertFalse(Cobranca.objects.exclude(asaas_pagamento_id="").exists())

    def test_baixa_o_pdf_so_de_carne_da_escola(self):
        self.gerar()
        resp = mock.Mock(status_code=200, content=b"%PDF-1.4 carne")
        with mock.patch.object(asaas.requests, "get", return_value=resp) as g:
            r = self.client.get(reverse("carne_pdf", args=["inst_1"]))
        self.assertEqual((r.status_code, r["Content-Type"], r.content), (200, "application/pdf", b"%PDF-1.4 carne"))
        self.assertTrue(g.call_args.args[0].endswith("/installments/inst_1/paymentBook"))
        self.assertEqual(g.call_args.kwargs["headers"]["accept"], "application/pdf")
        self.assertEqual(self.client.get(reverse("carne_pdf", args=["inst_de_outro"])).status_code, 404)

    def webhook(self, pagamento_id="pay_1", evento="PAYMENT_RECEIVED", token="tok-asaas", status="RECEIVED"):
        def api(metodo, caminho, **kw):
            assert (metodo, caminho) == ("GET", f"/payments/{pagamento_id}")
            return {"id": pagamento_id, "status": status, "paymentDate": HOJE.isoformat()}
        with mock.patch.object(asaas, "_requisitar", side_effect=api):
            return self.client.post(reverse("asaas_webhook"), json.dumps({"event": evento, "payment": {"id": pagamento_id}}),
                                    content_type="application/json", HTTP_ASAAS_ACCESS_TOKEN=token)

    def test_webhook_da_baixa_por_boleto(self):
        self.gerar()
        self.client.logout()
        self.assertEqual(self.webhook(token="errado").status_code, 403)
        self.assertEqual(self.webhook(status="PENDING").content, b"ignorado")
        self.assertEqual(self.webhook(evento="PAYMENT_CREATED").content, b"ignorado")
        self.assertEqual(self.webhook().content, b"ok")
        c = Cobranca.objects.get(asaas_pagamento_id="pay_1")
        self.assertEqual((c.situacao, c.forma_pagamento, c.valor_pago, c.data_pagamento), ("paga", "boleto", D("600.00"), HOJE))
        self.assertEqual(self.webhook("pay_999").content, b"desconhecida")
        self.assertEqual(len(mail.outbox), 0)

    def test_pagar_por_outro_meio_cancela_o_boleto_no_asaas(self):
        self.gerar()
        c = Cobranca.objects.get(asaas_pagamento_id="pay_2")
        falso = FalsoAsaas(self.datas)
        with mock.patch.object(asaas, "_requisitar", side_effect=falso):
            c.registrar_pagamento(HOJE, "dinheiro")
            Cobranca.objects.get(asaas_pagamento_id="pay_3").cancelar()
        self.assertEqual([x[:2] for x in falso.chamadas], [("DELETE", "/payments/pay_2"), ("DELETE", "/payments/pay_3")])

    def test_boleto_pago_de_cobranca_ja_fechada_avisa_a_direcao(self):
        self.gerar()
        c = Cobranca.objects.get(asaas_pagamento_id="pay_1")
        with mock.patch.object(asaas, "_requisitar", side_effect=FalsoAsaas(self.datas)):
            c.registrar_pagamento(HOJE, "pix")
        self.client.logout()
        self.webhook()
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("já fechada", mail.outbox[0].subject)

    def test_sem_chave_o_botao_nao_aparece_e_gerar_avisa(self):
        with override_settings(ASAAS_API_KEY=""):
            self.assertNotContains(self.client.get(reverse("matricula_detail", args=[self.mat.pk])), "Gerar carnê")
            r = self.client.post(reverse("carne_gerar", args=[self.mat.pk]), follow=True)
        self.assertContains(r, "ASAAS_API_KEY")
