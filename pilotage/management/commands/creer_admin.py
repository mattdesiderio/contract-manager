import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from pilotage.models import Membre, Organisation


class Command(BaseCommand):
    help = (
        "Crée (ou complète) le compte administrateur et son organisation. Sans mot de passe : "
        "la connexion se fait par courriel et code à usage unique. Lit CM_ADMIN_EMAIL, "
        "CM_ADMIN_PRENOM, CM_ADMIN_NOM et CM_ORGANISATION si les options sont absentes."
    )

    def add_arguments(self, parser):
        parser.add_argument("--email", default=os.environ.get("CM_ADMIN_EMAIL", ""))
        parser.add_argument("--organisation", default=os.environ.get("CM_ORGANISATION", "SPC Côte d'Albâtre"))
        parser.add_argument("--prenom", default=os.environ.get("CM_ADMIN_PRENOM", ""))
        parser.add_argument("--nom", default=os.environ.get("CM_ADMIN_NOM", ""))

    def handle(self, *args, **o):
        email = o["email"].strip().lower()
        if not email:
            raise CommandError("Adresse électronique requise (option --email ou variable CM_ADMIN_EMAIL).")
        User = get_user_model()
        user = User.objects.filter(email__iexact=email).first()
        cree = user is None
        if cree:
            user = User(username=email, email=email)
            user.set_unusable_password()
        user.first_name = o["prenom"] or user.first_name
        user.last_name = o["nom"] or user.last_name
        user.is_staff = True
        user.is_superuser = True
        user.is_active = True
        user.save()
        org, _ = Organisation.objects.get_or_create(
            nom=o["organisation"], defaults={"nature": Organisation.Nature.MIXTE}
        )
        Membre.objects.update_or_create(utilisateur=user, organisation=org, defaults={"role": Membre.Role.ADMIN})
        etat = "créé" if cree else "mis à jour"
        self.stdout.write(self.style.SUCCESS(f"Compte {email} {etat}, administrateur de « {org} »."))
