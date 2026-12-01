from calendar import monthrange
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Budget, Facture, MouvementTresorerie, PeriodeBudget, Prevision, Statut, StatutPrevision, TypeFacture, TypeMouvement
from .commandes import engage_commandes
from .factures import detail_echeances, payes_par_facture
from .tresorerie import D

MOIS = {PeriodeBudget.MENSUEL: 1, PeriodeBudget.TRIMESTRIEL: 3, PeriodeBudget.ANNUEL: 12}


def fin_periode(debut: date, periode: PeriodeBudget) -> date:
    m = debut.month - 1 + MOIS[periode]
    annee, mois = debut.year + m // 12, m % 12 + 1
    jour = min(debut.day, monthrange(annee, mois)[1])
    return date(annee, mois, jour) - timedelta(days=1)


def depenses_reelles(db: Session, id_categorie: int, debut: date, fin: date):
    M = MouvementTresorerie
    return D(db.scalar(select(func.coalesce(func.sum(M.montant), 0)).where(
        M.statut == Statut.VALIDE, M.type_mouvement == TypeMouvement.DECAISSEMENT,
        M.id_categorie == id_categorie, M.date_mouvement >= debut, M.date_mouvement <= fin)))


def depenses_prevues(db: Session, id_categorie: int, debut: date, fin: date):
    """Previsions de depense encore en attente dans la periode. Une prevision realisee est deja dans le reel (pas de double comptage)."""
    P = Prevision
    return D(db.scalar(select(func.coalesce(func.sum(P.montant), 0)).where(
        P.statut == StatutPrevision.PREVU, P.type_prevision == TypeMouvement.DECAISSEMENT,
        P.id_categorie == id_categorie, P.date_prevue >= debut, P.date_prevue <= fin)))


def engage_dettes(db: Session, id_categorie: int, debut: date, fin: date):
    """Reste a payer des dettes hors achat (sans bon de commande) de cette categorie, pour les echeances comprises dans la periode.
    Les dettes issues d'un bon sont comptees par engage_commandes ; la part payee (validee) est deja dans le reel."""
    payes = payes_par_facture(db)
    dettes = db.scalars(select(Facture).where(
        Facture.annulee.is_(False), Facture.type_facture == TypeFacture.DETTE, Facture.id_commande.is_(None),
        Facture.id_categorie == id_categorie)).unique()
    return D(sum(e["reste"] for f in dettes for e in detail_echeances(f, payes.get(f.id_facture, D(0)), date.today())
                 if debut <= e["date_echeance"] <= fin))


def calculer(db: Session, b: Budget) -> dict:
    dr = depenses_reelles(db, b.id_categorie, b.date_debut, b.date_fin)
    dp = depenses_prevues(db, b.id_categorie, b.date_debut, b.date_fin)
    dc = engage_commandes(db, b.id_categorie, b.date_debut, b.date_fin)
    dd = engage_dettes(db, b.id_categorie, b.date_debut, b.date_fin)
    bp = D(b.montant_previsionnel)
    eb = bp - dr  # BR = EB = BP - DR
    engage = dr + dp + dc + dd
    return {
        "depenses_prevues": dp,
        "depenses_commandes": dc,
        "depenses_dettes": dd,
        "engage": engage,
        "engage_restant": bp - engage,
        "taux_engage": round(float(engage / bp * 100), 2) if bp else None,
        "risque_depassement": engage > bp and eb >= 0,  # pas encore depasse, mais le sera si ce qui est a venir est paye
        "depenses_reelles": dr,
        "budget_restant": eb,
        "taux_consommation": round(float(dr / bp * 100), 2) if bp else None,
        "depassement": max(dr - bp, D(0)),
        "ecart": eb,
        "etat": "DEPASSE" if eb < 0 else "EXACT" if eb == 0 else "RESPECTE",
    }
