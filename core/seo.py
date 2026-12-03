"""Domínio próprio e buscadores: endereço oficial, robots.txt, sitemap.xml e bloqueio de páginas privadas."""
from django.conf import settings
from django.http import HttpResponse, HttpResponsePermanentRedirect
from django.urls import reverse

# Só estas páginas são feitas para aparecer no Google. Todo o resto recebe "noindex".
PAGINAS_PUBLICAS = ("/", "/matricula/", "/avisos/", "/galeria/", "/calendario/")


class DominioOficialMiddleware:
    """Com DJANGO_CANONICAL_HOST=margaretschool.com.br, quem entra por www. é levado ao endereço sem www (301)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        oficial = settings.CANONICAL_HOST
        if oficial:
            host = request.get_host().split(":")[0].lower()
            if host == f"www.{oficial}":
                return HttpResponsePermanentRedirect(f"https://{oficial}{request.get_full_path()}")
        resposta = self.get_response(request)
        caminho = request.path
        if not (caminho in PAGINAS_PUBLICAS or caminho.startswith("/galeria/")) or caminho.startswith("/galeria/foto/"):
            resposta.setdefault("X-Robots-Tag", "noindex, nofollow")
        return resposta


def robots_txt(request):
    base = request.build_absolute_uri("/")[:-1]
    linhas = ["User-agent: *", "Allow: /$", "Allow: /matricula/", "Allow: /avisos/", "Allow: /galeria/", "Allow: /calendario/"]
    for prefixo in ("/admin/", "/administracao/", "/alunos/", "/matriculas/", "/financeiro/", "/documentos/",
                    "/frequencia/", "/divulgacao/", "/pre-matricula/", "/pre-matriculas/", "/webhooks/", "/senha/", "/entrar/",
                    "/painel/", "/ajuda/", "/media/"):
        linhas.append(f"Disallow: {prefixo}")
    linhas += ["", f"Sitemap: {base}{reverse('sitemap')}"]
    return HttpResponse("\n".join(linhas) + "\n", content_type="text/plain; charset=utf-8")


def sitemap_xml(request):
    urls = "".join(f"<url><loc>{request.build_absolute_uri(p)}</loc></url>" for p in PAGINAS_PUBLICAS)
    xml = f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>'
    return HttpResponse(xml, content_type="application/xml; charset=utf-8")
