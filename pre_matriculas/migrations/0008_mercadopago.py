from django.db import migrations, models


def limpar_asaas(apps, schema_editor):
    """O Asaas saiu: cobranças dele ainda em aberto não têm baixa automática, então voltam ao PIX estático.
    (O aceite reenviado cria uma cobrança nova no Mercado Pago.) Pedidos já pagos mantêm o histórico."""
    S = apps.get_model("pre_matriculas", "SolicitacaoPreMatricula")
    S.objects.exclude(pagamento_status="pago").exclude(cobranca_id="").update(
        cobranca_id="", cobranca_url="", pix_copia_cola="")
    S.objects.filter(pagamento_forma="asaas-pix").update(pagamento_forma="asaas-pix (antigo)")


class Migration(migrations.Migration):
    dependencies = [("pre_matriculas", "0007_aceite")]

    operations = [
        migrations.RenameField("solicitacaoprematricula", "asaas_cobranca_id", "cobranca_id"),
        migrations.RenameField("solicitacaoprematricula", "asaas_url", "cobranca_url"),
        migrations.AlterField("solicitacaoprematricula", "cobranca_url", models.URLField(blank=True, max_length=500)),
        migrations.RunPython(limpar_asaas, migrations.RunPython.noop),
    ]
