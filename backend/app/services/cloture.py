"""Cloture de periode : verrou sur les operations dont la date est anterieure ou egale a la derniere cloture active."""
from datetime import date

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Cloture


def date_verrou(db: Session) -> date | None:
    return db.scalar(select(func.max(Cloture.date_fin)).where(Cloture.actif.is_(True)))


def verifier_periode_ouverte(db: Session, d: date, action: str = "enregistrer") -> None:
    """Refuse toute ecriture dans une periode cloturee : on corrige par une ecriture datee apres la cloture."""
    verrou = date_verrou(db)
    if verrou and d <= verrou:
        raise HTTPException(400, f"Periode cloturee jusqu'au {verrou.strftime('%d/%m/%Y')} : impossible de {action} une operation datee du "
                                 f"{d.strftime('%d/%m/%Y')}. Corrigez par une ecriture datee apres la cloture, ou faites rouvrir la periode par le directeur general")
