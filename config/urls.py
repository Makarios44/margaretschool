from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

from core.views import midia
from core.seo import robots_txt, sitemap_xml
from financeiro.asaas import webhook as asaas_webhook
from financeiro.views import link_pagamento_publico, link_pagamento_status
from pre_matriculas.mercadopago import webhook as mercadopago_webhook
from pre_matriculas.views import enviar_documentos, formulario_publico, matricula_online, pedido_publico

# O Django admin só aceita administradores, e o login dele passa pela tela de entrada da escola
# (que limita tentativas de senha).
admin.site.has_permission = lambda request: request.user.is_active and request.user.is_superuser

urlpatterns = [
    path("robots.txt", robots_txt, name="robots"),
    path("sitemap.xml", sitemap_xml, name="sitemap"),
    path("admin/login/", RedirectView.as_view(pattern_name="login", query_string=True)),
    path("admin/", admin.site.urls),
    path("alunos/", include("alunos.urls")),
    path("matriculas/", include("matriculas.urls")),
    path("financeiro/", include("financeiro.urls")),
    path("documentos/", include("documentos.urls")),
    path("frequencia/", include("frequencia.urls")),
    path("calendario/", include("calendario.urls")),
    path("administracao/", include("administracao.urls")),
    path("", include("divulgacao.urls")),
    path("pagar/<str:token>/", link_pagamento_publico, name="link_pagamento_publico"),
    path("pagar/<str:token>/status/", link_pagamento_status, name="link_pagamento_status"),
    path("webhooks/asaas/", asaas_webhook, name="asaas_webhook"),
    path("webhooks/mercadopago/", mercadopago_webhook, name="mercadopago_webhook"),
    path("matricula/", matricula_online, name="matricula_online"),
    path("pre-matricula/<str:token>/", formulario_publico, name="pre_matricula_publica"),
    path("pre-matricula/<str:token>/pedido/", pedido_publico, name="pre_matricula_pedido"),
    path("pre-matricula/<str:token>/documentos/", enviar_documentos, name="pre_matricula_documentos"),
    path("pre-matriculas/", include("pre_matriculas.urls")),
    path("media/<path:caminho>", midia, name="midia"),
    path("", include("core.urls")),
]
