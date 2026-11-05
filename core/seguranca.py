"""Cabeçalhos de segurança extras e proteção contra tentativas de senha em massa."""
from django.conf import settings
from django.core.cache import cache

CSP = "; ".join([
    "default-src 'self'",
    "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net",
    "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://fonts.googleapis.com",
    "font-src 'self' https://cdn.jsdelivr.net https://fonts.gstatic.com",
    "img-src 'self' data: blob: https://cdn.jsdelivr.net",
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
])
PERMISSOES = "camera=(), microphone=(), geolocation=(), payment=(), usb=(), interest-cohort=()"


class CabecalhosMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        resposta = self.get_response(request)
        if not settings.DEBUG:
            resposta.setdefault("Content-Security-Policy", CSP)
        resposta.setdefault("Permissions-Policy", PERMISSOES)
        return resposta


# ---- limite de tentativas de login ----
MAX_FALHAS = 5
JANELA = 15 * 60


def _chave(usuario):
    return f"login-falhas:{(usuario or '').strip().lower()[:150]}"


def bloqueado(usuario):
    return cache.get(_chave(usuario), 0) >= MAX_FALHAS


def registrar_falha(usuario):
    chave = _chave(usuario)
    cache.add(chave, 0, JANELA)
    try:
        cache.incr(chave)
    except ValueError:
        cache.set(chave, 1, JANELA)


def limpar(usuario):
    cache.delete(_chave(usuario))
