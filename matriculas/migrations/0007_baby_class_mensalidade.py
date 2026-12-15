from decimal import Decimal

from django.db import migrations


def definir_valor(apps, schema_editor):
    """Baby Class: R$ 459,00 (o nome da turma não traz o valor, então a migração anterior não o preencheu)."""
    Turma = apps.get_model("matriculas", "Turma")
    Turma.objects.filter(nome__iexact="Baby Class", mensalidade__isnull=True).update(mensalidade=Decimal("459.00"))


class Migration(migrations.Migration):
    dependencies = [("matriculas", "0006_turma_mensalidade")]
    operations = [migrations.RunPython(definir_valor, migrations.RunPython.noop)]
