from django.conf import settings
from django.shortcuts import redirect
from django.urls import reverse

CHEMINS_PUBLICS = ("/connexion/", "/static/", "/sante/")


class ConnexionObligatoireMiddleware:
    """Toute l'application est réservée aux utilisateurs connectés.

    L'administration Django garde sa propre page de connexion.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        chemin = request.path
        if not request.user.is_authenticated and not (
            chemin.startswith(CHEMINS_PUBLICS) or chemin.startswith("/admin/")
        ):
            return redirect(f"{reverse(settings.LOGIN_URL)}?next={chemin}")
        return self.get_response(request)
