from django.core.management import call_command
from django.db import migrations


def criar_tabela(apps, schema_editor):
    # Tabela usada pelo limite de tentativas de login. Idempotente: não faz nada se já existe.
    call_command("createcachetable", database=schema_editor.connection.alias, verbosity=0)


class Migration(migrations.Migration):
    dependencies = [("core", "0002_acompanhamento_logins")]
    operations = [migrations.RunPython(criar_tabela, migrations.RunPython.noop)]
