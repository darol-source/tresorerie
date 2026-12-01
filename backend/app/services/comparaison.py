"""Comparaison « solde reel / previsions » de l'ecran Rapports. Lecture seule.

Mois termines : le « prevu » d'un mois reprend les previsions saisies (non annulees) datees de ce mois et les echeances des
creances et dettes tombant ce mois-la ; le solde prevu part du solde reel de debut de mois, pour que les ecarts ne
s'additionnent pas d'un mois sur l'autre. A venir : memes flux que l'ecran « Previsions »."""
import calendar
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Facture, Prevision, StatutPrevision, TypeFacture, TypeMouvement
from .factures import enrichir, payes_par_facture
from .flux import evolution_mensuelle, flux_prevus
from .tresorerie import D, perimetre, soldes_comptes

ENC, DEC = TypeMouvement.ENCAISSEMENT, TypeMouvement.DECAISSEMENT
ZERO = Decimal("0")
MOIS_A_VENIR = 3


def decaler(mois: tuple[int, int], n: int) -> tuple[int, int]:
    total = mois[0] * 12 + mois[1] - 1 + n
    return total // 12, total % 12 + 1


def attendus_par_mois(db: Session, jour: date) -> dict[tuple[int, int], dict]:
    """{(annee, mois): {ENCAISSEMENT: montant, DECAISSEMENT: montant}} ; un mois absent n'avait rien de prevu."""
    sorties: dict[tuple[int, int], dict] = {}

    def ajouter(d: date, sens: TypeMouvement, montant) -> None:
        sorties.setdefault((d.year, d.month), {ENC: ZERO, DEC: ZERO})[sens] += D(montant)

    for p in db.scalars(select(Prevision).where(Prevision.statut != StatutPrevision.ANNULE)):
        ajouter(p.date_prevue, p.type_prevision, p.montant)
    payes = payes_par_facture(db)
    for f in db.scalars(select(Facture).where(Facture.annulee.is_(False))).unique():
        o = enrichir(f, payes, jour)
        sens = ENC if o.type_facture == TypeFacture.CREANCE else DEC
        for e in o.echeances or [{"date_echeance": o.date_echeance, "montant": o.montant}]:
            ajouter(e["date_echeance"], sens, e["montant"])
    return sorties


def comparer(db: Session, passe: int, jour: date) -> dict:
    per = perimetre(db)
    courant = (jour.year, jour.month)
    solde = sum(soldes_comptes(db, per.comptes).values(), ZERO)
    reel = {tuple(map(int, x["mois"].split("-"))): x for x in evolution_mensuelle(db, per, jusqua=jour)}
    attendu = attendus_par_mois(db, jour)
    premier = min(reel, default=courant)  # rien a comparer avant la premiere operation

    dernier = decaler(courant, MOIS_A_VENIR)
    flux, _ = flux_prevus(db, date(*dernier, calendar.monthrange(*dernier)[1]))
    a_venir: dict[tuple[int, int], dict] = {}
    for d, sens, montant in flux:  # les retards sont attendus des maintenant
        d = max(d, jour)
        a_venir.setdefault((d.year, d.month), {ENC: ZERO, DEC: ZERO})[sens] += montant

    lignes = []
    mois = max(premier, decaler(courant, -passe))
    while mois < courant:
        r, p = reel[mois], attendu.get(mois)
        ouverture = r["solde"] - r["recettes"] + r["depenses"] - r["transferts_externes"]
        lignes.append({"mois": f"{mois[0]}-{mois[1]:02d}", "etat": "CLOS", "reel_recettes": r["recettes"], "reel_depenses": r["depenses"],
                       "prevu_recettes": p[ENC] if p else None, "prevu_depenses": p[DEC] if p else None, "solde_reel": r["solde"],
                       "solde_prevu": ouverture + p[ENC] - p[DEC] if p else None, "solde_avenir": None})
        mois = decaler(mois, 1)

    cumul = solde
    for n in range(MOIS_A_VENIR + 1):
        mois = decaler(courant, n)
        f = a_venir.get(mois, {ENC: ZERO, DEC: ZERO})
        cumul += f[ENC] - f[DEC]
        r = reel.get(mois) if n == 0 else None
        p = attendu.get(mois) if n == 0 else f  # mois en cours : tout ce qui etait prevu ce mois-ci, comme les mois termines
        lignes.append({"mois": f"{mois[0]}-{mois[1]:02d}", "etat": "A_VENIR" if n else "EN_COURS",
                       "reel_recettes": (r["recettes"] if r else ZERO) if n == 0 else None,
                       "reel_depenses": (r["depenses"] if r else ZERO) if n == 0 else None,
                       "prevu_recettes": p[ENC] if p else None, "prevu_depenses": p[DEC] if p else None,
                       "solde_reel": None, "solde_prevu": None, "solde_avenir": cumul})

    def taux(sens: str):
        compares = [x for x in lignes if x["etat"] == "CLOS" and x[f"prevu_{sens}"] is not None]
        prevu = sum((x[f"prevu_{sens}"] for x in compares), ZERO)
        fait = sum((x[f"reel_{sens}"] for x in compares), ZERO)
        return {"prevu": prevu, "reel": fait, "taux": round(float(fait / prevu * 100), 1) if prevu else None}

    return {"aujourdhui": jour, "solde_actuel": solde, "seuil": sum((D(c.seuil_minimum) for c in per.comptes), ZERO),
            "lignes": lignes, "recettes": taux("recettes"), "depenses": taux("depenses")}
