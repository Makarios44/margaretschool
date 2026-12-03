from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

User = get_user_model()


class LoginSemCaixaTests(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("Makarios", password="Senha-forte-123", is_staff=True)

    def entrar(self, usuario, senha="Senha-forte-123"):
        self.client.logout()
        return self.client.post(reverse("login"), {"username": usuario, "password": senha})

    def test_qualquer_caixa_entra(self):
        for nome in ("Makarios", "makarios", "MAKARIOS", " mAkArIoS "):
            r = self.entrar(nome)
            self.assertEqual(r.status_code, 302, nome)
            self.assertEqual(int(self.client.session["_auth_user_id"]), self.u.pk)

    def test_senha_continua_diferenciando_caixa(self):
        self.assertEqual(self.entrar("makarios", "senha-forte-123").status_code, 200)

    def test_cadastro_recusa_nome_que_so_difere_na_caixa(self):
        from administracao.forms import UsuarioForm
        form = UsuarioForm({"username": "MAKARIOS", "first_name": "A", "last_name": "B", "email": "a@x.com",
                            "perfil": "secretaria"})
        self.assertIn("username", form.errors)

    def test_bloqueio_vale_para_qualquer_caixa(self):
        for nome in ("makarios", "MAKARIOS", "Makarios", "makarios", "MaKaRiOs"):
            self.entrar(nome, "errada")
        self.assertEqual(self.entrar("Makarios").status_code, 429)


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class CaixaDaDirecaoTests(TestCase):
    def test_enderecos(self):
        from core.emails import enderecos_da_direcao
        self.assertEqual(enderecos_da_direcao(), ["direcao@margaretschool.com.br"])
