from django.core.management.base import BaseCommand

from pilotage.models import Obligation


class Command(BaseCommand):
    help = "Prolonge le calendrier des échéances (à lancer une fois par mois, par exemple en tâche planifiée)."

    def handle(self, *args, **options):
        n = 0
        for o in Obligation.objects.filter(active=True).select_related("contrat"):
            o.generer_echeances()
            n += 1
        self.stdout.write(self.style.SUCCESS(f"{n} obligation(s) traitée(s)."))
