import io

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from alunos.forms import AlunoForm

User = get_user_model()


class LoginLimiteTests(TestCase):
    def setUp(self):
        cache.clear()
        User.objects.create_user("ana", "a@x.com", "SenhaCerta#123", is_staff=True)

    def tentar(self, senha):
        return self.client.post(reverse("login"), {"username": "ana", "password": senha})

    def test_bloqueia_depois_de_5_erros_mesmo_com_senha_certa(self):
        for _ in range(5):
            self.assertEqual(self.tentar("errada").status_code, 200)
        r = self.tentar("SenhaCerta#123")
        self.assertEqual(r.status_code, 429)
        self.assertContains(r, "Muitas tentativas", status_code=429)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_login_certo_zera_contador(self):
        for _ in range(4):
            self.tentar("errada")
        self.assertEqual(self.tentar("SenhaCerta#123").status_code, 302)
        self.client.logout()
        for _ in range(4):
            self.tentar("errada")
        self.assertEqual(self.tentar("SenhaCerta#123").status_code, 302)


class AdminDjangoTests(TestCase):
    def test_login_do_admin_vai_para_a_tela_da_escola(self):
        r = self.client.get("/admin/login/?next=/admin/")
        self.assertRedirects(r, reverse("login") + "?next=/admin/", fetch_redirect_response=False)

    def test_secretaria_nao_entra_no_admin(self):
        self.client.force_login(User.objects.create_user("sec", password="x", is_staff=True))
        self.assertEqual(self.client.get("/admin/").status_code, 302)

    def test_superusuario_entra(self):
        self.client.force_login(User.objects.create_superuser("adm", password="x"))
        self.assertEqual(self.client.get("/admin/").status_code, 200)


class CabecalhosTests(TestCase):
    @override_settings(DEBUG=False)
    def test_csp_e_permissions_policy(self):
        r = self.client.get(reverse("login"), secure=True)
        csp = r["Content-Security-Policy"]
        for parte in ("frame-ancestors 'none'", "object-src 'none'", "base-uri 'self'", "form-action 'self'"):
            self.assertIn(parte, csp)
        self.assertIn("geolocation=()", r["Permissions-Policy"])


class FotoAlunoTests(TestCase):
    def test_remove_gps_e_recusa_arquivo_que_nao_e_imagem(self):
        img = Image.new("RGB", (2000, 1500), "red")
        exif = Image.Exif()
        exif[0x8825] = {1: "S", 2: (5.0, 0.0, 0.0)}  # bloco GPS
        buf = io.BytesIO()
        img.save(buf, "JPEG", exif=exif)
        base = {"nome": "Teo", "data_nascimento": "2020-01-01", "sexo": "M"}
        form = AlunoForm(base, {"foto": SimpleUploadedFile("f.jpg", buf.getvalue(), "image/jpeg")})
        form.is_valid()
        foto = form.cleaned_data.get("foto")
        self.assertTrue(foto)
        saida = Image.open(foto)
        self.assertLessEqual(max(saida.size), 800)
        self.assertFalse(saida.getexif().get(0x8825))
        ruim = AlunoForm(base, {"foto": SimpleUploadedFile("x.jpg", b"<html>nao sou imagem</html>", "image/jpeg")})
        self.assertFalse(ruim.is_valid())


class CacheIndisponivelTests(TestCase):
    """Se a tabela do cache faltar em produção, o login e o pedido de senha não podem dar erro 500."""

    def test_login_funciona_sem_cache(self):
        from unittest import mock

        User.objects.create_user("ana", "a@x.com", "SenhaCerta#123", is_staff=True)
        with mock.patch("django.core.cache.cache.get", side_effect=Exception("sem tabela")), \
                mock.patch("django.core.cache.cache.add", side_effect=Exception("sem tabela")), \
                mock.patch("django.core.cache.cache.delete", side_effect=Exception("sem tabela")):
            errada = self.client.post(reverse("login"), {"username": "ana", "password": "x"})
            certa = self.client.post(reverse("login"), {"username": "ana", "password": "SenhaCerta#123"})
        self.assertEqual(errada.status_code, 200)
        self.assertEqual(certa.status_code, 302)

    def test_migracao_cria_a_tabela_do_cache(self):
        from django.db import connection

        self.assertIn("cache_tabela", connection.introspection.table_names())
