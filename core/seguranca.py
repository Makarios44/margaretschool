"""Cabeçalhos de segurança extras e proteção contra tentativas de senha em massa."""
from django.conf import settings
from django.core.cache import cache

CSP = "; ".join([
    "default-src 'self'",
    "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net",
    "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://fonts.googleapis.com",
    "font-src 'self' https://cdn.jsdelivr.net https://fonts.gstatic.com",
    "img-src 'self' data: blob: https://cdn.jsdelivr.net",
    "connect-src 'self' https://viacep.com.br",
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
# Se o cache falhar (tabela ausente, banco indisponível), o login continua funcionando sem o limite
# em vez de derrubar a página: indisponibilidade do contador não pode trancar a escola fora.
import logging

log = logging.getLogger(__name__)
MAX_FALHAS = 5
JANELA = 15 * 60


def _chave(usuario):
    return f"login-falhas:{(usuario or '').strip().lower()[:150]}"


def bloqueado(usuario):
    try:
        return cache.get(_chave(usuario), 0) >= MAX_FALHAS
    except Exception:
        log.exception("Cache indisponível ao checar o limite de login")
        return False


def registrar_falha(usuario):
    chave = _chave(usuario)
    try:
        cache.add(chave, 0, JANELA)
        try:
            cache.incr(chave)
        except ValueError:
            cache.set(chave, 1, JANELA)
    except Exception:
        log.exception("Cache indisponível ao registrar falha de login")


def limpar(usuario):
    try:
        cache.delete(_chave(usuario))
    except Exception:
        log.exception("Cache indisponível ao limpar contador de login")
