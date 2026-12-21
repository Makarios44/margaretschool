"""Configurações do projeto Margaret School."""
import os
import sys
from decimal import Decimal
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def _lista(nome, padrao=""):
    return [v.strip() for v in os.environ.get(nome, padrao).split(",") if v.strip()]


def _sim(nome, padrao):
    return os.environ.get(nome, "1" if padrao else "0").strip().lower() in ("1", "true", "sim", "yes")


# Em hospedagem na nuvem o padrão é PRODUÇÃO (DEBUG desligado); só liga com DJANGO_DEBUG=1.
_NA_NUVEM = any(os.environ.get(v) for v in ("RAILWAY_ENVIRONMENT", "RAILWAY_PROJECT_ID", "RENDER", "DYNO", "FLY_APP_NAME"))
# Em produção, defina DJANGO_DEBUG=0, DJANGO_SECRET_KEY, DJANGO_ALLOWED_HOSTS e DATABASE_URL (veja .env.example).
DEBUG = _sim("DJANGO_DEBUG", not _NA_NUVEM)
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured("Defina DJANGO_SECRET_KEY em produção.")
    SECRET_KEY = "dev-only-troque-esta-chave-em-producao"
ALLOWED_HOSTS = _lista("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")
# Origens com esquema, ex.: https://margaretschool.com.br,https://www.margaretschool.com.br
CSRF_TRUSTED_ORIGINS = _lista("DJANGO_CSRF_TRUSTED_ORIGINS")
# Endereço oficial do site (sem www). Se definido, quem acessa por www.<endereço> é redirecionado para ele.
CANONICAL_HOST = os.environ.get("DJANGO_CANONICAL_HOST", "").strip().lower()
# O endereço que a própria Railway dá ao serviço sempre é aceito: assim, trocar as variáveis ao ligar o
# domínio próprio nunca tranca ninguém para fora (e o painel da Railway continua abrindo o site).
_dominio_railway = os.environ.get("RAILWAY_PUBLIC_DOMAIN", "").strip()
if _dominio_railway:
    if _dominio_railway not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(_dominio_railway)
    if f"https://{_dominio_railway}" not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(f"https://{_dominio_railway}")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "anymail",
    "core",
    "alunos",
    "matriculas",
    "financeiro",
    "documentos",
    "calendario",
    "pre_matriculas",
    "administracao",
    "divulgacao",
    "frequencia",
]

AUTHENTICATION_BACKENDS = ["core.auth_backends.LoginSemDistincaoDeCaixa"]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "core.seo.DominioOficialMiddleware",
    "core.seguranca.CabecalhosMiddleware",
    "administracao.middleware.ConfiguracaoMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "core.context_processors.escola",
                "core.context_processors.avisos_equipe",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# PostgreSQL via DATABASE_URL, ex.: postgres://usuario:senha@localhost:5432/margaret_school
# Sem DATABASE_URL (só em desenvolvimento) usa o SQLite local.
if os.environ.get("DATABASE_URL"):
    DATABASES = {"default": dj_database_url.config(
        conn_max_age=int(os.environ.get("DB_CONN_MAX_AGE", "60")),
        conn_health_checks=True,
        ssl_require=_sim("DB_SSL_REQUIRE", False),
    )}
elif DEBUG:
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db.sqlite3"}}
else:
    raise ImproperlyConfigured("Defina DATABASE_URL (PostgreSQL) em produção.")

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "pt-br"
TIME_ZONE = "America/Fortaleza"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
# Em produção os arquivos estáticos saem pelo WhiteNoise, comprimidos e com nome versionado
# (rode "python manage.py collectstatic" a cada deploy).
# Se o collectstatic não rodou (sem manifest), o WhiteNoise serve direto das pastas do projeto
# em vez de derrubar as páginas com "Missing staticfiles manifest entry".
_MANIFEST_OK = (STATIC_ROOT / "staticfiles.json").exists() or "collectstatic" in sys.argv
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage" if DEBUG or not _MANIFEST_OK
                    else "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}
WHITENOISE_USE_FINDERS = DEBUG or not _MANIFEST_OK

# Fotos das galerias ficam FORA de MEDIA_ROOT: só saem pelo sistema, respeitando quem pode ver cada álbum.
MIDIA_PRIVADA = Path(os.environ.get("DJANGO_MIDIA_PRIVADA", BASE_DIR / "midia_privada"))

# Uploads (fotos dos alunos, comprovantes, banners). Saem pelo sistema (core.views.midia):
# banners dos anúncios são públicos; o resto só para a equipe logada.
MEDIA_URL = "media/"
MEDIA_ROOT = Path(os.environ.get("DJANGO_MEDIA_ROOT", BASE_DIR / "media"))

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Autenticação
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "dashboard"
LOGOUT_REDIRECT_URL = "home"

# Dados da escola usados nas fichas e contratos impressos.
# Preencha pelas variáveis de ambiente ou direto aqui.
ESCOLA = {
    "nome": os.environ.get("ESCOLA_NOME", "Margaret School"),
    "cnpj": os.environ.get("ESCOLA_CNPJ", ""),
    "endereco": os.environ.get("ESCOLA_ENDERECO", "Rua Travessa dos Flamingos, nº 79 — Praia da Pipa"),
    "cidade": os.environ.get("ESCOLA_CIDADE", "Tibau do Sul/RN"),
    "telefone": os.environ.get("ESCOLA_TELEFONE", "(84) 99165-8059"),
    # Página inicial (editáveis em Administração → Dados da escola)
    "instagram": os.environ.get("ESCOLA_INSTAGRAM", ""),
    "slogan": os.environ.get("ESCOLA_SLOGAN", "Escolher uma escola vai muito além do ensino."),
    "apresentacao": os.environ.get(
        "ESCOLA_APRESENTACAO",
        "Escola bilíngue na Praia da Pipa. Mais de 10 anos alfabetizando crianças com carinho e dedicação."),
    # Dados exigidos nos documentos escolares oficiais:
    "inep": os.environ.get("ESCOLA_INEP", ""),                      # código INEP da escola
    "mantenedora": os.environ.get("ESCOLA_MANTENEDORA", ""),
    "ato_autorizacao": os.environ.get("ESCOLA_ATO_AUTORIZACAO", ""),  # ato de credenciamento/autorização
    "diretor": os.environ.get("ESCOLA_DIRETOR", ""),
    "diretor_ato": os.environ.get("ESCOLA_DIRETOR_ATO", ""),          # ato de nomeação/designação
    "secretario": os.environ.get("ESCOLA_SECRETARIO", ""),
    "secretario_ato": os.environ.get("ESCOLA_SECRETARIO_ATO", ""),
}

# Encargos por atraso (use 0 para desligar). Mantenha iguais ao que consta no contrato.
FINANCEIRO = {
    "multa_percentual": Decimal(os.environ.get("FIN_MULTA_PERCENTUAL", "2")),
    "juros_mensal_percentual": Decimal(os.environ.get("FIN_JUROS_MENSAL_PERCENTUAL", "1")),
}

# Região usada para carregar os feriados estaduais e municipais do calendário.
# Feriados municipais pré-cadastrados: Natal/RN. Em outra cidade, cadastre os municipais
# pela tela de eventos (marque "Repete todo ano").
CALENDARIO = {
    "uf": os.environ.get("CALENDARIO_UF", "RN"),
    "municipio": os.environ.get("CALENDARIO_MUNICIPIO", "Tibau do Sul"),
}


# ---------- Segurança em produção ----------
if not DEBUG:
    # Atrás de um proxy (Nginx, Render, Railway...) que repassa X-Forwarded-Proto.
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = _sim("DJANGO_SSL_REDIRECT", True)
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = int(os.environ.get("DJANGO_HSTS_SECONDS", "31536000"))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = _sim("DJANGO_HSTS_SUBDOMAINS", False)
    SECURE_HSTS_PRELOAD = _sim("DJANGO_HSTS_PRELOAD", False)
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_REFERRER_POLICY = "same-origin"
    X_FRAME_OPTIONS = "DENY"
SESSION_COOKIE_HTTPONLY = True
# Portal da família DESLIGADO por enquanto: só a equipe (secretaria/administração) entra.
# Para religar no futuro: DJANGO_PORTAL_FAMILIA=1.
# Cobrança automática (Mercado Pago, PIX). Sem MERCADOPAGO_ACCESS_TOKEN o PIX é estático e a baixa é manual.
MERCADOPAGO_ACCESS_TOKEN = os.environ.get("MERCADOPAGO_ACCESS_TOKEN", "").strip()
# "Assinatura secreta" do webhook (Suas integrações → Webhooks); valida que o aviso veio do Mercado Pago.
MERCADOPAGO_WEBHOOK_SECRET = os.environ.get("MERCADOPAGO_WEBHOOK_SECRET", "").strip()
PORTAL_FAMILIA = _sim("DJANGO_PORTAL_FAMILIA", False)
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
# Contador de tentativas de login e limite de pedidos de senha ficam no banco (valem para todos os processos).
CACHES = {"default": {"BACKEND": "django.core.cache.backends.db.DatabaseCache", "LOCATION": "cache_tabela"}}
DATA_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024
DATA_UPLOAD_MAX_NUMBER_FIELDS = 3000
SESSION_COOKIE_AGE = 60 * 60 * 10  # 10 horas: um dia de trabalho na secretaria

# ---- E-mail -------------------------------------------------------------
# Ordem de escolha: RESEND_API_KEY (API por HTTPS, funciona na Railway em qualquer plano)
# -> EMAIL_HOST (SMTP; a Railway só libera SMTP no plano Pro) -> console (só mostra no log).
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "Margaret School <margaret@margaretschool.com.br>")
# Caixa da direção: recebe os avisos de matrícula, pagamentos e afins.
EMAIL_DIRECAO = os.environ.get("EMAIL_DIRECAO", "direcao@margaretschool.com.br")
# Carnê de boletos (Asaas). Sem ASAAS_API_KEY o botão de carnê não aparece. O PIX, cartão e débito são do Mercado Pago.
ASAAS_API_KEY = os.environ.get("ASAAS_API_KEY", "").strip()
ASAAS_WEBHOOK_TOKEN = os.environ.get("ASAAS_WEBHOOK_TOKEN", "").strip()
# None = detecta pela chave (chaves de teste contêm "hmlg"); defina ASAAS_SANDBOX=1/0 para forçar.
ASAAS_SANDBOX = _sim("ASAAS_SANDBOX", False) if os.environ.get("ASAAS_SANDBOX") else None
# Endereço público do site (links nos e-mails enviados sem uma requisição, como os do comando agendado)
SITE_URL = os.environ.get("SITE_URL", "https://margaretschool.com.br")
SERVER_EMAIL = os.environ.get("SERVER_EMAIL", DEFAULT_FROM_EMAIL)
EMAIL_TIMEOUT = 15
EMAIL_EM_SEGUNDO_PLANO = "test" not in sys.argv  # nos testes o envio é imediato
PASSWORD_RESET_TIMEOUT = 60 * 60 * 24  # link de senha vale 24 horas
if os.environ.get("RESEND_API_KEY"):
    EMAIL_BACKEND = "anymail.backends.resend.EmailBackend"
    ANYMAIL = {"RESEND_API_KEY": os.environ["RESEND_API_KEY"]}
elif os.environ.get("EMAIL_HOST"):
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    EMAIL_HOST = os.environ["EMAIL_HOST"]
    EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
    EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
    EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
    EMAIL_USE_SSL = _sim("EMAIL_USE_SSL", False)
    EMAIL_USE_TLS = not EMAIL_USE_SSL and _sim("EMAIL_USE_TLS", True)
else:
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
EMAIL_CONFIGURADO = not EMAIL_BACKEND.endswith("console.EmailBackend")

# Logs no console (o servidor/serviço de hospedagem recolhe a saída).
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"simples": {"format": "{asctime} {levelname} {name}: {message}", "style": "{"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "simples"}},
    "root": {"handlers": ["console"], "level": "WARNING"},
    "loggers": {"django": {"handlers": ["console"], "level": os.environ.get("DJANGO_LOG_LEVEL", "INFO"),
                           "propagate": False}},
}
