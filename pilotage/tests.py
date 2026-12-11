import shutil
import tempfile
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone

from .models import CodeConnexion, Contrat, Echeance, Evenement, Membre, Obligation, Organisation, ajouter_mois, calculer_sante

MEDIA_TEST = tempfile.mkdtemp()


def creer_contexte(nom_org="SPC Test", role=Membre.Role.ADMIN, username="matthieu"):
    org = Organisation.objects.create(nom=nom_org)
    user = get_user_model().objects.create_user(username=username, email=f"{username}@exemple.fr")
    Membre.objects.create(utilisateur=user, organisation=org, role=role)
    contrat = Contrat.objects.create(
        organisation=org, intitule=f"Concession {nom_org}", autorite="Syndicat", titulaire=nom_org
    )
    return org, user, contrat


class DatesTests(TestCase):
    def test_ajouter_mois_ramene_au_dernier_jour(self):
        self.assertEqual(ajouter_mois(date(2027, 1, 31), 1), date(2027, 2, 28))
        self.assertEqual(ajouter_mois(date(2027, 11, 30), 3), date(2028, 2, 29))
        self.assertEqual(ajouter_mois(date(2027, 6, 1), 12), date(2028, 6, 1))

    def test_generation_bornee_par_fin_de_contrat(self):
        _, _, contrat = creer_contexte()
        contrat.date_fin = date(2029, 12, 31)
        contrat.save()
        o = Obligation.objects.create(
            contrat=contrat, intitule="Rapport", periodicite="annuelle", premiere_echeance=date(2027, 6, 1)
        )
        o.generer_echeances()
        self.assertEqual(
            list(o.echeances.values_list("date_echeance", flat=True)),
            [date(2027, 6, 1), date(2028, 6, 1), date(2029, 6, 1)],
        )

    def test_regeneration_conserve_les_echeances_traitees(self):
        _, _, contrat = creer_contexte()
        o = Obligation.objects.create(
            contrat=contrat, intitule="Stats", periodicite="mensuelle", premiere_echeance=date(2027, 1, 15)
        )
        o.generer_echeances()
        premiere = o.echeances.first()
        premiere.statut = Echeance.Statut.REMIS
        premiere.save()
        o.premiere_echeance = date(2027, 1, 20)
        o.save()
        o.generer_echeances()
        self.assertTrue(o.echeances.filter(pk=premiere.pk).exists())
        self.assertTrue(o.echeances.filter(date_echeance=date(2027, 1, 20)).exists())
        self.assertFalse(o.echeances.filter(date_echeance=date(2027, 2, 15)).exists())


class EtatsEtSanteTests(TestCase):
    def setUp(self):
        _, _, self.contrat = creer_contexte()
        self.o = Obligation.objects.create(
            contrat=self.contrat, intitule="Assurance", periodicite="ponctuelle",
            premiere_echeance=date(2027, 1, 31), effort="moyen",
        )
        self.o.generer_echeances()
        self.e = self.o.echeances.get()

    def test_etats_selon_la_date(self):
        self.assertEqual(self.e.etat(date(2026, 12, 1)), "a_venir")
        self.assertEqual(self.e.etat(date(2027, 1, 5)), "a_traiter")
        self.assertEqual(self.e.etat(date(2027, 2, 1)), "retard")
        self.e.statut = Echeance.Statut.REMIS
        self.assertEqual(self.e.etat(date(2027, 2, 1)), "remis")

    def test_sante(self):
        apres = date(2027, 2, 15)
        self.assertEqual(calculer_sante(self.contrat.echeances(), apres)["palier"], "critique")
        self.e.statut = Echeance.Statut.REMIS
        self.e.remis_le = timezone.make_aware(timezone.datetime(2027, 1, 30, 10))
        self.e.save()
        s = calculer_sante(self.contrat.echeances(), apres)
        self.assertEqual((s["score"], s["palier"]), (100, "conforme"))
        self.assertIsNone(calculer_sante(self.contrat.echeances(), date(2026, 12, 1))["score"])


@override_settings(MEDIA_ROOT=MEDIA_TEST, DEBUG=True)
class VuesTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_TEST, ignore_errors=True)

    def setUp(self):
        self.org, self.user, self.contrat = creer_contexte()
        self.client.force_login(self.user)
        self.o = Obligation.objects.create(
            contrat=self.contrat, intitule="Rapport annuel", categorie="rapport",
            periodicite="annuelle", premiere_echeance=timezone.localdate() + timedelta(days=20),
            pieces_attendues="Comptes\nStatistiques",
        )
        self.o.generer_echeances()
        self.e = self.o.echeances.first()

    def test_connexion_obligatoire(self):
        self.client.logout()
        r = self.client.get("/")
        self.assertRedirects(r, "/connexion/?next=/", fetch_redirect_response=False)
        self.assertEqual(self.client.get("/sante/").status_code, 200)

    def test_pages_principales(self):
        for url in ["/", "/contrats/", f"/contrats/{self.contrat.pk}/", f"/obligations/{self.o.pk}/",
                    f"/echeances/{self.e.pk}/", "/calendrier/", f"/contrats/{self.contrat.pk}/journal.csv"]:
            self.assertEqual(self.client.get(url).status_code, 200, url)
        self.assertContains(self.client.get("/"), "Rapport annuel")

    def test_isolation_entre_organisations(self):
        _, _, autre_contrat = creer_contexte("Autre SA", username="autre")
        self.assertEqual(self.client.get(f"/contrats/{autre_contrat.pk}/").status_code, 404)
        self.assertNotContains(self.client.get("/contrats/"), "Autre SA")

    def test_creation_obligation_genere_les_echeances(self):
        r = self.client.post(f"/contrats/{self.contrat.pk}/obligations/nouvelle/", {
            "intitule": "Statistiques", "categorie": "trafic", "debiteur": "titulaire",
            "periodicite": "trimestrielle", "premiere_echeance": "2027-03-31", "effort": "faible", "active": "on",
        })
        o = Obligation.objects.get(intitule="Statistiques")
        self.assertRedirects(r, f"/obligations/{o.pk}/", fetch_redirect_response=False)
        self.assertGreater(o.echeances.count(), 4)

    def test_depot_remise_rejet(self):
        url = f"/echeances/{self.e.pk}/"
        f = SimpleUploadedFile("comptes.pdf", b"%PDF-1.4 test", content_type="application/pdf")
        self.client.post(url, {"action": "deposer", "fichiers": [f]})
        self.assertEqual(self.e.pieces.count(), 1)
        piece = self.e.pieces.get()
        self.assertEqual(self.client.get(f"/pieces/{piece.pk}/").status_code, 200)

        self.client.post(url, {"action": "remettre"})
        self.e.refresh_from_db()
        self.assertEqual(self.e.statut, Echeance.Statut.REMIS)

        self.client.post(url, {"action": "rejeter", "motif": "Comptes non certifiés"})
        self.e.refresh_from_db()
        self.assertEqual(self.e.etat(), "rejete")
        actions = list(Evenement.objects.filter(echeance=self.e).values_list("action", flat=True))
        self.assertIn("Rejet enregistré", actions)

    def test_fichier_refuse(self):
        f = SimpleUploadedFile("script.exe", b"MZ", content_type="application/octet-stream")
        self.client.post(f"/echeances/{self.e.pk}/", {"action": "deposer", "fichiers": [f]})
        self.assertEqual(self.e.pieces.count(), 0)

    def test_envoi_postal_exige_confirmation(self):
        self.contrat.remise_electronique = False
        self.contrat.save()
        url = f"/echeances/{self.e.pk}/"
        self.assertContains(self.client.get(url), "Envoi postal obligatoire")
        self.client.post(url, {"action": "remettre"})
        self.e.refresh_from_db()
        self.assertEqual(self.e.statut, Echeance.Statut.EN_ATTENTE)
        self.client.post(url, {"action": "remettre", "envoi_postal_confirme": "on"})
        self.e.refresh_from_db()
        self.assertEqual(self.e.statut, Echeance.Statut.REMIS)

    def test_lecteur_ne_peut_pas_modifier(self):
        lecteur = get_user_model().objects.create_user(username="lecteur", email="lecteur@exemple.fr")
        Membre.objects.create(utilisateur=lecteur, organisation=self.org, role=Membre.Role.LECTEUR)
        self.client.force_login(lecteur)
        self.assertEqual(self.client.get(f"/contrats/{self.contrat.pk}/").status_code, 200)
        self.assertEqual(self.client.get("/contrats/nouveau/").status_code, 403)
        self.client.post(f"/echeances/{self.e.pk}/", {"action": "remettre"})
        self.e.refresh_from_db()
        self.assertEqual(self.e.statut, Echeance.Statut.EN_ATTENTE)


class CommandesTests(TestCase):
    def test_creer_admin_puis_donnees_demo(self):
        from django.core.management import call_command

        call_command("creer_admin", email="Matthieu@Exemple.fr", stdout=open("/dev/null", "w"))
        u = get_user_model().objects.get()
        self.assertEqual(u.email, "matthieu@exemple.fr")
        self.assertFalse(u.has_usable_password())
        call_command("donnees_demo", stdout=open("/dev/null", "w"))
        call_command("donnees_demo", stdout=open("/dev/null", "w"))
        self.assertEqual(Contrat.objects.count(), 1)
        self.assertTrue(Obligation.objects.filter(a_verifier=True).exists())


@override_settings(DEBUG=True, EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class ConnexionParCodeTests(TestCase):
    def setUp(self):
        self.org, self.user, _ = creer_contexte()

    def _code_du_dernier_courriel(self):
        import re

        return re.search(r"est : ([0-9 ]+)", mail.outbox[-1].body).group(1).replace(" ", "")

    def test_parcours_complet(self):
        r = self.client.post("/connexion/", {"email": "MATTHIEU@exemple.fr", "next": "/calendrier/"})
        self.assertRedirects(r, "/connexion/code/", fetch_redirect_response=False)
        self.assertEqual(len(mail.outbox), 1)
        code = self._code_du_dernier_courriel()
        self.assertEqual(len(code), 8)
        enregistrement = CodeConnexion.objects.get()
        self.assertNotIn(code, enregistrement.empreinte)
        r = self.client.post("/connexion/code/", {"code": f"{code[:4]} {code[4:]}"})
        self.assertRedirects(r, "/calendrier/", fetch_redirect_response=False)
        self.assertEqual(self.client.get("/").status_code, 200)
        # Le code ne sert qu'une fois.
        self.client.logout()
        self.client.post("/connexion/", {"email": "matthieu@exemple.fr"})
        self.client.post("/connexion/code/", {"code": code})
        self.assertEqual(self.client.get("/").status_code, 302)

    def test_adresse_inconnue_meme_reponse_sans_courriel(self):
        r = self.client.post("/connexion/", {"email": "inconnu@exemple.fr"})
        self.assertRedirects(r, "/connexion/code/", fetch_redirect_response=False)
        self.assertEqual(len(mail.outbox), 0)

    def test_cinq_essais_puis_code_invalide(self):
        self.client.post("/connexion/", {"email": "matthieu@exemple.fr"})
        code = self._code_du_dernier_courriel()
        faux = "00000000" if code != "00000000" else "11111111"
        for _ in range(5):
            self.client.post("/connexion/code/", {"code": faux})
        self.client.post("/connexion/code/", {"code": code})
        self.assertEqual(self.client.get("/").status_code, 302)
        self.assertTrue(CodeConnexion.objects.get().invalide)

    def test_code_expire(self):
        self.client.post("/connexion/", {"email": "matthieu@exemple.fr"})
        code = self._code_du_dernier_courriel()
        CodeConnexion.objects.update(expire_le=timezone.now() - timedelta(seconds=1))
        self.client.post("/connexion/code/", {"code": code})
        self.assertEqual(self.client.get("/").status_code, 302)

    def test_nouveau_code_invalide_le_precedent(self):
        self.client.post("/connexion/", {"email": "matthieu@exemple.fr"})
        ancien = self._code_du_dernier_courriel()
        self.client.post("/connexion/", {"email": "matthieu@exemple.fr"})
        nouveau = self._code_du_dernier_courriel()
        if ancien != nouveau:
            self.client.post("/connexion/code/", {"code": ancien})
            self.assertEqual(self.client.get("/").status_code, 302)
        self.client.post("/connexion/code/", {"code": nouveau})
        self.assertEqual(self.client.get("/").status_code, 200)

    def test_limite_de_demandes(self):
        for _ in range(5):
            self.client.post("/connexion/", {"email": "matthieu@exemple.fr"})
        r = self.client.post("/connexion/", {"email": "matthieu@exemple.fr"})
        self.assertContains(r, "Trop de demandes")
        self.assertEqual(len(mail.outbox), 5)

    def test_compte_desactive(self):
        self.user.is_active = False
        self.user.save()
        self.client.post("/connexion/", {"email": "matthieu@exemple.fr"})
        self.assertEqual(len(mail.outbox), 0)

    def test_redirection_externe_refusee(self):
        self.client.post("/connexion/", {"email": "matthieu@exemple.fr", "next": "https://pirate.exemple/"})
        r = self.client.post("/connexion/code/", {"code": self._code_du_dernier_courriel()})
        self.assertEqual(r.url, "/")

    def test_administration_passe_par_le_code(self):
        r = self.client.get("/admin/")
        self.assertTrue(r.url.startswith("/admin/login/"))
        r = self.client.get(r.url)
        self.assertTrue(r.url.startswith("/connexion/?next="))

    def test_commande_de_secours(self):
        from io import StringIO

        from django.core.management import call_command

        sortie = StringIO()
        call_command("code_connexion", "matthieu@exemple.fr", stdout=sortie)
        code = sortie.getvalue().split(" : ")[1].split()[0]
        self.assertEqual(len(mail.outbox), 0)
        session = self.client.session
        session["connexion_email"] = "matthieu@exemple.fr"
        session.save()
        self.client.post("/connexion/code/", {"code": code})
        self.assertEqual(self.client.get("/").status_code, 200)


@override_settings(DEBUG=True, EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class UtilisateursTests(TestCase):
    def setUp(self):
        self.org, self.admin, _ = creer_contexte()
        self.client.force_login(self.admin)

    def test_creation_utilisateur_et_invitation(self):
        r = self.client.post("/utilisateurs/", {"email": "Clarisse@Exemple.fr", "prenom": "Clarisse", "nom": "C", "role": "contributeur"})
        self.assertRedirects(r, "/utilisateurs/", fetch_redirect_response=False)
        u = get_user_model().objects.get(email="clarisse@exemple.fr")
        self.assertFalse(u.has_usable_password())
        self.assertEqual(Membre.objects.get(utilisateur=u).role, "contributeur")
        self.assertIn("/connexion/", mail.outbox[0].body)

    def test_utilisateur_existant_rattache_a_une_seconde_organisation(self):
        autre_org, autre, _ = creer_contexte("Autre SA", username="vero")
        self.client.post("/utilisateurs/", {"email": "vero@exemple.fr", "role": "lecteur"})
        self.assertEqual(autre.adhesions.count(), 2)
        self.assertEqual(get_user_model().objects.filter(email__iexact="vero@exemple.fr").count(), 1)

    def test_dernier_admin_protege(self):
        membre = Membre.objects.get(utilisateur=self.admin)
        self.client.post(f"/utilisateurs/{membre.pk}/", {"email": "matthieu@exemple.fr", "role": "lecteur"})
        membre.refresh_from_db()
        self.assertEqual(membre.role, "admin")
        self.client.post(f"/utilisateurs/{membre.pk}/retirer/")
        self.assertTrue(Membre.objects.filter(pk=membre.pk).exists())

    def test_reserve_aux_administrateurs(self):
        contributeur = get_user_model().objects.create_user(username="c", email="c@exemple.fr")
        Membre.objects.create(utilisateur=contributeur, organisation=self.org, role="contributeur")
        self.client.force_login(contributeur)
        self.assertEqual(self.client.get("/utilisateurs/").status_code, 403)

    def test_pas_d_acces_aux_membres_d_une_autre_organisation(self):
        _, autre, _ = creer_contexte("Autre SA", username="autre")
        m = Membre.objects.get(utilisateur=autre)
        self.assertEqual(self.client.get(f"/utilisateurs/{m.pk}/").status_code, 404)
