from django import forms
from django.contrib.auth import get_user_model

from .models import Contrat, DocumentContractuel, Obligation

TAILLE_MAX_FICHIER = 50 * 1024 * 1024
EXTENSIONS_AUTORISEES = {
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".csv", ".odt", ".ods",
    ".ppt", ".pptx", ".jpg", ".jpeg", ".png", ".txt", ".zip", ".msg", ".eml",
}


def verifier_fichier(f):
    import os

    if f.size > TAILLE_MAX_FICHIER:
        raise forms.ValidationError(f"« {f.name} » dépasse 50 Mo.")
    if os.path.splitext(f.name)[1].lower() not in EXTENSIONS_AUTORISEES:
        raise forms.ValidationError(f"Le format de « {f.name} » n'est pas accepté.")
    return f


class DateInput(forms.DateInput):
    input_type = "date"

    def __init__(self, **kwargs):
        super().__init__(format="%Y-%m-%d", **kwargs)


class ContratForm(forms.ModelForm):
    class Meta:
        model = Contrat
        fields = [
            "intitule", "reference", "type_contrat", "role_organisation", "autorite", "titulaire",
            "sites", "objet", "date_signature", "date_effet", "date_fin", "remise_electronique",
            "statut", "notes",
        ]
        widgets = {
            "date_signature": DateInput(),
            "date_effet": DateInput(),
            "date_fin": DateInput(),
            "objet": forms.Textarea(attrs={"rows": 3}),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }


class ObligationForm(forms.ModelForm):
    class Meta:
        model = Obligation
        fields = [
            "intitule", "article", "categorie", "debiteur", "periodicite", "premiere_echeance",
            "fin_recurrence", "effort", "responsable", "penalite", "description", "pieces_attendues",
            "a_verifier", "active",
        ]
        widgets = {
            "premiere_echeance": DateInput(),
            "fin_recurrence": DateInput(),
            "description": forms.Textarea(attrs={"rows": 3}),
            "pieces_attendues": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, organisation=None, **kwargs):
        super().__init__(*args, **kwargs)
        utilisateurs = get_user_model().objects.filter(adhesions__organisation=organisation).distinct()
        self.fields["responsable"].queryset = utilisateurs
        self.fields["responsable"].label_from_instance = lambda u: u.get_full_name() or u.username


class DocumentForm(forms.ModelForm):
    class Meta:
        model = DocumentContractuel
        fields = ["nature", "titre", "numero", "date_document", "fichier"]
        widgets = {"date_document": DateInput()}

    def clean_fichier(self):
        return verifier_fichier(self.cleaned_data["fichier"])


class MultiFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultiFileField(forms.FileField):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", MultiFileInput())
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        simple = super().clean
        if isinstance(data, (list, tuple)):
            return [verifier_fichier(simple(d, initial)) for d in data]
        return [verifier_fichier(simple(data, initial))]


class DepotPiecesForm(forms.Form):
    fichiers = MultiFileField(label="Pièces à déposer")
    commentaire = forms.CharField(label="Commentaire", required=False, widget=forms.Textarea(attrs={"rows": 2}))


class RemiseForm(forms.Form):
    commentaire = forms.CharField(label="Commentaire", required=False, widget=forms.Textarea(attrs={"rows": 2}))
    envoi_postal_confirme = forms.BooleanField(
        label="Je confirme que l'envoi postal exigé par le contrat a été effectué.", required=False
    )

    def __init__(self, *args, envoi_postal_requis=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.envoi_postal_requis = envoi_postal_requis
        if not envoi_postal_requis:
            del self.fields["envoi_postal_confirme"]

    def clean(self):
        donnees = super().clean()
        if self.envoi_postal_requis and not donnees.get("envoi_postal_confirme"):
            raise forms.ValidationError(
                "Le contrat exige un envoi papier ou recommandé. Confirmez l'envoi postal pour marquer la remise."
            )
        return donnees


class RejetForm(forms.Form):
    motif = forms.CharField(label="Motif du rejet", widget=forms.Textarea(attrs={"rows": 3}))
