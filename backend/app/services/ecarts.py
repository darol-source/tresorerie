"""Ecarts de rapprochement : une operation de categorie « Ecart de rapprochement » regularise UN ecart precis.

Qu'elle soit creee par le bouton « Regulariser » ou saisie dans le formulaire des recettes et depenses, elle suit les memes regles :
meme sens (excedent = recette, manquant = depense), montant exact, meme compte, datee du rapprochement."""
from datetime import date, timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import verrouiller_ligne
from ..models import Categorie, ModePaiement, Nature, Rapprochement, Statut, TypeMouvement
from .cloture import date_verrou
from .modes import mode_pour_compte
from .tresorerie import D

PREFIXE = "Écart de rapprochement : "
_SUITE = {Nature.RECETTE: "excédent", Nature.DEPENSE: "manquant"}


def est_categorie_ecart(categorie: Categorie) -> bool:
    return categorie.libelle_categorie.startswith(PREFIXE)


def categorie_ecart(db: Session, nature: Nature) -> Categorie:
    """Categorie des ajustements d'ecart (creee au premier usage) : excedent = recette, manquant = depense."""
    nom = PREFIXE + _SUITE[nature]
    cat = db.scalar(select(Categorie).where(Categorie.libelle_categorie == nom, Categorie.nature == nature))
    if not cat:
        cat = Categorie(libelle_categorie=nom, nature=nature, description="Régularisation des écarts constatés au rapprochement", actif=True)
        db.add(cat)
        db.flush()
    elif not cat.actif:
        cat.actif = True
    return cat


def date_ajustement(db: Session, r: Rapprochement) -> date:
    """Date du rapprochement ; si la periode est cloturee, le lendemain de la cloture."""
    verrou = date_verrou(db)
    return max(r.date_rapprochement, verrou + timedelta(days=1)) if verrou else r.date_rapprochement


def a_regulariser(r: Rapprochement, id_mouvement: int | None = None) -> bool:
    """Ecart non nul et sans operation d'ajustement active (hors `id_mouvement`, celle qu'on est en train de modifier)."""
    mv = r.ajustement
    return r.anomalie and (not mv or mv.statut == Statut.ANNULE or mv.id_mouvement == id_mouvement)


def proposition(db: Session, r: Rapprochement) -> dict:
    """Tout ce que doit contenir l'operation qui regularise cet ecart."""
    ecart = D(r.ecart)
    nature = Nature.RECETTE if ecart > 0 else Nature.DEPENSE  # solde reel > solde comptable : de l'argent en plus
    mode = mode_pour_compte(list(db.scalars(select(ModePaiement))), r.compte)
    return {
        "id_rapprochement": r.id_rapprochement, "id_compte": r.id_compte, "compte_libelle": r.compte.libelle_compte,
        "compte_actif": r.compte.actif, "date_rapprochement": r.date_rapprochement, "date_mouvement": date_ajustement(db, r),
        "ecart": ecart, "montant": abs(ecart),
        "type_mouvement": TypeMouvement.ENCAISSEMENT if ecart > 0 else TypeMouvement.DECAISSEMENT,
        "id_categorie": categorie_ecart(db, nature).id_categorie, "id_mode": mode.id_mode if mode else None,
        "libelle": f"Régularisation de l'écart du rapprochement n°{r.id_rapprochement} ({r.compte.libelle_compte})",
        "reference_paiement": f"AJUST-R{r.id_rapprochement}", "commentaire": r.commentaire,
    }


def verifier_ecart(db: Session, data, categorie: Categorie, id_mouvement: int | None = None) -> None:
    """Controle appele pour toute operation saisie. Le rapprochement est verrouille : deux saisies ne regularisent pas le meme ecart."""
    if not est_categorie_ecart(categorie):
        if data.id_rapprochement:
            raise HTTPException(400, "Un ecart de rapprochement se regularise avec la categorie « Ecart de rapprochement »")
        return
    if not data.id_rapprochement:
        raise HTTPException(400, "Choisissez l'ecart a regulariser dans la liste des rapprochements (formulaire des recettes et depenses)")
    r = verrouiller_ligne(db, Rapprochement, data.id_rapprochement)
    if not r:
        raise HTTPException(404, "Rapprochement introuvable")
    if r.ajustement:
        db.refresh(r.ajustement)
    if not a_regulariser(r, id_mouvement):
        raise HTTPException(400, f"Cet ecart est deja regularise par l'operation {r.ajustement.reference}" if r.anomalie else "Aucun ecart a regulariser")
    excedent = D(r.ecart) > 0
    if (data.type_mouvement == TypeMouvement.ENCAISSEMENT) != excedent:
        raise HTTPException(400, "Un excedent se regularise par une recette, un manquant par une depense")
    if D(data.montant) != abs(D(r.ecart)):
        raise HTTPException(400, f"Le montant doit etre exactement celui de l'ecart : {abs(D(r.ecart)):.2f}")
    if data.id_compte != r.id_compte:
        raise HTTPException(400, f"L'operation doit porter sur le compte du rapprochement : « {r.compte.libelle_compte} »")
    attendue = date_ajustement(db, r)
    if data.date_mouvement != attendue:
        raise HTTPException(400, f"L'operation doit etre datee du {attendue:%d/%m/%Y} (date du rapprochement, ou lendemain de la cloture)")


def lier(db: Session, id_mouvement: int, id_rapprochement: int | None) -> None:
    """Rattache l'operation a l'ecart choisi (ou la detache si elle a change de categorie)."""
    for r in db.scalars(select(Rapprochement).where(Rapprochement.id_mouvement_ajustement == id_mouvement)).unique():
        if r.id_rapprochement != id_rapprochement:
            r.id_mouvement_ajustement = None
    if id_rapprochement:
        db.get(Rapprochement, id_rapprochement).id_mouvement_ajustement = id_mouvement
