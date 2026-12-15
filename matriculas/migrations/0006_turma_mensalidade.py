import re
from decimal import Decimal

import django.core.validators
from django.db import migrations, models

VALOR = re.compile(r"(\d{3,4})(?:[.,](\d{2}))?(?!\d)")


def valor_do_nome(nome):
    """Valor escrito ao lado do nome da turma (ex.: "Educação Infantil integral (sem refeições) 995" -> 995)."""
    for inteiro, centavos in VALOR.findall(nome):
        valor = Decimal(f"{inteiro}.{centavos or '00'}")
        if 100 <= valor < 2000:  # evita confundir com ano (2027) ou número de sala
            return valor
    return None


def preencher_pelo_nome(apps, schema_editor):
    Turma = apps.get_model("matriculas", "Turma")
    for turma in Turma.objects.filter(mensalidade__isnull=True):
        valor = valor_do_nome(turma.nome)
        if valor is not None:
            turma.mensalidade = valor
            turma.save(update_fields=["mensalidade"])


class Migration(migrations.Migration):
    dependencies = [("matriculas", "0005_email_confirmacao")]

    operations = [
        migrations.AddField(
            model_name="turma", name="mensalidade",
            field=models.DecimalField(
                blank=True, decimal_places=2, max_digits=8, null=True,
                validators=[django.core.validators.MinValueValidator(0)],
                verbose_name="Mensalidade da turma (R$)",
                help_text="Sugerida ao matricular nesta turma. Em branco = usa a tabela de valores da escola (etapa + turno) em Dados da escola."),
        ),
        migrations.RunPython(preencher_pelo_nome, migrations.RunPython.noop),
    ]
