"""Connexion sans mot de passe : courriel puis code à usage unique.

Mesures de sécurité :
- code de 8 chiffres tiré par le module secrets, valable 10 minutes ;
- seule l'empreinte HMAC-SHA256 du code est stockée ;
- 5 essais au plus par code, puis le code est invalidé ;
- un nouveau code invalide les précédents ;
- au plus 5 codes par compte et 20 codes par adresse IP par quart d'heure ;
- réponse identique que l'adresse soit connue ou non, pour ne pas révéler les comptes.
"""

import hashlib
import hmac
import logging
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import send_mail
from django.utils import timezone

from .models import CodeConnexion

journal = logging.getLogger("pilotage.connexion")

LONGUEUR_CODE = settings.CM_LONGUEUR_CODE
DUREE_VALIDITE = timedelta(minutes=10)
ESSAIS_MAX = 5
FENETRE_LIMITE = timedelta(minutes=15)
CODES_MAX_PAR_COMPTE = 5
CODES_MAX_PAR_IP = 20


def adresse_ip(request):
    # Derrière un proxy de confiance, l'IP réelle est la première de X-Forwarded-For.
    if settings.CM_PROXY_DE_CONFIANCE:
        transmise = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if transmise:
            return transmise.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


def empreinte(code_id_utilisateur, code):
    message = f"{code_id_utilisateur}:{code}".encode()
    return hmac.new(settings.SECRET_KEY.encode(), message, hashlib.sha256).hexdigest()


def trouver_utilisateur(email):
    email = (email or "").strip()
    if not email:
        return None
    candidats = list(get_user_model().objects.filter(email__iexact=email, is_active=True)[:2])
    return candidats[0] if len(candidats) == 1 else None


def limite_atteinte(utilisateur, ip):
    depuis = timezone.now() - FENETRE_LIMITE
    if ip and CodeConnexion.objects.filter(adresse_ip=ip, cree_le__gte=depuis).count() >= CODES_MAX_PAR_IP:
        return True
    if utilisateur and utilisateur.codes_connexion.filter(cree_le__gte=depuis).count() >= CODES_MAX_PAR_COMPTE:
        return True
    return False


def generer_code(utilisateur, ip=None):
    """Crée un code, invalide les précédents et renvoie le code en clair (jamais stocké)."""
    utilisateur.codes_connexion.filter(utilise_le__isnull=True, invalide=False).update(invalide=True)
    code = "".join(secrets.choice("0123456789") for _ in range(LONGUEUR_CODE))
    CodeConnexion.objects.create(
        utilisateur=utilisateur,
        empreinte=empreinte(utilisateur.pk, code),
        expire_le=timezone.now() + DUREE_VALIDITE,
        adresse_ip=ip,
    )
    return code


def envoyer_code(utilisateur, code):
    minutes = int(DUREE_VALIDITE.total_seconds() // 60)
    code_lisible = f"{code[:4]} {code[4:]}" if len(code) == 8 else code
    corps = (
        f"Bonjour,\n\n"
        f"Votre code de connexion à {settings.CM_NOM_APPLICATION} est : {code_lisible}\n\n"
        f"Il est valable {minutes} minutes et ne peut servir qu'une fois.\n"
        f"Si vous n'avez pas demandé ce code, ignorez ce message : personne ne peut se connecter sans lui.\n"
    )
    send_mail(
        f"Votre code de connexion : {code_lisible}",
        corps,
        settings.DEFAULT_FROM_EMAIL,
        [utilisateur.email],
    )


def demander_code(email, ip=None):
    """Envoie un code si l'adresse correspond à un compte actif. Ne révèle rien à l'appelant."""
    CodeConnexion.objects.filter(cree_le__lt=timezone.now() - timedelta(days=1)).delete()
    utilisateur = trouver_utilisateur(email)
    if limite_atteinte(utilisateur, ip):
        journal.warning("Limite de demandes de code atteinte (ip=%s)", ip)
        return False
    if utilisateur is None:
        journal.info("Demande de code pour une adresse inconnue (ip=%s)", ip)
        return True
    code = generer_code(utilisateur, ip)
    try:
        envoyer_code(utilisateur, code)
    except Exception:
        journal.exception("Échec de l'envoi du code à l'utilisateur %s", utilisateur.pk)
    return True


def verifier_code(email, code):
    """Renvoie l'utilisateur si le code est valide, sinon None. Compte chaque essai."""
    utilisateur = trouver_utilisateur(email)
    if utilisateur is None:
        return None
    code = "".join(c for c in (code or "") if c.isdigit())
    enregistrement = (
        utilisateur.codes_connexion.filter(utilise_le__isnull=True, invalide=False, expire_le__gt=timezone.now())
        .order_by("-cree_le")
        .first()
    )
    if enregistrement is None:
        return None
    if hmac.compare_digest(enregistrement.empreinte, empreinte(utilisateur.pk, code)):
        enregistrement.utilise_le = timezone.now()
        enregistrement.save(update_fields=["utilise_le"])
        return utilisateur
    enregistrement.tentatives += 1
    if enregistrement.tentatives >= ESSAIS_MAX:
        enregistrement.invalide = True
    enregistrement.save(update_fields=["tentatives", "invalide"])
    return None
