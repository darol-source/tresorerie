"""Lien entre les operations saisies et les previsions : une depense payee ne doit pas rester dans le solde previsionnel.

A la saisie, on demande si l'operation paie une prevision ; la validation la realise. Les operations validees sans reponse
qui ressemblent a une prevision sont proposees comme doublons possibles."""
from datetime import date, timedelta
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..database import verrouiller_ligne
from ..models import LienPrevision, MouvementTresorerie, Prevision, PrevisionRecurrente, Statut, StatutPrevision, TypeMouvement
from .tresorerie import D

RETARD = 90          # jours : une prevision depassee reste proposee pendant ce delai
AVANCE = 31          # jours : paiement en avance, propose a la saisie
PROCHE = 15          # jours : ecart de date admis pour une prevision sans categorie
MARGE = Decimal("0.20")      # ecart de montant admis pour une prevision sans categorie
MARGE_DOUBLON = Decimal("0.10")
RETARD_DOUBLON = 31


def reservations(db: Session, sauf_mouvement: int | None = None) -> dict[int, str]:
    """{id_prevision: reference de l'operation en attente qui la reserve}."""
    M = MouvementTresorerie
    stmt = select(LienPrevision.id_prevision, M.reference).join(M, M.id_mouvement == LienPrevision.id_mouvement).where(
        M.statut == Statut.BROUILLON, LienPrevision.id_prevision.is_not(None))
    if sauf_mouvement:
        stmt = stmt.where(M.id_mouvement != sauf_mouvement)
    return {i: ref for i, ref in db.execute(stmt)}


def en_attente(db: Session) -> list[Prevision]:
    return list(db.scalars(select(Prevision).where(Prevision.statut == StatutPrevision.PREVU)))


def ressemblantes(previsions: list[Prevision], type_mv: TypeMouvement, id_categorie: int | None, montant, jour: date,
                  doublon: bool = False) -> list[Prevision]:
    """Meme sens et meme categorie, date voisine. Sans categorie sur la prevision : montant et date proches.
    doublon=True (operation deja validee) : criteres plus stricts, pour eviter les fausses alertes."""
    montant, trouvees = D(montant), []
    for p in previsions:
        avance = (p.date_prevue - jour).days  # negatif : prevision depassee a la date de l'operation
        if p.type_prevision != type_mv or not -(RETARD_DOUBLON if doublon else RETARD) <= avance <= (PROCHE if doublon else AVANCE):
            continue
        ecart = abs(D(p.montant) - montant) / D(p.montant)
        if p.id_categorie:
            if p.id_categorie != id_categorie or (doublon and ecart > MARGE_DOUBLON):
                continue
        elif abs(avance) > PROCHE or ecart > (0 if doublon else MARGE):  # sans categorie, un doublon exige le meme montant
            continue
        trouvees.append(p)
    # les retards d'abord (le plus ancien en tete), puis le montant et la date les plus proches
    return sorted(trouvees, key=lambda p: (p.date_prevue >= jour, abs(D(p.montant) - montant), abs((p.date_prevue - jour).days), p.date_prevue))


def candidates(db: Session, type_mv, id_categorie, montant, jour: date, id_mouvement: int | None = None) -> list[Prevision]:
    prises = reservations(db, id_mouvement)
    return ressemblantes([p for p in en_attente(db) if p.id_prevision not in prises], type_mv, id_categorie, montant, jour)[:6]


def hors_question(mv) -> bool:
    """Reglement d'une facture ou d'un bon (deja deduit des previsions) et regularisation d'ecart."""
    return bool(mv.id_facture or getattr(mv, "id_commande", None) or getattr(mv, "id_rapprochement", None))


def verifier_disponible(db: Session, p: Prevision | None, mv: MouvementTresorerie) -> None:
    if not p:
        raise HTTPException(404, "Prevision introuvable")
    if p.statut != StatutPrevision.PREVU:
        raise HTTPException(400, "Prevision deja realisee ou annulee")
    if mv.type_mouvement != p.type_prevision:
        raise HTTPException(400, "Le mouvement ne correspond pas a la prevision")
    autre = reservations(db, mv.id_mouvement).get(p.id_prevision)
    if autre:
        raise HTTPException(400, f"Cette prevision est reservee par l'operation {autre}, en attente de validation")


def repondre(db: Session, mv: MouvementTresorerie, reponse: int | None, solder: bool) -> None:
    """Enregistre la reponse donnee a la saisie. reponse : None = rien de nouveau, 0 = aucune prevision, sinon son identifiant."""
    lien = db.get(LienPrevision, mv.id_mouvement)
    if hors_question(mv):
        if reponse:
            raise HTTPException(400, "Ce reglement est deja deduit des previsions : ne le rattachez pas a une prevision")
        reponse, garder = None, False
    else:
        garder = bool(lien) and (lien.id_prevision is None or any(
            p.id_prevision == lien.id_prevision for p in candidates(db, mv.type_mouvement, mv.id_categorie, mv.montant, mv.date_mouvement, mv.id_mouvement)))
    if reponse is None:  # une reponse devenue incoherente apres modification est oubliee
        if lien and not garder:
            db.delete(lien)
        return
    if reponse:
        verifier_disponible(db, verrouiller_ligne(db, Prevision, reponse), mv)
    if not lien:
        lien = LienPrevision(id_mouvement=mv.id_mouvement)
        db.add(lien)
    lien.id_prevision, lien.solder = reponse or None, solder
    db.flush()
    db.expire(lien, ["prevision"])


def realiser_avec(db: Session, p: Prevision, mv: MouvementTresorerie, solder: bool) -> None:
    """La prevision sort du solde previsionnel. Paiement inferieur et non solde : le reste devient une nouvelle prevision."""
    if D(mv.montant) < D(p.montant) and not solder:
        db.add(Prevision(type_prevision=p.type_prevision, date_prevue=p.date_prevue, montant=D(p.montant) - D(mv.montant), libelle=p.libelle,
                         id_categorie=p.id_categorie, id_compte=p.id_compte, id_utilisateur=p.id_utilisateur))
        p.montant = mv.montant  # le total prevu reste inchange dans la comparaison prevu / reel
    p.statut, p.id_mouvement = StatutPrevision.REALISE, mv.id_mouvement


def deja_realisee_par(db: Session, id_mouvement: int) -> bool:
    return db.scalar(select(Prevision.id_prevision).where(Prevision.id_mouvement == id_mouvement,
                                                          Prevision.statut == StatutPrevision.REALISE).limit(1)) is not None


def a_la_validation(db: Session, mv: MouvementTresorerie) -> None:
    lien = db.get(LienPrevision, mv.id_mouvement)
    if not lien or not lien.id_prevision:
        return
    p = verrouiller_ligne(db, Prevision, lien.id_prevision)
    if p and p.statut == StatutPrevision.PREVU and p.type_prevision == mv.type_mouvement and not deja_realisee_par(db, mv.id_mouvement):
        realiser_avec(db, p, mv, lien.solder)


def a_l_annulation(db: Session, id_mouvement: int) -> None:
    """Operation refusee ou annulee : la prevision redevient attendue ; la reponse est oubliee."""
    for p in db.scalars(select(Prevision).where(Prevision.id_mouvement == id_mouvement, Prevision.statut == StatutPrevision.REALISE)):
        p.statut, p.id_mouvement = StatutPrevision.PREVU, None
    lien = db.get(LienPrevision, id_mouvement)
    if lien:
        p = lien.prevision
        # echeance gardee pour cette saisie alors que sa regle recurrente a ete arretee : elle n'est plus attendue
        if p and p.statut == StatutPrevision.PREVU and p.id_recurrence and p.date_prevue >= date.today():
            if not db.get(PrevisionRecurrente, p.id_recurrence).actif:
                p.statut = StatutPrevision.ANNULE
        db.delete(lien)


def oublier_liens(db: Session, id_prevision: int) -> None:
    """Avant de supprimer une echeance recalculee."""
    db.execute(delete(LienPrevision).where(LienPrevision.id_prevision == id_prevision))


def doublons(db: Session) -> list[tuple[MouvementTresorerie, list[Prevision]]]:
    """Operations validees, restees sans reponse, qui ressemblent a une prevision encore attendue."""
    prises = reservations(db)
    libres = [p for p in en_attente(db) if p.id_prevision not in prises]
    if not libres:
        return []
    M = MouvementTresorerie
    dates = [p.date_prevue for p in libres]
    operations = db.scalars(select(M).where(
        M.statut == Statut.VALIDE, M.id_facture.is_(None), M.id_commande.is_(None),
        M.date_mouvement >= min(dates) - timedelta(days=PROCHE), M.date_mouvement <= max(dates) + timedelta(days=RETARD_DOUBLON),
        M.id_mouvement.not_in(select(LienPrevision.id_mouvement)),
        M.id_mouvement.not_in(select(Prevision.id_mouvement).where(Prevision.statut == StatutPrevision.REALISE,
                                                                    Prevision.id_mouvement.is_not(None))),
    ).order_by(M.date_mouvement.desc(), M.id_mouvement.desc())).unique()
    resultat = []
    for mv in operations:
        if mv.id_rapprochement:
            continue
        trouvees = ressemblantes(libres, mv.type_mouvement, mv.id_categorie, mv.montant, mv.date_mouvement, doublon=True)
        if trouvees:
            resultat.append((mv, trouvees[:3]))
    return resultat
