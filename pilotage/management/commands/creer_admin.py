import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from pilotage.models import Membre, Organisation


class Command(BaseCommand):
    help = (
        "Crée (ou met à jour) le compte administrateur et son organisation. "
        "Lit CM_ADMIN_USERNAME, CM_ADMIN_EMAIL, CM_ADMIN_PASSWORD et CM_ORGANISATION si les options sont absentes."
    )

    def add_arguments(self, parser):
        parser.add_argument("--username", default=os.environ.get("CM_ADMIN_USERNAME"))
        parser.add_argument("--email", default=os.environ.get("CM_ADMIN_EMAIL", ""))
        parser.add_argument("--password", default=os.environ.get("CM_ADMIN_PASSWORD"))
        parser.add_argument("--organisation", default=os.environ.get("CM_ORGANISATION", "SPC Côte d'Albâtre"))
        parser.add_argument("--prenom", default=os.environ.get("CM_ADMIN_PRENOM", ""))
        parser.add_argument("--nom", default=os.environ.get("CM_ADMIN_NOM", ""))

    def handle(self, *args, **o):
        if not o["username"] or not o["password"]:
            raise CommandError("Identifiant et mot de passe requis (options ou variables CM_ADMIN_USERNAME / CM_ADMIN_PASSWORD).")
        User = get_user_model()
        user, cree = User.objects.get_or_create(username=o["username"])
        user.email = o["email"] or user.email
        user.first_name = o["prenom"] or user.first_name
        user.last_name = o["nom"] or user.last_name
        user.is_staff = True
        user.is_superuser = True
        if cree:
            user.set_password(o["password"])
        user.save()
        org, _ = Organisation.objects.get_or_create(
            nom=o["organisation"], defaults={"nature": Organisation.Nature.MIXTE}
        )
        Membre.objects.update_or_create(utilisateur=user, organisation=org, defaults={"role": Membre.Role.ADMIN})
        etat = "créé" if cree else "déjà présent (mot de passe inchangé)"
        self.stdout.write(self.style.SUCCESS(f"Compte « {user.username} » {etat}, administrateur de « {org} »."))
