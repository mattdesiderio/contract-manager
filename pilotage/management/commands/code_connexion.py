from django.core.management.base import BaseCommand, CommandError

from pilotage.connexion import DUREE_VALIDITE, generer_code, trouver_utilisateur


class Command(BaseCommand):
    help = (
        "Secours : génère un code de connexion et l'affiche dans le terminal, sans envoyer de courriel. "
        "Réservé à qui a accès au serveur (par exemple tant que l'envoi de courriels n'est pas configuré)."
    )

    def add_arguments(self, parser):
        parser.add_argument("email")

    def handle(self, *args, **options):
        utilisateur = trouver_utilisateur(options["email"])
        if utilisateur is None:
            raise CommandError("Aucun compte actif (et unique) pour cette adresse.")
        code = generer_code(utilisateur)
        minutes = int(DUREE_VALIDITE.total_seconds() // 60)
        self.stdout.write(f"Code pour {utilisateur.email} : {code} (valable {minutes} minutes, usage unique)")
