"""Connexion par code à usage unique et gestion des utilisateurs d'une organisation."""

import logging

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.core.exceptions import PermissionDenied
from django.core.mail import send_mail
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from . import connexion as otp
from .forms import DemandeCodeForm, SaisieCodeForm, UtilisateurForm
from .models import Membre
from .organisation import exiger_adhesion

journal = logging.getLogger("pilotage.connexion")

CLE_EMAIL = "connexion_email"
CLE_SUIVANT = "connexion_suivant"


def _suivant_sur(request, suivant):
    if suivant and url_has_allowed_host_and_scheme(suivant, {request.get_host()}, request.is_secure()):
        return suivant
    return settings.LOGIN_REDIRECT_URL


def connexion(request):
    if request.user.is_authenticated:
        return redirect(settings.LOGIN_REDIRECT_URL)
    form = DemandeCodeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        email = form.cleaned_data["email"].strip().lower()
        if not otp.demander_code(email, otp.adresse_ip(request)):
            messages.error(request, "Trop de demandes. Patientez un quart d'heure avant de réessayer.")
            return render(request, "pilotage/connexion.html", {"form": form})
        request.session[CLE_EMAIL] = email
        request.session[CLE_SUIVANT] = request.POST.get("next") or request.GET.get("next", "")
        return redirect("connexion_code")
    return render(request, "pilotage/connexion.html", {"form": form, "next": request.GET.get("next", "")})


def connexion_code(request):
    email = request.session.get(CLE_EMAIL)
    if not email:
        return redirect("connexion")
    form = SaisieCodeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        utilisateur = otp.verifier_code(email, form.cleaned_data["code"])
        if utilisateur:
            suivant = request.session.pop(CLE_SUIVANT, "")
            request.session.pop(CLE_EMAIL, None)
            login(request, utilisateur, backend="django.contrib.auth.backends.ModelBackend")
            return redirect(_suivant_sur(request, suivant))
        journal.info("Code refusé (ip=%s)", otp.adresse_ip(request))
        messages.error(request, "Code incorrect ou expiré. Vérifiez le dernier courriel reçu ou demandez un nouveau code.")
    return render(
        request,
        "pilotage/connexion_code.html",
        {"form": form, "email": email, "longueur": otp.LONGUEUR_CODE, "minutes": int(otp.DUREE_VALIDITE.total_seconds() // 60)},
    )


def connexion_admin(request, extra_context=None):
    """Remplace la page de connexion par mot de passe de l'administration Django."""
    from urllib.parse import urlencode

    suivant = request.GET.get("next", "/admin/")
    return redirect(f"/connexion/?{urlencode({'next': suivant})}")


# Utilisateurs ---------------------------------------------------------------


def _exiger_admin(request):
    adhesion = exiger_adhesion(request)
    if not adhesion.est_admin:
        raise PermissionDenied("Seul un administrateur de l'organisation gère les utilisateurs.")
    return adhesion


def _envoyer_invitation(utilisateur, organisation, invitant):
    nom_invitant = invitant.get_full_name() or invitant.email or invitant.username
    corps = (
        f"Bonjour,\n\n"
        f"{nom_invitant} vous a ouvert un accès à {settings.CM_NOM_APPLICATION} pour {organisation}.\n\n"
        f"Pour vous connecter, rendez-vous sur {settings.CM_URL_SITE}/connexion/ et saisissez votre adresse "
        f"{utilisateur.email}. Vous recevrez un code à usage unique : aucun mot de passe n'est nécessaire.\n"
    )
    try:
        send_mail(f"Votre accès à {settings.CM_NOM_APPLICATION}", corps, settings.DEFAULT_FROM_EMAIL, [utilisateur.email])
        return True
    except Exception:
        journal.exception("Échec de l'envoi de l'invitation à %s", utilisateur.pk)
        return False


def _admins_restants(organisation, sauf_membre):
    return organisation.membres.filter(role=Membre.Role.ADMIN, utilisateur__is_active=True).exclude(pk=sauf_membre.pk).count()


def utilisateurs(request):
    adhesion = _exiger_admin(request)
    org = adhesion.organisation
    form = UtilisateurForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        User = get_user_model()
        with transaction.atomic():
            utilisateur = User.objects.filter(email__iexact=d["email"]).first()
            if utilisateur is None:
                utilisateur = User(username=d["email"], email=d["email"], first_name=d["prenom"], last_name=d["nom"])
                utilisateur.set_unusable_password()
                utilisateur.save()
            if Membre.objects.filter(utilisateur=utilisateur, organisation=org).exists():
                messages.info(request, f"{d['email']} fait déjà partie de l'organisation.")
                return redirect("utilisateurs")
            Membre.objects.create(utilisateur=utilisateur, organisation=org, role=d["role"])
        envoye = _envoyer_invitation(utilisateur, org, request.user)
        messages.success(
            request,
            f"Accès créé pour {d['email']}." + (" Une invitation lui a été envoyée." if envoye else " L'invitation n'a pas pu être envoyée."),
        )
        return redirect("utilisateurs")
    membres = org.membres.select_related("utilisateur").order_by("utilisateur__last_name", "utilisateur__email")
    return render(request, "pilotage/utilisateurs.html", {"membres": membres, "form": form})


def utilisateur_modifier(request, pk):
    adhesion = _exiger_admin(request)
    membre = get_object_or_404(Membre.objects.select_related("utilisateur"), pk=pk, organisation=adhesion.organisation)
    form = UtilisateurForm(request.POST or None, membre=membre)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        if membre.role == Membre.Role.ADMIN and d["role"] != Membre.Role.ADMIN and not _admins_restants(membre.organisation, membre):
            messages.error(request, "L'organisation doit garder au moins un administrateur.")
        else:
            u = membre.utilisateur
            if not form.fields["email"].disabled:
                u.email, u.first_name, u.last_name = d["email"], d["prenom"], d["nom"]
                u.save()
            membre.role = d["role"]
            membre.save()
            messages.success(request, "Utilisateur mis à jour.")
            return redirect("utilisateurs")
    return render(request, "pilotage/utilisateur_modifier.html", {"form": form, "membre": membre})


@require_POST
def utilisateur_retirer(request, pk):
    adhesion = _exiger_admin(request)
    membre = get_object_or_404(Membre, pk=pk, organisation=adhesion.organisation)
    if membre.role == Membre.Role.ADMIN and not _admins_restants(membre.organisation, membre):
        messages.error(request, "Impossible de retirer le dernier administrateur.")
        return redirect("utilisateurs")
    email = membre.utilisateur.email
    membre.delete()
    messages.success(request, f"{email} n'a plus accès à l'organisation.")
    return redirect("utilisateurs")
