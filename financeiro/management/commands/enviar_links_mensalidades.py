"""Envia por e-mail o link de pagamento das mensalidades que vencem nos próximos dias.

Uso (agendado todo dia, por exemplo, em uma tarefa agendada da Railway):
    python manage.py enviar_links_mensalidades --dias 5
Quem já recebeu o link da mensalidade não recebe de novo.
"""
from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone

from financeiro import links
from financeiro.models import Cobranca


class Command(BaseCommand):
    help = "Envia o link de pagamento das mensalidades em aberto que vencem nos próximos N dias (e das já vencidas)."

    def add_arguments(self, parser):
        parser.add_argument("--dias", type=int, default=5, help="Antecedência em dias (padrão: 5).")

    def handle(self, *args, **opcoes):
        hoje = timezone.localdate()
        qs = Cobranca.objects.filter(tipo=Cobranca.Tipo.MENSALIDADE, situacao=Cobranca.Situacao.ABERTA,
                                     vencimento__lte=hoje + timedelta(days=opcoes["dias"])).select_related("matricula__aluno")
        r = links.enviar_em_lote(qs, settings.SITE_URL.rstrip("/"))
        self.stdout.write(f"Enviados: {r['enviados']}; já enviados: {r['ja_enviados']}; sem e-mail: {r['sem_email']}; falhas: {r['falhas']}")
