"""Flux de tresorerie passes (evolution mensuelle) et a venir (previsions, factures ouvertes, commandes).

Source unique pour le tableau de bord, l'ecran « Previsions » et l'assistant."""
from datetime import date
from decimal import Decimal

from sqlalchemy import extract, func, select
from sqlalchemy.orm import Session

from ..models import MouvementTresorerie, Prevision, Statut, StatutPrevision, TypeFacture, TypeMouvement
from .commandes import flux_commandes
from .factures import factures_ouvertes
from .tresorerie import D, Perimetre, transferts_nets_par_mois

ENC, DEC = TypeMouvement.ENCAISSEMENT, TypeMouvement.DECAISSEMENT


def flux_prevus(db: Session, jusqua: date, inclure_echeances: bool = True, inclure_devis: bool = False) -> tuple[list, dict]:
    """(flux [(date, type, montant)] jusqu'a `jusqua`, retards compris ; detail des commandes)."""
    flux: list[tuple[date, TypeMouvement, Decimal]] = [
        (p.date_prevue, p.type_prevision, D(p.montant))
        for p in db.scalars(select(Prevision).where(Prevision.statut == StatutPrevision.PREVU,
                                                    Prevision.date_prevue <= jusqua))
    ]
    if inclure_echeances:  # creances et dettes non reglees, a leur date d'echeance
        for f in factures_ouvertes(db):
            sens = ENC if f.type_facture == TypeFacture.CREANCE else DEC
            if f.mode_reglement == "PAR_MOIS" and f.echeances:  # plan par mois : chaque mensualite impayee a sa date
                flux += [(e["date_echeance"], sens, e["reste"]) for e in f.echeances if e["reste"] > 0 and e["date_echeance"] <= jusqua]
            elif f.date_echeance <= jusqua:
                flux.append((f.date_echeance, sens, f.reste))

    # devis et bons de commande : part non encore facturee, a la date de paiement prevue (devis exclus par defaut)
    cmd = flux_commandes(db, jusqua, inclure_devis)
    flux += [(x["date"], x["type"], x["montant"]) for x in cmd["flux"]]

    return flux, cmd


def evolution_mensuelle(db: Session, per: Perimetre, jusqua: date | None = None) -> list[dict]:
    """Recettes, depenses et solde de fin de mois sur le perimetre. `jusqua` : complete les mois sans operation jusqu'a cette date."""
    M = MouvementTresorerie
    ids, solde_initial = per.ids, per.solde_initial
    lignes = db.execute(
        select(extract("year", M.date_mouvement), extract("month", M.date_mouvement),
               M.type_mouvement, func.sum(M.montant))
        .where(M.statut == Statut.VALIDE, M.id_compte.in_(ids))
        .group_by(extract("year", M.date_mouvement), extract("month", M.date_mouvement), M.type_mouvement)
    ).all()
    par_mois: dict[tuple[int, int], dict] = {}
    for annee, mois, type_mv, montant in lignes:
        cle = (int(annee), int(mois))
        entree = par_mois.setdefault(cle, {"recettes": Decimal("0"), "depenses": Decimal("0")})
        entree["recettes" if type_mv == ENC else "depenses"] += D(montant)
    externes = transferts_nets_par_mois(db, ids)
    for cle in externes:
        par_mois.setdefault(cle, {"recettes": Decimal("0"), "depenses": Decimal("0")})
    if jusqua and par_mois:
        annee, mois = min(par_mois)
        while (annee, mois) <= (jusqua.year, jusqua.month):
            par_mois.setdefault((annee, mois), {"recettes": Decimal("0"), "depenses": Decimal("0")})
            annee, mois = (annee + 1, 1) if mois == 12 else (annee, mois + 1)
    evolution, cumul = [], solde_initial
    for (annee, mois) in sorted(par_mois):
        e = par_mois[(annee, mois)]
        ext = externes.get((annee, mois), Decimal("0"))
        cumul += e["recettes"] - e["depenses"] + ext
        evolution.append({"mois": f"{annee}-{mois:02d}", "recettes": e["recettes"],
                          "depenses": e["depenses"], "transferts_externes": ext, "solde": cumul})
    return evolution
