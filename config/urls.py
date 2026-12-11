from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from pilotage import views_comptes

admin.site.site_header = "Pilotage des contrats · administration"
admin.site.site_title = "Pilotage des contrats"
# L'administration passe par la même connexion par code que le reste de l'application.
admin.site.login = views_comptes.connexion_admin

urlpatterns = [
    path("connexion/", views_comptes.connexion, name="connexion"),
    path("connexion/code/", views_comptes.connexion_code, name="connexion_code"),
    path("deconnexion/", auth_views.LogoutView.as_view(), name="deconnexion"),
    path("admin/", admin.site.urls),
    path("", include("pilotage.urls")),
]
