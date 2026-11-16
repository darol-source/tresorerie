from datetime import date, datetime, time

from fastapi import APIRouter, Depends, Query
from sqlalchemy import distinct, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import ROLES_AUDIT, require_roles
from ..models import JournalAudit
from ..schemas import JournalOut
from ..services import exports
from ..services.audit import journaliser

router = APIRouter(prefix="/journal", tags=["Journal d'activité"])
FORMAT = Query("xlsx", alias="format", pattern="^(xlsx|pdf|csv)$")


def _requete(date_debut, date_fin, id_utilisateur, action, entite, id_entite, q):
    J = JournalAudit
    stmt = select(J).order_by(J.id_journal.desc())
    if date_debut:
        stmt = stmt.where(J.date_action >= datetime.combine(date_debut, time.min))
    if date_fin:
        stmt = stmt.where(J.date_action <= datetime.combine(date_fin, time.max))
    if id_utilisateur:
        stmt = stmt.where(J.id_utilisateur == id_utilisateur)
    if action:
        stmt = stmt.where(J.action == action)
    if entite:
        stmt = stmt.where(J.entite == entite)
    if id_entite:
        stmt = stmt.where(J.id_entite == id_entite)
    if q:
        stmt = stmt.where(J.description.ilike(f"%{q}%") | J.reference.ilike(f"%{q}%") | J.utilisateur_nom.ilike(f"%{q}%"))
    return stmt


@router.get("", response_model=list[JournalOut])
def lister(date_debut: date | None = None, date_fin: date | None = None, id_utilisateur: int | None = None,
           action: str | None = None, entite: str | None = None, id_entite: int | None = None, q: str | None = None,
           skip: int = 0, limit: int = Query(50, le=200), db: Session = Depends(get_db), _=Depends(require_roles(*ROLES_AUDIT))):
    return db.scalars(_requete(date_debut, date_fin, id_utilisateur, action, entite, id_entite, q).offset(skip).limit(limit)).all()


@router.get("/filtres")
def filtres(db: Session = Depends(get_db), _=Depends(require_roles(*ROLES_AUDIT))):
    J = JournalAudit
    utilisateurs = db.execute(select(J.id_utilisateur, J.utilisateur_nom).where(J.id_utilisateur.is_not(None)).distinct()).all()
    uniques = {i: n for i, n in utilisateurs}
    return {"utilisateurs": [{"id": i, "nom": n} for i, n in sorted(uniques.items(), key=lambda x: x[1])],
            "actions": sorted(db.scalars(select(distinct(J.action))).all())}


@router.get("/export")
def exporter(date_debut: date | None = None, date_fin: date | None = None, id_utilisateur: int | None = None,
             action: str | None = None, entite: str | None = None, id_entite: int | None = None, q: str | None = None,
             fmt: str = FORMAT, db: Session = Depends(get_db), _=Depends(require_roles(*ROLES_AUDIT))):
    lignes = db.scalars(_requete(date_debut, date_fin, id_utilisateur, action, entite, id_entite, q).limit(5000)).all()
    entetes = ["Date et heure", "Utilisateur", "Adresse IP", "Action", "Élément", "Référence", "Description"]
    data = [[l.date_action.strftime("%d/%m/%Y %H:%M:%S"), l.utilisateur_nom, l.adresse_ip or "", l.action, l.entite or "", l.reference or "", l.description] for l in lignes]
    journaliser(db, "EXPORT", f"Export {fmt.upper()} du journal d'activité ({len(data)} ligne(s))", details={"format": fmt, "lignes": len(data)})
    db.commit()
    return exports.reponse(fmt, "Journal d'activité", [("Journal", entetes, data)], "journal_activite")
