from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

admin.site.site_header = "Pilotage des contrats · administration"
admin.site.site_title = "Pilotage des contrats"

urlpatterns = [
    path("connexion/", auth_views.LoginView.as_view(template_name="pilotage/connexion.html", redirect_authenticated_user=True), name="connexion"),
    path("deconnexion/", auth_views.LogoutView.as_view(), name="deconnexion"),
    path("mot-de-passe/", auth_views.PasswordChangeView.as_view(template_name="pilotage/formulaire.html", success_url="/", extra_context={"titre": "Changer de mot de passe"}), name="mot_de_passe"),
    path("admin/", admin.site.urls),
    path("", include("pilotage.urls")),
]
