import csv
import os
from collections import OrderedDict
from datetime import timedelta

from django.contrib import messages
from django.db.models import Count, Q
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.formats import date_format
from django.views.decorators.http import require_POST

from .forms import ContratForm, DepotPiecesForm, DocumentForm, ObligationForm, RejetForm, RemiseForm
from .models import (
    Contrat,
    DocumentContractuel,
    Echeance,
    Membre,
    Obligation,
    Piece,
    calculer_sante,
    journaliser,
)
from .organisation import CLE_SESSION, exiger_adhesion

ORDRE_URGENCE = {"retard": 0, "rejete": 1, "a_traiter": 2, "a_venir": 3, "remis": 4, "sans_objet": 5}


def sante(request):
    """Point de contrôle public pour l'hébergeur."""
    return HttpResponse("ok", content_type="text/plain")


def _echeances_org(organisation):
    return Echeance.objects.filter(
        obligation__contrat__organisation=organisation, obligation__active=True
    ).select_related("obligation", "obligation__contrat")


def tableau_de_bord(request):
    adhesion = exiger_adhesion(request)
    org = adhesion.organisation
    aujourd_hui = timezone.localdate()
    toutes = _echeances_org(org)

    contrats = []
    for c in org.contrats.exclude(statut=Contrat.Statut.ECHU):
        contrats.append({"contrat": c, "sante": c.sante(aujourd_hui)})

    ouvertes = toutes.filter(statut__in=[Echeance.Statut.EN_ATTENTE, Echeance.Statut.REJETE])
    alertes = [e for e in ouvertes if e.etat(aujourd_hui) in ("retard", "rejete")]
    alertes.sort(key=lambda e: e.date_echeance)

    prochaines = [
        e
        for e in toutes.filter(
            statut=Echeance.Statut.EN_ATTENTE,
            date_echeance__gte=aujourd_hui,
            date_echeance__lte=aujourd_hui + timedelta(days=30),
        )
    ]
    a_preparer = [
        e
        for e in toutes.filter(
            statut=Echeance.Statut.EN_ATTENTE,
            date_echeance__gt=aujourd_hui + timedelta(days=30),
            date_echeance__lte=aujourd_hui + timedelta(days=90),
        )
        if e.etat(aujourd_hui) == "a_traiter"
    ]

    rapports = []
    for e in toutes.filter(
        obligation__categorie=Obligation.Categorie.RAPPORT,
        statut=Echeance.Statut.EN_ATTENTE,
        date_echeance__gte=aujourd_hui,
    ).annotate(nb_pieces=Count("pieces")):
        attendues = len(e.obligation.liste_pieces_attendues)
        rapports.append({"echeance": e, "attendues": attendues, "deposees": e.nb_pieces})
    # Une seule ligne par obligation de rapport : la prochaine échéance.
    vus, rapports_uniques = set(), []
    for r in sorted(rapports, key=lambda r: r["echeance"].date_echeance):
        if r["echeance"].obligation_id not in vus:
            vus.add(r["echeance"].obligation_id)
            rapports_uniques.append(r)

    return render(
        request,
        "pilotage/tableau_de_bord.html",
        {
            "contrats": contrats,
            "sante_globale": calculer_sante(toutes, aujourd_hui),
            "alertes": alertes,
            "prochaines": prochaines,
            "a_preparer": a_preparer,
            "rapports": rapports_uniques,
            "aujourd_hui": aujourd_hui,
        },
    )


# Contrats -----------------------------------------------------------------


def contrats(request):
    adhesion = exiger_adhesion(request)
    q = request.GET.get("q", "").strip()
    liste = adhesion.organisation.contrats.annotate(nb_obligations=Count("obligations"))
    if q:
        liste = liste.filter(
            Q(intitule__icontains=q) | Q(reference__icontains=q) | Q(autorite__icontains=q)
            | Q(titulaire__icontains=q) | Q(sites__icontains=q)
        )
    lignes = [{"contrat": c, "sante": c.sante()} for c in liste]
    return render(request, "pilotage/contrats.html", {"lignes": lignes, "q": q})


def contrat_nouveau(request):
    adhesion = exiger_adhesion(request, modification=True)
    form = ContratForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        contrat = form.save(commit=False)
        contrat.organisation = adhesion.organisation
        contrat.save()
        journaliser(contrat, request.user, "Création du contrat")
        messages.success(request, "Contrat créé. Ajoutez maintenant ses obligations.")
        return redirect(contrat)
    return render(request, "pilotage/formulaire.html", {"form": form, "titre": "Nouveau contrat"})


def _contrat(request, pk, modification=False):
    adhesion = exiger_adhesion(request, modification=modification)
    return get_object_or_404(Contrat, pk=pk, organisation=adhesion.organisation)


def contrat_modifier(request, pk):
    contrat = _contrat(request, pk, modification=True)
    form = ContratForm(request.POST or None, instance=contrat)
    if request.method == "POST" and form.is_valid():
        form.save()
        for o in contrat.obligations.all():
            o.generer_echeances()
        journaliser(contrat, request.user, "Modification du contrat", ", ".join(form.changed_data))
        messages.success(request, "Contrat mis à jour.")
        return redirect(contrat)
    return render(
        request, "pilotage/formulaire.html", {"form": form, "titre": f"Modifier : {contrat}", "retour": contrat}
    )


def contrat_detail(request, pk):
    contrat = _contrat(request, pk)
    aujourd_hui = timezone.localdate()
    obligations = []
    for o in contrat.obligations.all():
        prochaine = o.echeances.exclude(statut__in=[Echeance.Statut.REMIS, Echeance.Statut.SANS_OBJET]).first()
        obligations.append({"obligation": o, "prochaine": prochaine})
    obligations.sort(key=lambda x: (not x["obligation"].active, x["prochaine"] is None, x["prochaine"].date_echeance if x["prochaine"] else aujourd_hui))
    return render(
        request,
        "pilotage/contrat_detail.html",
        {
            "contrat": contrat,
            "sante": contrat.sante(aujourd_hui),
            "obligations": obligations,
            "documents": contrat.documents.all(),
            "evenements": contrat.evenements.select_related("utilisateur", "echeance")[:15],
            "document_form": DocumentForm(),
        },
    )


@require_POST
def document_ajouter(request, pk):
    contrat = _contrat(request, pk, modification=True)
    form = DocumentForm(request.POST, request.FILES)
    if form.is_valid():
        doc = form.save(commit=False)
        doc.contrat = contrat
        doc.depose_par = request.user
        doc.save()
        journaliser(contrat, request.user, "Ajout d'un document contractuel", f"{doc.get_nature_display()} : {doc.titre}")
        messages.success(request, "Document ajouté.")
    else:
        for erreurs in form.errors.values():
            for e in erreurs:
                messages.error(request, e)
    return redirect(contrat)


def _servir_fichier(champ):
    try:
        return FileResponse(champ.open("rb"), as_attachment=False, filename=os.path.basename(champ.name))
    except FileNotFoundError:
        raise Http404("Fichier introuvable.")


def document_telecharger(request, pk):
    adhesion = exiger_adhesion(request)
    doc = get_object_or_404(DocumentContractuel, pk=pk, contrat__organisation=adhesion.organisation)
    return _servir_fichier(doc.fichier)


def journal_csv(request, pk):
    contrat = _contrat(request, pk)
    reponse = HttpResponse(content_type="text/csv; charset=utf-8")
    reponse["Content-Disposition"] = f'attachment; filename="journal-contrat-{contrat.pk}.csv"'
    reponse.write("﻿")
    w = csv.writer(reponse, delimiter=";")
    w.writerow(["Horodatage", "Utilisateur", "Action", "Obligation", "Échéance", "Détail"])
    for ev in contrat.evenements.select_related("utilisateur", "echeance__obligation").order_by("horodatage"):
        w.writerow([
            timezone.localtime(ev.horodatage).strftime("%d/%m/%Y %H:%M:%S"),
            ev.utilisateur.get_full_name() or ev.utilisateur.username if ev.utilisateur else "",
            ev.action,
            ev.echeance.obligation.intitule if ev.echeance else "",
            ev.echeance.date_echeance.strftime("%d/%m/%Y") if ev.echeance else "",
            ev.detail,
        ])
    return reponse


# Obligations --------------------------------------------------------------


def obligation_nouvelle(request, pk):
    contrat = _contrat(request, pk, modification=True)
    form = ObligationForm(request.POST or None, organisation=contrat.organisation)
    if request.method == "POST" and form.is_valid():
        o = form.save(commit=False)
        o.contrat = contrat
        o.cree_par = request.user
        o.save()
        o.generer_echeances()
        journaliser(contrat, request.user, "Ajout d'une obligation", o.intitule)
        messages.success(request, f"Obligation ajoutée, {o.echeances.count()} échéance(s) planifiée(s).")
        return redirect(o)
    return render(
        request,
        "pilotage/formulaire.html",
        {"form": form, "titre": f"Nouvelle obligation · {contrat}", "retour": contrat},
    )


def _obligation(request, pk, modification=False):
    adhesion = exiger_adhesion(request, modification=modification)
    return get_object_or_404(Obligation, pk=pk, contrat__organisation=adhesion.organisation)


def obligation_modifier(request, pk):
    o = _obligation(request, pk, modification=True)
    form = ObligationForm(request.POST or None, instance=o, organisation=o.contrat.organisation)
    if request.method == "POST" and form.is_valid():
        form.save()
        o.generer_echeances()
        journaliser(o.contrat, request.user, "Modification d'une obligation", f"{o.intitule} ({', '.join(form.changed_data)})")
        messages.success(request, "Obligation mise à jour.")
        return redirect(o)
    return render(request, "pilotage/formulaire.html", {"form": form, "titre": f"Modifier : {o}", "retour": o})


def obligation_detail(request, pk):
    o = _obligation(request, pk)
    echeances = o.echeances.annotate(nb_pieces=Count("pieces"))
    return render(request, "pilotage/obligation_detail.html", {"obligation": o, "echeances": echeances})


# Échéances ----------------------------------------------------------------


def echeance_detail(request, pk):
    adhesion = exiger_adhesion(request)
    e = get_object_or_404(
        Echeance.objects.select_related("obligation__contrat"), pk=pk, obligation__contrat__organisation=adhesion.organisation
    )
    contrat = e.obligation.contrat
    postal = not contrat.remise_electronique
    depot_form = DepotPiecesForm()
    remise_form = RemiseForm(envoi_postal_requis=postal)
    rejet_form = RejetForm()

    if request.method == "POST":
        if not adhesion.peut_modifier:
            messages.error(request, "Votre rôle ne permet que la consultation.")
            return redirect(e)
        action = request.POST.get("action")
        if action == "deposer":
            depot_form = DepotPiecesForm(request.POST, request.FILES)
            if depot_form.is_valid():
                for f in depot_form.cleaned_data["fichiers"]:
                    Piece.objects.create(echeance=e, fichier=f, nom=f.name, depose_par=request.user)
                noms = ", ".join(f.name for f in depot_form.cleaned_data["fichiers"])
                journaliser(contrat, request.user, "Dépôt de pièces", f"{noms}. {depot_form.cleaned_data['commentaire']}".strip(), e)
                messages.success(request, "Pièces déposées.")
                return redirect(e)
        elif action == "remettre":
            remise_form = RemiseForm(request.POST, envoi_postal_requis=postal)
            if remise_form.is_valid():
                e.statut = Echeance.Statut.REMIS
                e.remis_le = timezone.now()
                e.remis_par = request.user
                e.commentaire = remise_form.cleaned_data["commentaire"]
                e.save()
                detail = f"{e.pieces.count()} pièce(s)."
                if postal:
                    detail += " Envoi postal confirmé par l'utilisateur."
                if remise_form.cleaned_data["commentaire"]:
                    detail += f" {remise_form.cleaned_data['commentaire']}"
                journaliser(contrat, request.user, "Remise effectuée", detail, e)
                messages.success(request, "Échéance marquée comme remise.")
                return redirect(e)
        elif action == "rejeter":
            rejet_form = RejetForm(request.POST)
            if rejet_form.is_valid():
                e.statut = Echeance.Statut.REJETE
                e.commentaire = rejet_form.cleaned_data["motif"]
                e.save()
                journaliser(contrat, request.user, "Rejet enregistré", rejet_form.cleaned_data["motif"], e)
                messages.warning(request, "Rejet enregistré. L'échéance repasse en rouge.")
                return redirect(e)
        elif action in ("rouvrir", "sans_objet"):
            e.statut = Echeance.Statut.EN_ATTENTE if action == "rouvrir" else Echeance.Statut.SANS_OBJET
            if action == "rouvrir":
                e.remis_le = None
                e.remis_par = None
            e.save()
            libelle = "Échéance rouverte" if action == "rouvrir" else "Échéance déclarée sans objet"
            journaliser(contrat, request.user, libelle, "", e)
            messages.info(request, libelle + ".")
            return redirect(e)

    return render(
        request,
        "pilotage/echeance_detail.html",
        {
            "e": e,
            "contrat": contrat,
            "obligation": e.obligation,
            "pieces": e.pieces.select_related("depose_par"),
            "evenements": e.evenements.select_related("utilisateur"),
            "depot_form": depot_form,
            "remise_form": remise_form,
            "rejet_form": rejet_form,
            "envoi_postal": postal,
        },
    )


def piece_telecharger(request, pk):
    adhesion = exiger_adhesion(request)
    piece = get_object_or_404(Piece, pk=pk, echeance__obligation__contrat__organisation=adhesion.organisation)
    return _servir_fichier(piece.fichier)


def calendrier(request):
    adhesion = exiger_adhesion(request)
    aujourd_hui = timezone.localdate()
    mois = int(request.GET.get("mois", 12)) if request.GET.get("mois", "12").isdigit() else 12
    mois = max(1, min(mois, 60))
    contrat_id = request.GET.get("contrat", "")
    etat_filtre = request.GET.get("etat", "")

    qs = _echeances_org(adhesion.organisation).filter(
        date_echeance__lte=aujourd_hui + timedelta(days=31 * mois)
    ).exclude(statut=Echeance.Statut.SANS_OBJET)
    if contrat_id.isdigit():
        qs = qs.filter(obligation__contrat_id=int(contrat_id))
    # Les échéances passées ne restent visibles que si elles demandent une action.
    lignes = [
        e for e in qs
        if e.date_echeance >= aujourd_hui.replace(day=1) or e.etat(aujourd_hui) in ("retard", "rejete")
    ]
    if etat_filtre:
        lignes = [e for e in lignes if e.etat(aujourd_hui) == etat_filtre]

    groupes = OrderedDict()
    en_souffrance = [e for e in lignes if e.date_echeance < aujourd_hui.replace(day=1)]
    if en_souffrance:
        groupes["En souffrance"] = en_souffrance
    for e in lignes:
        if e.date_echeance >= aujourd_hui.replace(day=1):
            titre = date_format(e.date_echeance, "F Y").capitalize()
            groupes.setdefault(titre, []).append(e)

    return render(
        request,
        "pilotage/calendrier.html",
        {
            "groupes": groupes,
            "contrats": adhesion.organisation.contrats.all(),
            "contrat_id": contrat_id,
            "etat": etat_filtre,
            "mois": mois,
            "etats": [(k, v) for k, v in Echeance.LIBELLES_ETAT.items() if k != "sans_objet"],
        },
    )


@require_POST
def changer_organisation(request):
    org_id = request.POST.get("organisation")
    if org_id and Membre.objects.filter(utilisateur=request.user, organisation_id=org_id).exists():
        request.session[CLE_SESSION] = int(org_id)
    return redirect("tableau_de_bord")
