import json
from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import ROLES_VALIDATION, get_current_user, require_roles
from ..models import Cloture, CompteTresorerie, MouvementTresorerie, Statut, Utilisateur
from ..schemas import ClotureIn, ClotureOut, ReouvertureIn
from ..services.cloture import date_verrou
from ..services.tresorerie import soldes_comptes

router = APIRouter(prefix="/clotures", tags=["Cloture de periode"])


def photo_soldes(db: Session, jusqua: date) -> list[dict]:
    comptes = list(db.scalars(select(CompteTresorerie).where(CompteTresorerie.actif.is_(True)).order_by(CompteTresorerie.id_compte)))
    soldes = soldes_comptes(db, comptes, jusqua)
    return [{"compte": c.libelle_compte, "devise": c.devise, "solde": str(soldes.get(c.id_compte))} for c in comptes]


def brouillons_jusqua(db: Session, jusqua: date) -> list[MouvementTresorerie]:
    return list(db.scalars(select(MouvementTresorerie).where(
        MouvementTresorerie.statut == Statut.BROUILLON, MouvementTresorerie.date_mouvement <= jusqua)
        .order_by(MouvementTresorerie.date_mouvement)).unique())


def sortie(c: Cloture) -> ClotureOut:
    out = ClotureOut.model_validate(c)
    out.soldes = json.loads(c.soldes_json) if c.soldes_json else []
    return out


def charger(db: Session, id_cloture: int) -> Cloture:
    c = db.get(Cloture, id_cloture)
    if not c:
        raise HTTPException(404, "Cloture introuvable")
    return c


@router.get("/etat")
def etat(db: Session = Depends(get_db), _=Depends(get_current_user)):
    """Derniere date verrouillee (ou null) : sert a limiter les dates proposees dans les formulaires."""
    return {"verrou": date_verrou(db)}


@router.get("/apercu")
def apercu(date_fin: date, db: Session = Depends(get_db), _=Depends(get_current_user)):
    """Ce que verrouillerait une cloture a cette date : operations a valider (bloquantes) et photo des soldes."""
    en_attente = brouillons_jusqua(db, date_fin)
    return {"date_fin": date_fin, "verrou_actuel": date_verrou(db), "soldes": photo_soldes(db, date_fin),
            "brouillons": [{"reference": m.reference, "date_mouvement": m.date_mouvement, "libelle": m.libelle, "montant": m.montant} for m in en_attente[:10]],
            "nb_brouillons": len(en_attente)}


@router.get("", response_model=list[ClotureOut])
def lister(db: Session = Depends(get_db), _=Depends(get_current_user)):
    return [sortie(c) for c in db.scalars(select(Cloture).order_by(Cloture.date_fin.desc(), Cloture.id_cloture.desc())).unique()]


@router.post("", response_model=ClotureOut, status_code=201)
def cloturer(data: ClotureIn, db: Session = Depends(get_db), user: Utilisateur = Depends(require_roles(*ROLES_VALIDATION))):
    if data.date_fin > date.today():
        raise HTTPException(400, "On ne peut pas cloturer une periode qui n'est pas terminee")
    verrou = date_verrou(db)
    if verrou and data.date_fin <= verrou:
        raise HTTPException(400, f"Une cloture existe deja jusqu'au {verrou.strftime('%d/%m/%Y')} : choisissez une date posterieure")
    en_attente = brouillons_jusqua(db, data.date_fin)
    if en_attente:
        refs = ", ".join(m.reference for m in en_attente[:3]) + ("…" if len(en_attente) > 3 else "")
        raise HTTPException(400, f"{len(en_attente)} operation(s) encore a valider ou a annuler avant la cloture : {refs}")
    c = Cloture(date_fin=data.date_fin, commentaire=data.commentaire, id_utilisateur=user.id_utilisateur,
                soldes_json=json.dumps(photo_soldes(db, data.date_fin), ensure_ascii=False)[:4000])
    db.add(c)
    db.commit()
    return sortie(charger(db, c.id_cloture))


@router.post("/{id_cloture}/rouvrir", response_model=ClotureOut)
def rouvrir(id_cloture: int, data: ReouvertureIn, db: Session = Depends(get_db), user: Utilisateur = Depends(require_roles(*ROLES_VALIDATION))):
    """Rouvre la derniere cloture seulement (on ne perce pas un mois ferme sous un mois plus recent ferme). Le motif est conserve."""
    c = charger(db, id_cloture)
    if not c.actif:
        raise HTTPException(400, "Cette cloture est deja rouverte")
    if date_verrou(db) != c.date_fin:
        raise HTTPException(400, "Seule la derniere cloture peut etre rouverte : rouvrez d'abord les plus recentes")
    c.actif = False
    c.motif_reouverture = data.motif
    c.id_utilisateur_reouverture = user.id_utilisateur
    c.date_reouverture = datetime.now()
    db.commit()
    return sortie(charger(db, id_cloture))
