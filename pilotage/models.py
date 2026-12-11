"""Modèle de données de la bêta.

Principes retenus :
- tout appartient à une Organisation (préparation du multi-organisations) ;
- un Contrat porte des Obligations ;
- une Obligation (ponctuelle ou périodique) génère des Échéances ;
- une Échéance reçoit des Pièces et suit quatre états visibles :
  à venir, à traiter, remis, en retard ou rejeté ;
- chaque action significative est tracée dans le Journal.
"""

import calendar
from datetime import date, timedelta

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

HORIZON_GENERATION_ANNEES = 5


def ajouter_mois(d, mois):
    """Ajoute un nombre de mois à une date, en ramenant au dernier jour du mois si besoin."""
    m = d.month - 1 + mois
    annee = d.year + m // 12
    mois_final = m % 12 + 1
    jour = min(d.day, calendar.monthrange(annee, mois_final)[1])
    return date(annee, mois_final, jour)


class Organisation(models.Model):
    class Nature(models.TextChoices):
        TITULAIRE = "titulaire", "Titulaire de contrats"
        AUTORITE = "autorite", "Autorité concédante"
        MIXTE = "mixte", "Titulaire et gestionnaire domanial"

    nom = models.CharField(max_length=200)
    siret = models.CharField("SIRET", max_length=14, blank=True)
    nature = models.CharField(max_length=20, choices=Nature.choices, default=Nature.TITULAIRE)
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nom"]

    def __str__(self):
        return self.nom


class Membre(models.Model):
    class Role(models.TextChoices):
        ADMIN = "admin", "Administrateur"
        CONTRIBUTEUR = "contributeur", "Contributeur"
        LECTEUR = "lecteur", "Lecteur"

    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="adhesions")
    organisation = models.ForeignKey(Organisation, on_delete=models.CASCADE, related_name="membres")
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.CONTRIBUTEUR)

    class Meta:
        unique_together = [("utilisateur", "organisation")]

    def __str__(self):
        return f"{self.utilisateur} · {self.organisation} ({self.get_role_display()})"

    @property
    def peut_modifier(self):
        return self.role in (self.Role.ADMIN, self.Role.CONTRIBUTEUR)

    @property
    def est_admin(self):
        return self.role == self.Role.ADMIN


class Contrat(models.Model):
    class Type(models.TextChoices):
        CONCESSION = "concession", "Concession"
        AOT = "aot", "Autorisation d'occupation temporaire"
        CONVENTION = "convention", "Convention d'occupation"
        AUTRE = "autre", "Autre contrat"

    class Role(models.TextChoices):
        TITULAIRE = "titulaire", "Titulaire"
        AUTORITE = "autorite", "Autorité concédante"

    class Statut(models.TextChoices):
        PREPARATION = "preparation", "En cours d'intégration"
        ACTIF = "actif", "En exécution"
        ECHU = "echu", "Échu"

    organisation = models.ForeignKey(Organisation, on_delete=models.CASCADE, related_name="contrats")
    intitule = models.CharField("Intitulé", max_length=255)
    reference = models.CharField("Référence", max_length=100, blank=True)
    type_contrat = models.CharField("Type", max_length=20, choices=Type.choices, default=Type.CONCESSION)
    role_organisation = models.CharField(
        "Notre rôle", max_length=20, choices=Role.choices, default=Role.TITULAIRE
    )
    autorite = models.CharField("Autorité concédante", max_length=255)
    titulaire = models.CharField("Titulaire", max_length=255)
    objet = models.TextField(blank=True)
    sites = models.CharField("Site(s)", max_length=255, blank=True)
    date_signature = models.DateField("Date de signature", null=True, blank=True)
    date_effet = models.DateField("Date d'effet", null=True, blank=True)
    date_fin = models.DateField("Date d'échéance du contrat", null=True, blank=True)
    remise_electronique = models.BooleanField(
        "Remise électronique admise par le contrat",
        default=True,
        help_text="Décochez si le contrat exige un envoi papier ou en recommandé.",
    )
    statut = models.CharField(max_length=20, choices=Statut.choices, default=Statut.ACTIF)
    notes = models.TextField(blank=True)
    cree_le = models.DateTimeField(auto_now_add=True)
    modifie_le = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["intitule"]

    def __str__(self):
        return self.intitule

    def get_absolute_url(self):
        return reverse("contrat_detail", args=[self.pk])

    @property
    def cocontractant(self):
        return self.autorite if self.role_organisation == self.Role.TITULAIRE else self.titulaire

    def echeances(self):
        return Echeance.objects.filter(obligation__contrat=self, obligation__active=True)

    def sante(self, aujourd_hui=None):
        return calculer_sante(self.echeances(), aujourd_hui)


def document_upload_to(instance, filename):
    return f"org_{instance.contrat.organisation_id}/contrat_{instance.contrat_id}/documents/{filename}"


class DocumentContractuel(models.Model):
    """Contrat initial, annexes et avenants : la famille contractuelle."""

    class Nature(models.TextChoices):
        CONTRAT = "contrat", "Contrat"
        ANNEXE = "annexe", "Annexe"
        AVENANT = "avenant", "Avenant"
        AUTRE = "autre", "Autre"

    contrat = models.ForeignKey(Contrat, on_delete=models.CASCADE, related_name="documents")
    nature = models.CharField(max_length=20, choices=Nature.choices, default=Nature.ANNEXE)
    titre = models.CharField(max_length=255)
    numero = models.CharField("Numéro", max_length=50, blank=True)
    date_document = models.DateField("Date", null=True, blank=True)
    fichier = models.FileField(upload_to=document_upload_to)
    depose_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    depose_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nature", "date_document", "titre"]

    def __str__(self):
        return self.titre


class Obligation(models.Model):
    class Categorie(models.TextChoices):
        RAPPORT = "rapport", "Rapport annuel et comptes rendus"
        REDEVANCE = "redevance", "Redevance et paiements"
        GARANTIE = "garantie", "Garanties et assurances"
        INVESTISSEMENT = "investissement", "Investissements et travaux"
        ENTRETIEN = "entretien", "Entretien et maintenance"
        SURETE = "surete", "Sûreté et sécurité"
        ENVIRONNEMENT = "environnement", "Environnement"
        TRAFIC = "trafic", "Trafic et statistiques"
        INFORMATION = "information", "Information du cocontractant"
        AUTORISATION = "autorisation", "Autorisation préalable"
        TARIFS = "tarifs", "Tarifs et conditions d'usage"
        AUTRE = "autre", "Autre"

    class Debiteur(models.TextChoices):
        TITULAIRE = "titulaire", "Titulaire"
        AUTORITE = "autorite", "Autorité concédante"

    class Periodicite(models.TextChoices):
        PONCTUELLE = "ponctuelle", "Ponctuelle"
        MENSUELLE = "mensuelle", "Mensuelle"
        TRIMESTRIELLE = "trimestrielle", "Trimestrielle"
        SEMESTRIELLE = "semestrielle", "Semestrielle"
        ANNUELLE = "annuelle", "Annuelle"

    PAS_MOIS = {"mensuelle": 1, "trimestrielle": 3, "semestrielle": 6, "annuelle": 12}

    class Effort(models.TextChoices):
        FAIBLE = "faible", "Faible (alerte 15 jours avant)"
        MOYEN = "moyen", "Moyen (alerte 30 jours avant)"
        FORT = "fort", "Fort (alerte 90 jours avant)"

    PREAVIS_PAR_EFFORT = {"faible": 15, "moyen": 30, "fort": 90}

    class Source(models.TextChoices):
        MANUELLE = "manuelle", "Saisie manuelle"
        CATALOGUE = "catalogue", "Données de démonstration"
        EXTRACTION = "extraction", "Extraction automatique"

    contrat = models.ForeignKey(Contrat, on_delete=models.CASCADE, related_name="obligations")
    intitule = models.CharField("Intitulé", max_length=255)
    article = models.CharField("Article(s) du contrat", max_length=100, blank=True)
    categorie = models.CharField("Catégorie", max_length=30, choices=Categorie.choices, default=Categorie.AUTRE)
    debiteur = models.CharField("Qui doit fournir", max_length=20, choices=Debiteur.choices, default=Debiteur.TITULAIRE)
    description = models.TextField(blank=True)
    pieces_attendues = models.TextField("Pièces attendues", blank=True, help_text="Une pièce par ligne.")
    periodicite = models.CharField("Périodicité", max_length=20, choices=Periodicite.choices, default=Periodicite.ANNUELLE)
    premiere_echeance = models.DateField("Première échéance")
    fin_recurrence = models.DateField(
        "Dernière échéance possible", null=True, blank=True, help_text="Par défaut, la fin du contrat."
    )
    effort = models.CharField("Effort de préparation", max_length=10, choices=Effort.choices, default=Effort.MOYEN)
    penalite = models.CharField("Pénalité en cas de manquement", max_length=255, blank=True)
    responsable = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="obligations_suivies"
    )
    active = models.BooleanField(default=True)
    source = models.CharField(max_length=20, choices=Source.choices, default=Source.MANUELLE)
    a_verifier = models.BooleanField(
        "À vérifier", default=False, help_text="Obligation non encore rapprochée du texte signé."
    )
    cree_par = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    cree_le = models.DateTimeField(auto_now_add=True)
    modifie_le = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["categorie", "intitule"]

    def __str__(self):
        return self.intitule

    def get_absolute_url(self):
        return reverse("obligation_detail", args=[self.pk])

    @property
    def preavis_jours(self):
        return self.PREAVIS_PAR_EFFORT.get(self.effort, 30)

    @property
    def liste_pieces_attendues(self):
        return [ligne.strip(" -•\t") for ligne in self.pieces_attendues.splitlines() if ligne.strip()]

    def dates_theoriques(self, horizon=None):
        """Dates d'échéance théoriques, bornées par la fin de récurrence, la fin du contrat et l'horizon."""
        horizon = horizon or ajouter_mois(timezone.localdate(), 12 * HORIZON_GENERATION_ANNEES)
        limites = [horizon]
        if self.fin_recurrence:
            limites.append(self.fin_recurrence)
        if self.contrat.date_fin:
            limites.append(self.contrat.date_fin)
        borne = min(limites)
        if self.periodicite == self.Periodicite.PONCTUELLE:
            return [self.premiere_echeance]
        pas = self.PAS_MOIS[self.periodicite]
        dates, n = [], 0
        while True:
            d = ajouter_mois(self.premiere_echeance, pas * n)
            if d > borne:
                break
            dates.append(d)
            n += 1
        return dates

    def generer_echeances(self):
        """Crée les échéances manquantes et retire les échéances futures devenues sans objet.

        Une échéance déjà traitée (remise, rejet, pièces déposées) n'est jamais supprimée.
        """
        attendues = set(self.dates_theoriques())
        existantes = {e.date_echeance: e for e in self.echeances.all()}
        for d in sorted(attendues - existantes.keys()):
            Echeance.objects.create(obligation=self, date_echeance=d)
        for d, e in existantes.items():
            if d not in attendues and e.statut == Echeance.Statut.EN_ATTENTE and not e.pieces.exists():
                e.delete()


class Echeance(models.Model):
    class Statut(models.TextChoices):
        EN_ATTENTE = "en_attente", "En attente"
        REMIS = "remis", "Remis"
        REJETE = "rejete", "Rejeté"
        SANS_OBJET = "sans_objet", "Sans objet"

    obligation = models.ForeignKey(Obligation, on_delete=models.CASCADE, related_name="echeances")
    date_echeance = models.DateField("Échéance")
    statut = models.CharField(max_length=20, choices=Statut.choices, default=Statut.EN_ATTENTE)
    remis_le = models.DateTimeField(null=True, blank=True)
    remis_par = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    commentaire = models.TextField(blank=True)

    class Meta:
        ordering = ["date_echeance"]
        unique_together = [("obligation", "date_echeance")]

    def __str__(self):
        return f"{self.obligation} · {self.date_echeance:%d/%m/%Y}"

    def get_absolute_url(self):
        return reverse("echeance_detail", args=[self.pk])

    @property
    def contrat(self):
        return self.obligation.contrat

    def etat(self, aujourd_hui=None):
        """État affiché : a_venir, a_traiter, remis, retard, rejete, sans_objet."""
        aujourd_hui = aujourd_hui or timezone.localdate()
        if self.statut == self.Statut.REMIS:
            return "remis"
        if self.statut == self.Statut.REJETE:
            return "rejete"
        if self.statut == self.Statut.SANS_OBJET:
            return "sans_objet"
        if self.date_echeance < aujourd_hui:
            return "retard"
        if self.date_echeance - timedelta(days=self.obligation.preavis_jours) <= aujourd_hui:
            return "a_traiter"
        return "a_venir"

    LIBELLES_ETAT = {
        "a_venir": "À venir",
        "a_traiter": "À traiter",
        "remis": "Remis",
        "retard": "En retard",
        "rejete": "Rejeté",
        "sans_objet": "Sans objet",
    }

    @property
    def etat_courant(self):
        return self.etat()

    @property
    def libelle_etat(self):
        return self.LIBELLES_ETAT[self.etat()]

    @property
    def jours_restants(self):
        return (self.date_echeance - timezone.localdate()).days

    @property
    def remis_en_retard(self):
        return bool(self.remis_le and timezone.localtime(self.remis_le).date() > self.date_echeance)


def piece_upload_to(instance, filename):
    contrat = instance.echeance.obligation.contrat
    return f"org_{contrat.organisation_id}/contrat_{contrat.pk}/echeance_{instance.echeance_id}/{filename}"


class Piece(models.Model):
    echeance = models.ForeignKey(Echeance, on_delete=models.CASCADE, related_name="pieces")
    fichier = models.FileField(upload_to=piece_upload_to)
    nom = models.CharField(max_length=255)
    depose_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    depose_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["depose_le"]

    def __str__(self):
        return self.nom


class Evenement(models.Model):
    """Journal horodaté des actions, exportable : sert de preuve en cas de contestation."""

    contrat = models.ForeignKey(Contrat, on_delete=models.CASCADE, related_name="evenements")
    echeance = models.ForeignKey(Echeance, null=True, blank=True, on_delete=models.SET_NULL, related_name="evenements")
    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    horodatage = models.DateTimeField(default=timezone.now)
    action = models.CharField(max_length=100)
    detail = models.TextField(blank=True)

    class Meta:
        ordering = ["-horodatage"]

    def __str__(self):
        return f"{self.horodatage:%d/%m/%Y %H:%M} {self.action}"


def journaliser(contrat, utilisateur, action, detail="", echeance=None):
    return Evenement.objects.create(
        contrat=contrat, utilisateur=utilisateur, action=action, detail=detail, echeance=echeance
    )


PALIERS_SANTE = [
    (95, "conforme", "Conforme"),
    (80, "vigilance", "Vigilance"),
    (60, "risque", "À risque"),
    (0, "critique", "Critique"),
]


def calculer_sante(echeances, aujourd_hui=None):
    """Score de conformité sur les douze derniers mois.

    Part des échéances échues qui ont été remises (une remise tardive compte pour moitié).
    Les échéances rejetées ou en retard comptent pour zéro.
    """
    aujourd_hui = aujourd_hui or timezone.localdate()
    debut = aujourd_hui - timedelta(days=365)
    echues = [
        e
        for e in echeances.select_related("obligation")
        if debut <= e.date_echeance < aujourd_hui and e.statut != Echeance.Statut.SANS_OBJET
    ]
    a_traiter = [e for e in echeances.select_related("obligation") if e.etat(aujourd_hui) == "a_traiter"]
    if not echues:
        return {
            "score": None,
            "palier": "neutre",
            "libelle": "Non évalué",
            "echues": 0,
            "retards": 0,
            "rejets": 0,
            "a_traiter": len(a_traiter),
        }
    points = 0.0
    retards = rejets = 0
    for e in echues:
        if e.statut == Echeance.Statut.REMIS:
            points += 0.5 if e.remis_en_retard else 1
        elif e.statut == Echeance.Statut.REJETE:
            rejets += 1
        else:
            retards += 1
    score = round(100 * points / len(echues))
    for seuil, code, libelle in PALIERS_SANTE:
        if score >= seuil:
            break
    return {
        "score": score,
        "palier": code,
        "libelle": libelle,
        "echues": len(echues),
        "retards": retards,
        "rejets": rejets,
        "a_traiter": len(a_traiter),
    }


class CodeConnexion(models.Model):
    """Code à usage unique envoyé par courriel pour se connecter.

    Le code n'est jamais stocké en clair : seule son empreinte HMAC est conservée.
    """

    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="codes_connexion")
    empreinte = models.CharField(max_length=64)
    cree_le = models.DateTimeField(default=timezone.now)
    expire_le = models.DateTimeField()
    tentatives = models.PositiveSmallIntegerField(default=0)
    utilise_le = models.DateTimeField(null=True, blank=True)
    invalide = models.BooleanField(default=False)
    adresse_ip = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ["-cree_le"]
        indexes = [models.Index(fields=["adresse_ip", "cree_le"])]

    def __str__(self):
        return f"Code de {self.utilisateur} du {self.cree_le:%d/%m/%Y %H:%M}"

    @property
    def utilisable(self):
        return not self.invalide and self.utilise_le is None and timezone.now() < self.expire_le
