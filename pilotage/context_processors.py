from .models import Membre
from .organisation import adhesion_courante


def organisation_courante(request):
    adhesion = adhesion_courante(request)
    if adhesion is None:
        return {}
    autres = (
        Membre.objects.filter(utilisateur=request.user)
        .exclude(pk=adhesion.pk)
        .select_related("organisation")
    )
    return {"adhesion": adhesion, "organisation": adhesion.organisation, "autres_adhesions": autres}
