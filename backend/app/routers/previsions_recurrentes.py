
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import DG, RF, get_current_user, require_roles
from ..models import Categorie, PrevisionRecurrente, StatutPrevision, Utilisateur
from ..schemas import PrevisionRecurrenteIn, PrevisionRecurrenteOut
from ..services import previsions_liees
from ..services.previsions_recurrentes import generer, occurrences_a_venir, synchroniser
from .previsions import verifier_categorie

router = APIRouter(prefix="/previsions-recurrentes", tags=["Previsions recurrentes"])
GERER = (DG, RF)


def charger(db: Session, id_recurrence: int) -> PrevisionRecurrente:
    r = db.get(PrevisionRecurrente, id_recurrence)
    if not r:
        raise HTTPException(404, "Prevision recurrente introuvable")
    return r


def sortie(db: Session, r: PrevisionRecurrente) -> PrevisionRecurrenteOut:
    out = PrevisionRecurrenteOut.model_validate(r)
    c = db.get(Categorie, r.id_categorie) if r.id_categorie else None
    out.categorie_libelle = c.libelle_categorie if c else None
    a_venir = occurrences_a_venir(db, r.id_recurrence)
    out.nb_a_venir = len(a_venir)
    out.prochaine_date = a_venir[0].date_prevue if a_venir else None
    return out


@router.get("", response_model=list[PrevisionRecurrenteOut])
def lister(db: Session = Depends(get_db), _=Depends(get_current_user)):
    synchroniser(db)
    regles = db.scalars(select(PrevisionRecurrente).order_by(PrevisionRecurrente.actif.desc(), PrevisionRecurrente.libelle)).all()
    return [sortie(db, r) for r in regles]


@router.post("", response_model=PrevisionRecurrenteOut, status_code=201)
def creer(data: PrevisionRecurrenteIn, db: Session = Depends(get_db), user: Utilisateur = Depends(require_roles(*GERER))):
    verifier_categorie(db, data.id_categorie, data.type_prevision)
    r = PrevisionRecurrente(**data.model_dump(), id_utilisateur=user.id_utilisateur)
    db.add(r)
    db.flush()
    generer(db, r)
    db.commit()
    return sortie(db, charger(db, r.id_recurrence))


@router.put("/{id_recurrence}", response_model=PrevisionRecurrenteOut)
def modifier(id_recurrence: int, data: PrevisionRecurrenteIn, db: Session = Depends(get_db), _=Depends(require_roles(*GERER))):
    """Montant, libelle ou sens : appliques aux previsions futures en attente. Jour, frequence ou dates : ces previsions sont
    recalculees. Le passe, ce qui est realise et ce qui a ete annule a la main ne bougent pas."""
    r = charger(db, id_recurrence)
    if not r.actif:
        raise HTTPException(400, "Cette prevision recurrente est arretee")
    verifier_categorie(db, data.id_categorie, data.type_prevision)
    calendrier_change = (r.frequence, r.jour_du_mois, r.date_debut, r.date_fin) != (data.frequence, data.jour_du_mois, data.date_debut, data.date_fin)
    avant = occurrences_a_venir(db, id_recurrence)
    for champ, valeur in data.model_dump().items():
        setattr(r, champ, valeur)
    if calendrier_change:
        prises = previsions_liees.reservations(db)
        gardees = [p for p in avant if p.id_prevision in prises]  # une saisie en attente les paie
        for p in avant:
            if p not in gardees:
                previsions_liees.oublier_liens(db, p.id_prevision)
                db.delete(p)
        db.flush()
        generer(db, r)
    else:
        for p in avant:
            p.libelle, p.montant, p.type_prevision, p.id_categorie = r.libelle, r.montant, r.type_prevision, r.id_categorie
    db.commit()
    return sortie(db, charger(db, id_recurrence))


@router.post("/{id_recurrence}/arreter", response_model=PrevisionRecurrenteOut)
def arreter(id_recurrence: int, db: Session = Depends(get_db), _=Depends(require_roles(*GERER))):
    """Arrete la regle et annule les previsions futures encore en attente (les autres sont conservees)."""
    r = charger(db, id_recurrence)
    if not r.actif:
        raise HTTPException(400, "Deja arretee")
    r.actif = False
    prises = previsions_liees.reservations(db)
    for p in occurrences_a_venir(db, id_recurrence):
        if p.id_prevision not in prises:  # celle qu'une saisie en attente paie est conservee
            p.statut = StatutPrevision.ANNULE
    db.commit()
    return sortie(db, charger(db, id_recurrence))
