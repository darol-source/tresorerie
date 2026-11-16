import uuid
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import extract, func, select
from sqlalchemy.orm import Session

from ..config import settings
from ..models import CompteTresorerie, MouvementTresorerie, Statut, Transfert, TypeMouvement

CENTIME = Decimal("0.01")


def D(valeur) -> Decimal:
    return Decimal(str(valeur or 0))


def generer_reference(prefixe: str) -> str:
    return f"{prefixe}-{datetime.now():%Y%m%d}-{uuid.uuid4().hex[:6].upper()}"


def somme_mouvements(db: Session, type_mouvement: TypeMouvement, id_compte: int | None = None,
                     debut: date | None = None, fin: date | None = None,
                     ids_comptes: Collection[int] | None = None) -> Decimal:
    """Somme des mouvements VALIDES. ids_comptes limite le calcul a un ensemble de comptes (voir perimetre())."""
    stmt = select(func.coalesce(func.sum(MouvementTresorerie.montant), 0)).where(
        MouvementTresorerie.statut == Statut.VALIDE,
        MouvementTresorerie.type_mouvement == type_mouvement,
    )
    if id_compte is not None:
        stmt = stmt.where(MouvementTresorerie.id_compte == id_compte)
    if ids_comptes is not None:
        stmt = stmt.where(MouvementTresorerie.id_compte.in_(list(ids_comptes)))
    if debut:
        stmt = stmt.where(MouvementTresorerie.date_mouvement >= debut)
    if fin:
        stmt = stmt.where(MouvementTresorerie.date_mouvement <= fin)
    return D(db.scalar(stmt))


def somme_transferts(db: Session, colonne, id_compte: int, fin: date | None = None) -> Decimal:
    stmt = select(func.coalesce(func.sum(Transfert.montant), 0)).where(
        colonne == id_compte, Transfert.statut == Statut.VALIDE
    )
    if fin:
        stmt = stmt.where(Transfert.date_transfert <= fin)
    return D(db.scalar(stmt))


def soldes_comptes(db: Session, comptes: Iterable[CompteTresorerie], jusqua: date | None = None) -> dict[int, Decimal]:
    """SC = SI + RE - DE + TE - TS pour plusieurs comptes, en 3 requetes groupees (au lieu de 4 par compte).

    Operations VALIDES uniquement, jusqu'a une date optionnelle (incluse). Source unique de verite des soldes."""
    comptes = list(comptes)
    ids = [c.id_compte for c in comptes]
    if not ids:
        return {}
    M, T = MouvementTresorerie, Transfert

    stmt = select(M.id_compte, M.type_mouvement, func.sum(M.montant)).where(
        M.statut == Statut.VALIDE, M.id_compte.in_(ids)).group_by(M.id_compte, M.type_mouvement)
    if jusqua:
        stmt = stmt.where(M.date_mouvement <= jusqua)
    mouvements = {(i, t): D(s) for i, t, s in db.execute(stmt)}

    def transferts(colonne) -> dict[int, Decimal]:
        req = select(colonne, func.sum(T.montant)).where(T.statut == Statut.VALIDE, colonne.in_(ids)).group_by(colonne)
        if jusqua:
            req = req.where(T.date_transfert <= jusqua)
        return {i: D(s) for i, s in db.execute(req)}

    entrants, sortants = transferts(T.id_compte_destination), transferts(T.id_compte_source)
    zero = Decimal("0")
    return {
        c.id_compte: (D(c.solde_initial)
                      + mouvements.get((c.id_compte, TypeMouvement.ENCAISSEMENT), zero)
                      - mouvements.get((c.id_compte, TypeMouvement.DECAISSEMENT), zero)
                      + entrants.get(c.id_compte, zero) - sortants.get(c.id_compte, zero)).quantize(CENTIME)
        for c in comptes
    }


def solde_compte(db: Session, compte: CompteTresorerie, jusqua: date | None = None) -> Decimal:
    """SC = SI + RE - DE + TE - TS (operations validees uniquement, jusqu'a une date optionnelle)."""
    return soldes_comptes(db, [compte], jusqua)[compte.id_compte]


# ------------------------------------------------------------------ perimetre de consolidation
@dataclass
class Perimetre:
    """Comptes consolides dans TOUS les totaux (tableau de bord, rapports, previsions).

    Un compte y figure s'il est actif ET dans la devise de base. Les comptes actifs d'une autre devise sont
    listes dans `exclus` : ils ne sont jamais additionnes a des Ar, ni convertis."""
    comptes: list[CompteTresorerie]
    exclus: list[CompteTresorerie]

    @property
    def ids(self) -> list[int]:
        return [c.id_compte for c in self.comptes]

    @property
    def solde_initial(self) -> Decimal:
        return sum((D(c.solde_initial) for c in self.comptes), Decimal("0"))


def perimetre(db: Session) -> Perimetre:
    actifs = db.scalars(select(CompteTresorerie).where(CompteTresorerie.actif.is_(True))
                        .order_by(CompteTresorerie.id_compte)).all()
    base = settings.devise_base.upper()
    return Perimetre(
        comptes=[c for c in actifs if (c.devise or "").upper() == base],
        exclus=[c for c in actifs if (c.devise or "").upper() != base],
    )


def _filtres_transferts_externes(ids: Collection[int], entrant: bool) -> list:
    """Transferts VALIDES qui franchissent la frontiere du perimetre (l'autre compte est hors perimetre)."""
    T = Transfert
    dans, hors = (T.id_compte_destination, T.id_compte_source) if entrant else (T.id_compte_source, T.id_compte_destination)
    return [T.statut == Statut.VALIDE, dans.in_(list(ids)), hors.not_in(list(ids))]


def transferts_nets(db: Session, ids: Collection[int], debut: date | None = None, fin: date | None = None) -> Decimal:
    """Entrees - sorties dues aux transferts depuis/vers un compte HORS perimetre (0 si tout est consolide)."""
    if not ids:
        return Decimal("0")
    total = Decimal("0")
    for entrant, signe in ((True, 1), (False, -1)):
        stmt = select(func.coalesce(func.sum(Transfert.montant), 0)).where(*_filtres_transferts_externes(ids, entrant))
        if debut:
            stmt = stmt.where(Transfert.date_transfert >= debut)
        if fin:
            stmt = stmt.where(Transfert.date_transfert <= fin)
        total += signe * D(db.scalar(stmt))
    return total


def transferts_nets_par_mois(db: Session, ids: Collection[int]) -> dict[tuple[int, int], Decimal]:
    """Meme calcul que transferts_nets, ventile par (annee, mois)."""
    resultat: dict[tuple[int, int], Decimal] = {}
    if not ids:
        return resultat
    T = Transfert
    for entrant, signe in ((True, 1), (False, -1)):
        stmt = (select(extract("year", T.date_transfert), extract("month", T.date_transfert), func.sum(T.montant))
                .where(*_filtres_transferts_externes(ids, entrant))
                .group_by(extract("year", T.date_transfert), extract("month", T.date_transfert)))
        for annee, mois, montant in db.execute(stmt):
            cle = (int(annee), int(mois))
            resultat[cle] = resultat.get(cle, Decimal("0")) + signe * D(montant)
    return resultat
