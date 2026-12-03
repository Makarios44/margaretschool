from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from matriculas.models import AnoLetivo, Turma

from .models import LinkPreMatricula, SolicitacaoPreMatricula
from .validadores import cpf_valido, formatar_telefone

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError

LOCMEM = {"EMAIL_BACKEND": "django.core.mail.backends.locmem.EmailBackend"}


class ValidadoresTests(TestCase):
    def test_cpf(self):
        self.assertTrue(cpf_valido("529.982.247-25"))
        self.assertTrue(cpf_valido("52998224725"))
        for ruim in ("111.111.111-11", "529.982.247-24", "123", "", "abcdefghijk"):
            self.assertFalse(cpf_valido(ruim), ruim)

    def test_telefone(self):
        self.assertEqual(formatar_telefone("84999990000"), "(84) 99999-0000")
        self.assertEqual(formatar_telefone("+55 (84) 99999-0000"), "(84) 99999-0000")
        self.assertEqual(formatar_telefone("8433334444"), "(84) 3333-4444")
        for ruim in ("999990000", "0899999000", "84 89999-0000", "12"):
            with self.assertRaises(ValidationError):
                formatar_telefone(ruim)


@override_settings(**LOCMEM)
class FormularioEssencialTests(TestCase):
    def setUp(self):
        self.ano = AnoLetivo.objects.create(ano=2027, atual=True)
        self.turma = Turma.objects.create(nome="Jardim I", ano_letivo=self.ano, turno="manha", vagas=3)
        staff = get_user_model().objects.create_user("sec", password="x", is_staff=True)
        self.link = LinkPreMatricula.objects.create(ano_letivo=self.ano, criado_por=staff)
        self.url = reverse("pre_matricula_publica", args=[self.link.token])

    def dados(self, **kw):
        d = {
            "nome_crianca": "Helena  Costa", "data_nascimento": "2023-04-10", "sexo": "F",
            "endereco": "Rua A, 1", "bairro": "Centro", "cidade": "Pipa", "tem_cuidados": "nao",
            "nome_responsavel": "Paula Costa", "parentesco": "mae", "cpf_responsavel": "52998224725",
            "telefone": "84999990000", "email": "paula@example.com",
            "responsavel_legal": "on", "responsavel_financeiro": "on",
            "contato_emergencia_nome": "Rita Souza", "contato_emergencia_parentesco": "tia",
            "contato_emergencia_telefone": "84988880000", "turma_desejada": self.turma.pk, "confirmar_dados": "on",
        }
        d.update(kw)
        return d

    def test_pagina_traz_o_passo_a_passo(self):
        r = self.client.get(self.url)
        for trecho in ("1. A criança", "2. Responsável", "3. Endereço e saúde", "4. Contato de emergência", "5. Revise e envie",
                       'data-mascara="cpf"', 'inputmode="tel"', "matricula.js"):
            self.assertContains(r, trecho)

    def test_envio_correto_normaliza_e_gera_protocolo(self):
        r = self.client.post(self.url, self.dados())
        self.assertContains(r, "Matrícula enviada")
        s = SolicitacaoPreMatricula.objects.get()
        self.assertEqual((s.nome_crianca, s.cpf_responsavel, s.telefone), ("Helena Costa", "529.982.247-25", "(84) 99999-0000"))
        self.assertEqual(s.contato_emergencia_telefone, "(84) 98888-0000")
        self.assertEqual(s.protocolo, f"MS2027-{s.pk:05d}")
        self.assertContains(r, s.protocolo)

    def test_confirmacao_por_email_para_a_familia(self):
        self.client.post(self.url, self.dados())
        para_familia = [m for m in mail.outbox if m.to == ["paula@example.com"]]
        self.assertEqual(len(para_familia), 1)
        self.assertIn("MS2027-", para_familia[0].body)
        self.assertIn("não significa que a vaga", para_familia[0].body)

    def test_campos_essenciais_obrigatorios(self):
        for campo in ("cpf_responsavel", "email", "endereco", "cidade", "telefone", "tem_cuidados",
                      "contato_emergencia_nome", "contato_emergencia_telefone", "nome_responsavel", "confirmar_dados"):
            d = self.dados()
            d.pop(campo)
            r = self.client.post(self.url, d)
            self.assertEqual(r.status_code, 200, campo)
            self.assertFalse(SolicitacaoPreMatricula.objects.exists(), campo)

    def test_validacoes_de_conteudo(self):
        casos = {
            "cpf_responsavel": "111.111.111-11", "telefone": "123", "contato_emergencia_telefone": "999",
            "nome_crianca": "Helena", "nome_responsavel": "Paula", "data_nascimento": "1990-01-01",
        }
        for campo, valor in casos.items():
            r = self.client.post(self.url, self.dados(**{campo: valor}))
            self.assertEqual(r.status_code, 200, campo)
            self.assertIn(campo, r.context["form"].errors, campo)

    def test_cuidado_especial_exige_detalhe(self):
        r = self.client.post(self.url, self.dados(tem_cuidados="sim"))
        self.assertIn("alergias", r.context["form"].errors)
        r = self.client.post(self.url, self.dados(tem_cuidados="sim", alergias="Lactose"))
        self.assertContains(r, "Matrícula enviada")
        self.assertEqual(SolicitacaoPreMatricula.objects.get().alergias, "Lactose")

    def test_sem_cuidado_limpa_texto_antigo(self):
        self.client.post(self.url, self.dados(tem_cuidados="nao", alergias="sobrou do rascunho"))
        self.assertEqual(SolicitacaoPreMatricula.objects.get().alergias, "")

    def test_erros_nao_perdem_o_que_foi_digitado(self):
        r = self.client.post(self.url, self.dados(cpf_responsavel="111.111.111-11"))
        self.assertContains(r, "CPF inválido")
        self.assertContains(r, "Paula Costa")
        self.assertContains(r, "Falta pouco")
