"""Validações simples e conhecidas para os dados que a família digita."""
import re

from django.core.exceptions import ValidationError


def so_digitos(valor):
    return re.sub(r"\D", "", valor or "")


def cpf_valido(valor):
    d = so_digitos(valor)
    if len(d) != 11 or d == d[0] * 11:
        return False
    for tamanho in (9, 10):
        soma = sum(int(d[i]) * (tamanho + 1 - i) for i in range(tamanho))
        digito = (soma * 10 % 11) % 10
        if digito != int(d[tamanho]):
            return False
    return True


def formatar_cpf(valor):
    d = so_digitos(valor)
    return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"


def formatar_telefone(valor):
    """Aceita com ou sem DDD 84/+55 e devolve (84) 99999-9999. Levanta ValidationError se não for um celular/fixo do Brasil."""
    d = so_digitos(valor)
    if d.startswith("55") and len(d) in (12, 13):
        d = d[2:]
    if len(d) not in (10, 11) or d[0] == "0":
        raise ValidationError("Digite o telefone com DDD, por exemplo (84) 99999-9999.")
    if len(d) == 11 and d[2] != "9":
        raise ValidationError("Celular com 11 dígitos deve começar com 9 depois do DDD.")
    corte = 7 if len(d) == 11 else 6
    return f"({d[:2]}) {d[2:corte]}-{d[corte:]}"


def nome_completo(valor, rotulo):
    valor = " ".join((valor or "").split())
    if len(valor.split()) < 2:
        raise ValidationError(f"Digite o {rotulo} com nome e sobrenome.")
    return valor
