"""Données provisoires pour démarrer le pilotage du contrat SPC Côte d'Albâtre.

Ces données sont un squelette : elles seront remplacées ou complétées après
l'intégration du contrat signé, de ses annexes et de ses avenants.
Toutes les obligations sont marquées « à vérifier ».
"""

from datetime import date

from django.core.management.base import BaseCommand, CommandError

from pilotage.models import Contrat, Obligation, Organisation, journaliser

REFERENCE = "SMPSM-COMMERCE-FECAMP-LETREPORT"

PIECES_RAPPORT = """Comptes annuels de l'exercice certifiés
Compte rendu financier de la concession
Compte rendu technique (exploitation, entretien, travaux)
Statistiques de trafic par port
État des investissements réalisés et programmés
Inventaire des biens de retour et de reprise
Attestations d'assurance en cours de validité
Analyse de la qualité du service et des réclamations
Évolution des tarifs et conditions d'usage"""

OBLIGATIONS = [
    {
        "intitule": "Rapport annuel du concessionnaire (exercice N-1)",
        "categorie": Obligation.Categorie.RAPPORT,
        "periodicite": Obligation.Periodicite.ANNUELLE,
        "premiere_echeance": date(2027, 6, 1),
        "effort": Obligation.Effort.FORT,
        "article": "À préciser ; CCP L3131-5, R3131-2 à R3131-4",
        "penalite": "Pénalités de l'article 48 (montants à reprendre du contrat signé)",
        "pieces_attendues": PIECES_RAPPORT,
        "description": "Rapport remis à l'autorité concédante avant le 1er juin de chaque année.",
    },
    {
        "intitule": "Statistiques mensuelles de trafic par port",
        "categorie": Obligation.Categorie.TRAFIC,
        "periodicite": Obligation.Periodicite.MENSUELLE,
        "premiere_echeance": date(2027, 1, 15),
        "effort": Obligation.Effort.FAIBLE,
        "pieces_attendues": "Statistiques Fécamp\nStatistiques Le Tréport",
    },
    {
        "intitule": "Tableau de pilotage mensuel",
        "categorie": Obligation.Categorie.INFORMATION,
        "periodicite": Obligation.Periodicite.MENSUELLE,
        "premiere_echeance": date(2027, 1, 20),
        "effort": Obligation.Effort.FAIBLE,
        "description": "Tableau de bord mensuel, réutilisé pour le rapport annuel.",
    },
    {
        "intitule": "Attestations d'assurance",
        "categorie": Obligation.Categorie.GARANTIE,
        "periodicite": Obligation.Periodicite.ANNUELLE,
        "premiere_echeance": date(2027, 1, 31),
        "effort": Obligation.Effort.FAIBLE,
        "pieces_attendues": "Responsabilité civile\nDommages aux biens",
    },
    {
        "intitule": "Paiement de la redevance due à l'autorité concédante",
        "categorie": Obligation.Categorie.REDEVANCE,
        "periodicite": Obligation.Periodicite.ANNUELLE,
        "premiere_echeance": date(2027, 3, 31),
        "effort": Obligation.Effort.MOYEN,
        "description": "Périodicité et assiette à reprendre du contrat signé.",
    },
    {
        "intitule": "Programme prévisionnel d'investissements et de travaux",
        "categorie": Obligation.Categorie.INVESTISSEMENT,
        "periodicite": Obligation.Periodicite.ANNUELLE,
        "premiere_echeance": date(2027, 11, 30),
        "effort": Obligation.Effort.MOYEN,
    },
]


class Command(BaseCommand):
    help = "Crée le contrat SPC Côte d'Albâtre avec des obligations provisoires (idempotent)."

    def add_arguments(self, parser):
        parser.add_argument("--organisation", default="SPC Côte d'Albâtre")

    def handle(self, *args, **options):
        org = Organisation.objects.filter(nom=options["organisation"]).first()
        if org is None:
            raise CommandError("Organisation introuvable. Lancez d'abord la commande creer_admin.")
        contrat, cree = Contrat.objects.get_or_create(
            organisation=org,
            reference=REFERENCE,
            defaults={
                "intitule": "Concession des ports de commerce de Fécamp et du Tréport",
                "type_contrat": Contrat.Type.CONCESSION,
                "role_organisation": Contrat.Role.TITULAIRE,
                "autorite": "Syndicat mixte des ports de Seine-Maritime",
                "titulaire": "SPC Côte d'Albâtre SA",
                "sites": "Fécamp, Le Tréport",
                "objet": "Exploitation, entretien et développement des ports de commerce.",
                "remise_electronique": True,
                "statut": Contrat.Statut.PREPARATION,
                "notes": (
                    "Données provisoires créées pour démarrer la bêta. Dates, articles, "
                    "redevances et pénalités à reprendre du contrat signé, de ses annexes et avenants."
                ),
            },
        )
        if not cree:
            self.stdout.write("Contrat de démonstration déjà présent, rien à faire.")
            return
        for donnees in OBLIGATIONS:
            o = Obligation.objects.create(
                contrat=contrat, source=Obligation.Source.CATALOGUE, a_verifier=True, **donnees
            )
            o.generer_echeances()
        journaliser(contrat, None, "Création du contrat (données provisoires)")
        self.stdout.write(self.style.SUCCESS(f"Contrat créé avec {len(OBLIGATIONS)} obligations à vérifier."))
