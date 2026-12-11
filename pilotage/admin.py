from django.contrib import admin

from .models import CodeConnexion, Contrat, DocumentContractuel, Echeance, Evenement, Membre, Obligation, Organisation, Piece


class MembreInline(admin.TabularInline):
    model = Membre
    extra = 0


@admin.register(Organisation)
class OrganisationAdmin(admin.ModelAdmin):
    list_display = ("nom", "siret", "nature")
    inlines = [MembreInline]


@admin.register(Membre)
class MembreAdmin(admin.ModelAdmin):
    list_display = ("utilisateur", "organisation", "role")
    list_filter = ("organisation", "role")


@admin.register(Contrat)
class ContratAdmin(admin.ModelAdmin):
    list_display = ("intitule", "organisation", "type_contrat", "autorite", "titulaire", "date_fin", "statut")
    list_filter = ("organisation", "type_contrat", "statut")
    search_fields = ("intitule", "reference", "autorite", "titulaire")


@admin.register(DocumentContractuel)
class DocumentAdmin(admin.ModelAdmin):
    list_display = ("titre", "contrat", "nature", "date_document")


@admin.register(Obligation)
class ObligationAdmin(admin.ModelAdmin):
    list_display = ("intitule", "contrat", "categorie", "periodicite", "premiere_echeance", "active", "a_verifier")
    list_filter = ("contrat", "categorie", "periodicite", "active", "a_verifier")
    search_fields = ("intitule", "article")


@admin.register(Echeance)
class EcheanceAdmin(admin.ModelAdmin):
    list_display = ("obligation", "date_echeance", "statut")
    list_filter = ("statut", "obligation__contrat")
    date_hierarchy = "date_echeance"


@admin.register(Piece)
class PieceAdmin(admin.ModelAdmin):
    list_display = ("nom", "echeance", "depose_par", "depose_le")


@admin.register(Evenement)
class EvenementAdmin(admin.ModelAdmin):
    list_display = ("horodatage", "contrat", "utilisateur", "action")
    list_filter = ("contrat",)

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CodeConnexion)
class CodeConnexionAdmin(admin.ModelAdmin):
    list_display = ("utilisateur", "cree_le", "expire_le", "tentatives", "utilise_le", "invalide", "adresse_ip")
    exclude = ("empreinte",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
