import hashlib
import hmac
import json
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from administracao.models import ConfiguracaoEscola
from alunos.models import Aluno
from matriculas.models import AnoLetivo, Matricula, Turma
from pre_matriculas import mercadopago
from pre_matriculas.models import LinkPreMatricula, SolicitacaoPreMatricula
from pre_matriculas.tests_mercadopago import COPIA, MP, ORDER, falso_mp
from pre_matriculas.tests_vagas_taxa import dados

from .models import Cobranca, Despesa, CategoriaDespesa, LinkPagamento

SEGREDO = MP["MERCADOPAGO_WEBHOOK_SECRET"]
ORDER_LINK = "ORD01LINKDOPEDIDO000000000"


def falso_link(metodo, caminho, **kw):
    if caminho == "/v1/orders" and kw["json"]["external_reference"].startswith("LP-"):
        if "config" in kw["json"]:
            return {"id": "ORD01CARTAODOPEDIDO00000", "status": "created", "checkout_url": "https://mp.example/checkout"}
        return {"id": ORDER_LINK, "status": "action_required", "transactions": {"payments": [{"payment_method": {
            "id": "pix", "qr_code": COPIA, "ticket_url": "https://mp.example/t"}}]}}
    return falso_mp(metodo, caminho, **kw)


@override_settings(**MP)
class LinkDePreMatriculaTests(TestCase):
    def setUp(self):
        self.ano = AnoLetivo.objects.create(ano=2027, atual=True)
        self.turma = Turma.objects.create(nome="Jardim I", ano_letivo=self.ano, turno="manha", vagas=3)
        ConfiguracaoEscola.objects.create(taxa_matricula_online=Decimal("150"))
        self.staff = get_user_model().objects.create_user("sec", password="x", is_staff=True)
        link = LinkPreMatricula.objects.create(ano_letivo=self.ano, origem="site")
        self.client.post(reverse("pre_matricula_publica", args=[link.token]), dados(self.turma))
        self.s = SolicitacaoPreMatricula.objects.get()
        self.url = reverse("pre_matricula_analisar", args=[self.s.pk])
        self.client.force_login(self.staff)
        with mock.patch.object(mercadopago, "_requisitar", side_effect=falso_link):
            self.client.post(self.url, {"acao": "aceitar"})

    def acao(self, nome):
        with mock.patch.object(mercadopago, "_requisitar", side_effect=falso_link):
            return self.client.post(self.url, {"acao": nome}, follow=True)

    def pagar_link(self, order=ORDER_LINK, valor="150.00"):
        link = LinkPagamento.objects.get(solicitacao=self.s)
        ts = "1704908010"
        v1 = hmac.new(SEGREDO.encode(), f"id:{order.lower()};request-id:r;ts:{ts};".encode(), hashlib.sha256).hexdigest()

        def api(metodo, caminho, **kw):
            return {"id": order, "status": "processed", "total_paid_amount": valor, "external_reference": link.referencia}
        c = Client = self.client_class()
        with mock.patch.object(mercadopago, "_requisitar", side_effect=api):
            return c.post(f"/webhooks/mercadopago/?data.id={order}&type=order",
                          json.dumps({"type": "order", "action": "order.processed", "data": {"id": order}}),
                          content_type="application/json", HTTP_X_SIGNATURE=f"ts={ts},v1={v1}", HTTP_X_REQUEST_ID="r")

    def test_gera_link_com_dados_do_pedido(self):
        r = self.acao("gerar_link_pagamento")
        link = LinkPagamento.objects.get(solicitacao=self.s)
        self.assertEqual((link.valor, link.pagador_nome, link.aceita_cartao), (self.s.taxa_valor, self.s.nome_responsavel, True))
        self.assertContains(r, reverse("link_pagamento_publico", args=[link.token]))
        self.acao("gerar_link_pagamento")  # não duplica
        self.assertEqual(LinkPagamento.objects.filter(solicitacao=self.s).count(), 1)

    def test_envia_link_por_email(self):
        mail.outbox.clear()
        self.acao("enviar_link_pagamento")
        self.assertTrue(any("taxa de matrícula" in m.subject and m.to == [self.s.email] for m in mail.outbox))

    def test_pagamento_do_link_marca_o_pedido_como_pago(self):
        self.acao("gerar_link_pagamento")
        self.assertEqual(self.pagar_link().status_code, 200)
        self.s.refresh_from_db()
        self.assertEqual((self.s.pagamento_status, self.s.pagamento_forma), ("pago", "mercadopago-pix"))
        self.assertIsNotNone(self.s.pago_em)

    def test_aprovar_pedido_pago_cria_cobranca_paga_com_quem_pagou(self):
        self.acao("gerar_link_pagamento")
        self.pagar_link()
        corpo = {"turma": self.turma.pk, "mensalidade": "600", "taxa_matricula": "0", "dia_vencimento": "10", "tipo": "nova"}
        self.client.post(self.url, corpo)
        c = Cobranca.objects.get(tipo=Cobranca.Tipo.TAXA_MATRICULA)
        self.assertTrue(c.paga)
        self.assertEqual((c.valor_pago, c.forma_pagamento, c.pagador_nome), (self.s.taxa_valor, "pix", self.s.nome_responsavel))
        self.assertIn(self.s.protocolo, c.pagamento_detalhe)
        self.assertTrue(Matricula.objects.get().taxa_paga)
        recibo = self.client.get(reverse("cobranca_recibo", args=[c.pk]))
        self.assertContains(recibo, self.s.nome_responsavel)

    def test_nota_fiscal_e_comprovante_por_email(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.acao("gerar_link_pagamento")
        self.pagar_link()
        self.client.post(self.url, {"turma": self.turma.pk, "mensalidade": "600", "taxa_matricula": "0",
                                    "dia_vencimento": "10", "tipo": "nova"})
        c = Cobranca.objects.get(tipo=Cobranca.Tipo.TAXA_MATRICULA)
        arq = SimpleUploadedFile("nf.pdf", b"%PDF-1.4 teste", content_type="application/pdf")
        with override_settings(MEDIA_ROOT="/tmp/media-teste"):
            self.client.post(reverse("cobranca_nota_fiscal", args=[c.pk]), {"nota_fiscal": arq})
            c.refresh_from_db()
            self.assertTrue(c.nota_fiscal)
            mail.outbox.clear()
            self.client.post(reverse("cobranca_enviar_comprovante", args=[c.pk]))
        enviados = [m for m in mail.outbox if "Comprovante" in m.subject]
        self.assertEqual(len(enviados), 1)
        self.assertEqual(len(enviados[0].attachments), 1)

    def test_zerar_financeiro_so_superusuario_e_exige_frase(self):
        cat = CategoriaDespesa.objects.create(nome="Luz")
        Despesa.objects.create(descricao="Conta", categoria=cat, valor=Decimal("10"), data="2026-01-01")
        self.acao("gerar_link_pagamento")
        url = reverse("financeiro_zerar")
        self.assertEqual(self.client.get(url).status_code, 403)
        root = get_user_model().objects.create_superuser("root", "r@example.com", "x")
        self.client.force_login(root)
        self.assertContains(self.client.get(url), "ZERAR FINANCEIRO")
        self.client.post(url, {"confirmacao": "zerar"})
        self.assertTrue(Despesa.objects.exists())
        self.client.post(url, {"confirmacao": "ZERAR FINANCEIRO"})
        self.assertFalse(Despesa.objects.exists() or LinkPagamento.objects.exists() or Cobranca.objects.exists())
        self.assertTrue(CategoriaDespesa.objects.exists())
        self.assertTrue(SolicitacaoPreMatricula.objects.exists())


@override_settings(**MP)
class ReservaDeVagaTests(LinkDePreMatriculaTests):
    """Link avulso criado na tela de links e vinculado a um pedido (reserva da vaga)."""

    def criar(self, **extra):
        dados_ = {"solicitacao": self.s.pk, "descricao": "", "valor": "", "pagador_nome": "", "pagador_email": "",
                  "max_parcelas": "1", "juros_parcelas_por": "familia", "parcelas_sem_juros": "1", **extra}
        with mock.patch.object(mercadopago, "_requisitar", side_effect=falso_link):
            return self.client.post(reverse("link_pagamento_list"), dados_)

    def test_link_avulso_vinculado_usa_dados_do_pedido(self):
        self.criar()
        link = LinkPagamento.objects.get()
        self.assertEqual((link.solicitacao, link.valor, link.pagador_nome), (self.s, self.s.taxa_valor, self.s.nome_responsavel))
        self.assertIn("Reserva de vaga", link.descricao)
        self.assertContains(self.client.get(reverse("link_pagamento_list")), self.s.protocolo)

    def test_reserva_com_valor_proprio_entra_no_financeiro_com_a_descricao(self):
        self.criar(valor="80.00", descricao="Reserva da vaga — sinal")
        self.pagar_link(valor="80.00")
        self.s.refresh_from_db()
        self.assertEqual((self.s.pagamento_status, self.s.taxa_valor), ("pago", Decimal("80.00")))
        self.client.post(self.url, {"turma": self.turma.pk, "mensalidade": "600", "taxa_matricula": "0",
                                    "dia_vencimento": "10", "tipo": "nova"})
        c = Cobranca.objects.get(tipo=Cobranca.Tipo.TAXA_MATRICULA)
        self.assertEqual((c.valor_pago, c.descricao, c.pagador_nome), (Decimal("80.00"), "Reserva da vaga — sinal", self.s.nome_responsavel))

    def test_novo_link_do_pedido_cancela_o_anterior(self):
        self.criar(valor="80.00")
        self.criar(valor="90.00")
        self.assertEqual(LinkPagamento.objects.filter(status="aberto").count(), 1)

    def test_pedido_rejeitado_ou_pago_nao_aparece_na_lista(self):
        self.s.status = "rejeitada"
        self.s.save(update_fields=["status"])
        self.assertNotContains(self.client.get(reverse("link_pagamento_list")), self.s.protocolo)


@override_settings(**MP)
class PreMatriculaDaReservaPagaTests(TestCase):
    """Reserva de vaga paga num link avulso → pré-matrícula enviada ao pai → tudo ligado ao mesmo pagamento."""

    def setUp(self):
        self.ano = AnoLetivo.objects.create(ano=2027, atual=True)
        self.turma = Turma.objects.create(nome="Jardim I", ano_letivo=self.ano, turno="manha", vagas=3)
        self.staff = get_user_model().objects.create_user("sec", password="x", is_staff=True)
        self.pago = LinkPagamento.objects.create(
            descricao="Taxa de reserva de vaga", valor=Decimal("280.00"), pagador_nome="Alexandre", pagador_email="alex@example.com",
            status="pago", pago_em="2026-12-23T14:29:00-03:00", valor_pago=Decimal("280.00"), pago_forma="PIX")
        self.client.force_login(self.staff)
        mail.outbox.clear()

    def gerar(self, **corpo):
        return self.client.post(reverse("link_pagamento_pre_matricula", args=[self.pago.pk]), corpo, follow=True)

    def test_gera_link_e_envia_email_ao_pai(self):
        r = self.gerar()
        self.pago.refresh_from_db()
        pre = self.pago.link_pre_matricula
        self.assertEqual((pre.valor_taxa, pre.ano_letivo), (Decimal("0.00"), self.ano))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["alex@example.com"])
        self.assertIn(pre.token, mail.outbox[0].body)
        self.assertContains(r, "Copiar link da pré-matrícula")
        self.gerar()  # não duplica
        self.assertEqual(len(mail.outbox), 1)

    def test_nao_gera_para_link_nao_pago(self):
        LinkPagamento.objects.filter(pk=self.pago.pk).update(status="aberto")
        self.gerar()
        self.pago.refresh_from_db()
        self.assertIsNone(self.pago.link_pre_matricula)
        self.assertEqual(len(mail.outbox), 0)

    def test_familia_preenche_e_a_reserva_paga_acompanha_o_pedido_ate_o_financeiro(self):
        self.gerar()
        self.pago.refresh_from_db()
        self.client.logout()
        pagina = self.client.get(reverse("pre_matricula_publica", args=[self.pago.link_pre_matricula.token]))
        self.assertContains(pagina, "Recebemos o pagamento da reserva")
        self.client.post(reverse("pre_matricula_publica", args=[self.pago.link_pre_matricula.token]), dados(self.turma))
        s = SolicitacaoPreMatricula.objects.get()
        self.assertEqual((s.pagamento_status, s.taxa_valor, s.pagamento_forma), ("pago", Decimal("280.00"), "mercadopago-pix"))
        self.pago.refresh_from_db()
        self.assertEqual(self.pago.solicitacao, s)
        self.client.force_login(self.staff)
        r = self.client.get(reverse("pre_matricula_analisar", args=[s.pk]))
        self.assertNotContains(r, "enviar link de pagamento")
        self.client.post(reverse("pre_matricula_analisar", args=[s.pk]), {
            "turma": self.turma.pk, "mensalidade": "600", "taxa_matricula": "0", "dia_vencimento": "10", "tipo": "nova"})
        c = Cobranca.objects.get(tipo=Cobranca.Tipo.TAXA_MATRICULA)
        self.assertEqual((c.valor_pago, c.pagador_nome, c.descricao), (Decimal("280.00"), s.nome_responsavel, "Taxa de reserva de vaga"))
        self.assertTrue(c.paga)
