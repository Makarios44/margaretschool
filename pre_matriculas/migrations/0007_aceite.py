import django.db.models
from django.db import migrations, models


def pedidos_antigos_ja_estavam_aceitos(apps, schema_editor):
    """No fluxo anterior a taxa era cobrada no envio: esses pedidos já seguravam vaga, então contam como aceitos."""
    Solicitacao = apps.get_model("pre_matriculas", "SolicitacaoPreMatricula")
    Solicitacao.objects.filter(pagamento_status__in=["pendente", "pago"], aceita_em__isnull=True).update(
        aceita_em=django.db.models.F("enviada_em"))


class Migration(migrations.Migration):
    dependencies = [("pre_matriculas", "0006_documentos")]
    operations = [
        migrations.AddField(model_name="solicitacaoprematricula", name="aceita_em",
                            field=models.DateTimeField(blank=True, null=True)),
        migrations.RunPython(pedidos_antigos_ja_estavam_aceitos, migrations.RunPython.noop),
    ]
