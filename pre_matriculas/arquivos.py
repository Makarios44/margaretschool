"""Documentos enviados pela família: validação do arquivo (tipo real, tamanho) e nome seguro."""
import uuid
from pathlib import PurePath

from django import forms
from django.core.exceptions import ValidationError

TAMANHO_MAXIMO = 8 * 1024 * 1024  # 8 MB por arquivo
MAXIMO_POR_DOCUMENTO = 3  # ex.: frente e verso do RG + CPF


def _tipo_real(inicio):
    """Descobre o tipo pelo conteúdo (a extensão do nome não prova nada). Devolve (extensão, content-type) ou None."""
    if inicio.startswith(b"%PDF"):
        return ".pdf", "application/pdf"
    if inicio.startswith(b"\xff\xd8\xff"):
        return ".jpg", "image/jpeg"
    if inicio.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png", "image/png"
    if inicio[:4] == b"RIFF" and inicio[8:12] == b"WEBP":
        return ".webp", "image/webp"
    if inicio[4:8] == b"ftyp" and inicio[8:12] in (b"heic", b"heix", b"mif1", b"msf1", b"heim", b"heis"):
        return ".heic", "image/heic"
    return None


def validar_arquivo(arquivo):
    """Levanta ValidationError se não for PDF/foto de verdade ou se for grande demais. Devolve (extensão, content-type)."""
    if arquivo.size > TAMANHO_MAXIMO:
        raise ValidationError(f"“{arquivo.name}” é maior que 8 MB. Tire a foto em resolução menor ou envie em PDF compactado.")
    if arquivo.size == 0:
        raise ValidationError(f"“{arquivo.name}” está vazio.")
    arquivo.seek(0)
    inicio = arquivo.read(16)
    arquivo.seek(0)
    tipo = _tipo_real(inicio)
    if tipo is None:
        raise ValidationError(f"“{arquivo.name}”: envie uma foto (JPG, PNG, HEIC) ou um PDF.")
    return tipo


def nome_seguro(instance, nome_original):
    """Nome aleatório no disco (ninguém adivinha o endereço); o nome original fica só no banco, para exibir."""
    extensao = PurePath(nome_original).suffix.lower()
    if extensao not in {".pdf", ".jpg", ".png", ".webp", ".heic"}:
        extensao = ".bin"
    return f"pre_matriculas/{uuid.uuid4().hex}{extensao}"


class SeletorDeArquivos(forms.ClearableFileInput):
    allow_multiple_selected = True


class CampoArquivos(forms.FileField):
    """Aceita vários arquivos (frente e verso, várias páginas) e valida cada um."""
    widget = SeletorDeArquivos

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("required", False)
        super().__init__(*args, **kwargs)
        self.widget.attrs.update({"accept": "image/*,application/pdf,.pdf,.heic", "multiple": True})

    def clean(self, data, initial=None):
        arquivos = data if isinstance(data, (list, tuple)) else ([data] if data else [])
        arquivos = [a for a in arquivos if a]
        if len(arquivos) > MAXIMO_POR_DOCUMENTO:
            raise ValidationError(f"Envie no máximo {MAXIMO_POR_DOCUMENTO} arquivos para este documento.")
        for a in arquivos:
            validar_arquivo(a)
        return arquivos


def salvar_documentos(solicitacao, form):
    """Grava os arquivos válidos de um DocumentosForm. Devolve quantos foram salvos (respeita o máximo por documento)."""
    from .models import DocumentoPreMatricula

    salvos = 0
    for chave, arquivo in form.arquivos():
        tipo, rotulo = ("outro", chave.split(":", 1)[1]) if chave.startswith("outro:") else (chave, "")
        if solicitacao.documentos.filter(tipo=tipo, rotulo=rotulo).count() >= MAXIMO_POR_DOCUMENTO:
            continue
        _, content_type = validar_arquivo(arquivo)
        DocumentoPreMatricula.objects.create(
            solicitacao=solicitacao, tipo=tipo, rotulo=rotulo, arquivo=arquivo, nome_original=arquivo.name[:150],
            content_type=content_type, tamanho=arquivo.size)
        salvos += 1
    return salvos
