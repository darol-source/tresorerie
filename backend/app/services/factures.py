from datetime import date
from decimal import ROUND_DOWN, Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Facture, MouvementTresorerie, Statut, TypeFacture
from ..schemas import FactureOut
from .previsions_recurrentes import ajouter_mois
from .tresorerie import D


def payes_par_facture(db: Session) -> dict[int, Decimal]:
    """Paiements encaisses/decaisses (mouvements VALIDES) regroupes par facture."""
    M = MouvementTresorerie
    lignes = db.execute(
        select(M.id_facture, func.sum(M.montant))
        .where(M.statut == Statut.VALIDE, M.id_facture.is_not(None))
        .group_by(M.id_facture)
    ).all()
    return {i: D(m) for i, m in lignes}


def reste_facture(db: Session, facture: Facture) -> Decimal:
    M = MouvementTresorerie
    paye = D(db.scalar(select(func.coalesce(func.sum(M.montant), 0)).where(
        M.statut == Statut.VALIDE, M.id_facture == facture.id_facture)))
    return D(facture.montant) - paye


def construire_plan(montant: Decimal, nb: int, premiere: date) -> list[tuple[Decimal, date]]:
    """Mensualites egales ; la derniere absorbe l'arrondi pour que le total soit exact."""
    base = (montant / nb).quantize(Decimal("0.01"), rounding=ROUND_DOWN)
    return [((montant - base * (nb - 1)) if k == nb - 1 else base, ajouter_mois(premiere, k)) for k in range(nb)]


def detail_echeances(f: Facture, paye: Decimal, aujourdhui: date) -> list[dict]:
    """Echeances avec ce qui est paye : les paiements couvrent l'echeance la plus ancienne d'abord. Sans plan : une seule echeance."""
    items = [(e.numero, e.date_echeance, D(e.montant)) for e in f.plan_echeances] or [(1, f.date_echeance, D(f.montant))]
    reserve = max(paye, Decimal("0"))
    lignes = []
    for numero, d, m in items:
        p = min(m, reserve)
        reserve -= p
        reste = m - p
        jours = (aujourdhui - d).days
        lignes.append({"numero": numero, "date_echeance": d, "montant": m, "paye": p, "reste": reste,
                       "en_retard": reste > 0 and jours > 0, "jours_retard": jours if (reste > 0 and jours > 0) else 0})
    return lignes


def enrichir(f: Facture, payes: dict[int, Decimal], aujourdhui: date | None = None) -> FactureOut:
    aujourdhui = aujourdhui or date.today()
    out = FactureOut.model_validate(f)
    paye = payes.get(f.id_facture, Decimal("0"))
    reste = D(f.montant) - paye
    out.montant_paye = paye
    out.reste = reste
    if f.annulee:
        out.statut_paiement = "ANNULEE"
    elif reste <= 0:
        out.statut_paiement = "PAYEE"
    else:
        out.statut_paiement = "PARTIELLE" if paye > 0 else "NON_PAYEE"
    det = detail_echeances(f, paye, aujourdhui)
    courante = next((e for e in det if e["reste"] > 0), det[-1])
    out.date_echeance_courante = courante["date_echeance"]
    out.montant_echeance_courante = courante["reste"] if reste > 0 else Decimal("0")
    out.numero_echeance_courante = courante["numero"]
    if f.mode_reglement == "PAR_MOIS" and f.plan_echeances:
        out.echeances = det
        jours = courante["jours_retard"] if courante["reste"] > 0 else 0   # retard de la plus ancienne mensualite impayee
    else:
        jours = (aujourdhui - f.date_echeance).days  # JR = date actuelle - echeance
    out.jours_retard = jours if (reste > 0 and not f.annulee and jours > 0) else 0
    out.en_retard = out.jours_retard > 0
    return out


def factures_ouvertes(db: Session) -> list[FactureOut]:
    payes = payes_par_facture(db)
    factures = db.scalars(select(Facture).where(Facture.annulee.is_(False))).unique().all()
    sorties = [enrichir(f, payes) for f in factures]
    return [o for o in sorties if o.reste > 0]


def totaux_creances_dettes(db: Session) -> tuple[Decimal, Decimal]:
    tc = td = Decimal("0")
    for o in factures_ouvertes(db):
        if o.type_facture == TypeFacture.CREANCE:
            tc += o.reste
        else:
            td += o.reste
    return tc, td
