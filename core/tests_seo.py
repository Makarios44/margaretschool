import json
import re

from django.test import TestCase, override_settings
from django.urls import reverse


class SeoETestDominioTests(TestCase):
    def test_robots_bloqueia_areas_privadas_e_aponta_o_sitemap(self):
        r = self.client.get("/robots.txt")
        self.assertEqual(r["Content-Type"].split(";")[0], "text/plain")
        for linha in ("Disallow: /painel/", "Disallow: /pre-matricula/", "Disallow: /senha/", "Disallow: /media/", "Sitemap: http://testserver/sitemap.xml"):
            self.assertContains(r, linha)

    def test_sitemap_so_tem_paginas_publicas(self):
        r = self.client.get("/sitemap.xml")
        self.assertContains(r, "<loc>http://testserver/</loc>")
        self.assertContains(r, "/galeria/")
        self.assertNotContains(r, "painel")
        self.assertNotContains(r, "entrar")

    def test_noindex_nas_paginas_privadas(self):
        self.assertEqual(self.client.get(reverse("login"))["X-Robots-Tag"], "noindex, nofollow")
        self.assertEqual(self.client.get("/senha/esqueci/")["X-Robots-Tag"], "noindex, nofollow")
        self.assertNotIn("X-Robots-Tag", self.client.get("/"))
        self.assertNotIn("X-Robots-Tag", self.client.get("/galeria/"))

    @override_settings(CANONICAL_HOST="margaretschool.com.br", ALLOWED_HOSTS=["margaretschool.com.br", "www.margaretschool.com.br"])
    def test_www_vai_para_o_endereco_oficial(self):
        r = self.client.get("/galeria/?x=1", HTTP_HOST="www.margaretschool.com.br")
        self.assertEqual(r.status_code, 301)
        self.assertEqual(r["Location"], "https://margaretschool.com.br/galeria/?x=1")
        self.assertEqual(self.client.get("/", HTTP_HOST="margaretschool.com.br").status_code, 200)

    def test_home_tem_metadados_e_dados_estruturados(self):
        r = self.client.get("/")
        self.assertContains(r, '<meta name="description"')
        self.assertContains(r, 'rel="canonical" href="http://testserver/"')
        self.assertContains(r, 'property="og:image"')
        bruto = re.search(r'<script type="application/ld\+json">(.*?)</script>', r.content.decode(), re.S).group(1)
        dados = json.loads(bruto)
        self.assertEqual(dados["@type"], "School")
        self.assertEqual(dados["name"], "Margaret School")


class EnderecoDaRailwayTests(TestCase):
    def test_dominio_da_railway_e_sempre_aceito(self):
        import os
        import subprocess
        import sys

        codigo = (
            "import os;os.environ['DJANGO_SETTINGS_MODULE']='config.settings';"
            "from django.conf import settings;"
            "print(settings.ALLOWED_HOSTS, settings.CSRF_TRUSTED_ORIGINS)"
        )
        env = {**os.environ, "RAILWAY_PUBLIC_DOMAIN": "app-x.up.railway.app",
               "DJANGO_ALLOWED_HOSTS": "margaretschool.com.br", "DJANGO_CSRF_TRUSTED_ORIGINS": "https://margaretschool.com.br"}
        saida = subprocess.run([sys.executable, "-c", codigo], env=env, capture_output=True, text=True, check=True).stdout
        self.assertIn("app-x.up.railway.app", saida)
        self.assertIn("https://app-x.up.railway.app", saida)
        self.assertIn("margaretschool.com.br", saida)
