"""Résolution de l'organisation courante de l'utilisateur.

Un utilisateur peut appartenir à plusieurs organisations (cas des
collaboratrices qui gèrent plusieurs contrats). L'organisation active
est mémorisée en session.
"""

from django.core.exceptions import PermissionDenied

from .models import Membre

CLE_SESSION = "organisation_id"


def adhesion_courante(request):
    if not request.user.is_authenticated:
        return None
    if hasattr(request, "_adhesion_courante"):
        return request._adhesion_courante
    adhesions = Membre.objects.filter(utilisateur=request.user).select_related("organisation")
    adhesion = None
    org_id = request.session.get(CLE_SESSION)
    if org_id:
        adhesion = adhesions.filter(organisation_id=org_id).first()
    if adhesion is None:
        adhesion = adhesions.order_by("organisation__nom").first()
        if adhesion:
            request.session[CLE_SESSION] = adhesion.organisation_id
    request._adhesion_courante = adhesion
    return adhesion


def exiger_adhesion(request, modification=False):
    adhesion = adhesion_courante(request)
    if adhesion is None:
        raise PermissionDenied("Votre compte n'est rattaché à aucune organisation.")
    if modification and not adhesion.peut_modifier:
        raise PermissionDenied("Votre rôle ne permet que la consultation.")
    return adhesion
