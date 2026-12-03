"""PIX "copia e cola" (BR Code estático) e QR Code, sem depender de nenhum provedor de pagamento."""
import re
import unicodedata
from decimal import Decimal

import segno


def _sem_acento(texto):
    return unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().strip()


def _campo(id_, valor):
    return f"{id_}{len(valor):02d}{valor}"


def _crc16(texto):
    crc = 0xFFFF
    for byte in texto.encode():
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) if crc & 0x8000 else (crc << 1)
            crc &= 0xFFFF
    return f"{crc:04X}"


def codigo_pix(chave, valor, beneficiario, cidade, identificador):
    """Monta o texto do PIX copia e cola. `identificador` aparece no extrato (letras e números, até 25)."""
    nome = (_sem_acento(beneficiario) or "ESCOLA").upper()[:25]
    cidade = (_sem_acento(cidade) or "PIPA").upper()[:15]
    txid = re.sub(r"[^A-Za-z0-9]", "", identificador)[:25] or "***"
    conta = _campo("00", "br.gov.bcb.pix") + _campo("01", chave.strip())
    corpo = (
        _campo("00", "01") + _campo("26", conta) + _campo("52", "0000") + _campo("53", "986")
        + _campo("54", f"{Decimal(valor):.2f}") + _campo("58", "BR") + _campo("59", nome)
        + _campo("60", cidade) + _campo("62", _campo("05", txid)) + "6304"
    )
    return corpo + _crc16(corpo)


def qr_svg(codigo):
    """QR Code como SVG para colocar direto na página (não precisa de arquivo nem de imagem externa)."""
    return segno.make(codigo, error="m").svg_inline(scale=5, border=2, dark="#0b2447", light="#ffffff",
                                                    omitsize=True, svgclass="pix-qr", title="QR Code do PIX")
