from django.urls import path

from . import views, views_comptes

urlpatterns = [
    path("", views.tableau_de_bord, name="tableau_de_bord"),
    path("sante/", views.sante, name="sante"),
    path("contrats/", views.contrats, name="contrats"),
    path("contrats/nouveau/", views.contrat_nouveau, name="contrat_nouveau"),
    path("contrats/<int:pk>/", views.contrat_detail, name="contrat_detail"),
    path("contrats/<int:pk>/modifier/", views.contrat_modifier, name="contrat_modifier"),
    path("contrats/<int:pk>/documents/", views.document_ajouter, name="document_ajouter"),
    path("contrats/<int:pk>/journal.csv", views.journal_csv, name="journal_csv"),
    path("contrats/<int:pk>/obligations/nouvelle/", views.obligation_nouvelle, name="obligation_nouvelle"),
    path("documents/<int:pk>/", views.document_telecharger, name="document_telecharger"),
    path("obligations/<int:pk>/", views.obligation_detail, name="obligation_detail"),
    path("obligations/<int:pk>/modifier/", views.obligation_modifier, name="obligation_modifier"),
    path("echeances/<int:pk>/", views.echeance_detail, name="echeance_detail"),
    path("pieces/<int:pk>/", views.piece_telecharger, name="piece_telecharger"),
    path("calendrier/", views.calendrier, name="calendrier"),
    path("organisation/", views.changer_organisation, name="changer_organisation"),
    path("utilisateurs/", views_comptes.utilisateurs, name="utilisateurs"),
    path("utilisateurs/<int:pk>/", views_comptes.utilisateur_modifier, name="utilisateur_modifier"),
    path("utilisateurs/<int:pk>/retirer/", views_comptes.utilisateur_retirer, name="utilisateur_retirer"),
]
