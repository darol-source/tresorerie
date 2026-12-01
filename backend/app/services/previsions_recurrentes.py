"""Previsions recurrentes : une regle (salaires, loyer...) produit de vraies previsions pour les 12 prochains mois.

Ce sont des lignes normales de la table `prevision` : on peut donc les realiser, les annuler une par une, et le calcul du solde
previsionnel n'a rien de special a savoir. Un mois qui a deja son occurrence (meme annulee ou realisee) n'en recoit pas d'autre."""
import calendar
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import FrequenceRecurrence, Prevision, PrevisionRecurrente, StatutPrevision

HORIZON_MOIS = 12
PAS_MOIS = {FrequenceRecurrence.MENSUEL: 1, FrequenceRecurrence.TRIMESTRIEL: 3, FrequenceRecurrence.ANNUEL: 12}


def ajouter_mois(d: date, n: int) -> date:
    m = d.year * 12 + d.month - 1 + n
    annee, mois = divmod(m, 12)
    return date(annee, mois + 1, min(d.day, calendar.monthrange(annee, mois + 1)[1]))


def dates_prevues(rec: PrevisionRecurrente, depuis: date, jusqua: date) -> list[date]:
    """Dates de la regle comprises entre `depuis` et `jusqua`. Le jour 31 devient le dernier jour des mois plus courts."""
    pas = PAS_MOIS[rec.frequence]
    resultat: list[date] = []
    k = 0
    while True:
        m = rec.date_debut.year * 12 + rec.date_debut.month - 1 + k * pas
        annee, mois = divmod(m, 12)
        d = date(annee, mois + 1, min(rec.jour_du_mois, calendar.monthrange(annee, mois + 1)[1]))
        if d > jusqua or (rec.date_fin and d > rec.date_fin):
            return resultat
        if d >= rec.date_debut and d >= depuis:
            resultat.append(d)
        k += 1


def generer(db: Session, rec: PrevisionRecurrente, aujourdhui: date | None = None) -> int:
    """Cree les occurrences manquantes (a partir d'aujourd'hui). Renvoie le nombre de previsions creees."""
    aujourdhui = aujourdhui or date.today()
    # une seule echeance par mois : un changement de jour ne double pas un mois deja realise, annule ou en cours de paiement
    existantes = {(d.year, d.month) for d in db.scalars(select(Prevision.date_prevue).where(Prevision.id_recurrence == rec.id_recurrence))}
    n = 0
    for d in dates_prevues(rec, aujourdhui, ajouter_mois(aujourdhui, HORIZON_MOIS)):
        if (d.year, d.month) not in existantes:
            db.add(Prevision(type_prevision=rec.type_prevision, date_prevue=d, montant=rec.montant, libelle=rec.libelle,
                             id_categorie=rec.id_categorie, id_recurrence=rec.id_recurrence, id_utilisateur=rec.id_utilisateur))
            n += 1
    return n


def synchroniser(db: Session) -> int:
    """Complete les occurrences de toutes les regles actives (la fenetre de 12 mois glisse avec le temps)."""
    total = sum(generer(db, r) for r in db.scalars(select(PrevisionRecurrente).where(PrevisionRecurrente.actif.is_(True))))
    if total:
        db.commit()
    return total


def occurrences_a_venir(db: Session, id_recurrence: int, aujourdhui: date | None = None) -> list[Prevision]:
    aujourdhui = aujourdhui or date.today()
    return list(db.scalars(select(Prevision).where(
        Prevision.id_recurrence == id_recurrence, Prevision.statut == StatutPrevision.PREVU,
        Prevision.date_prevue >= aujourdhui).order_by(Prevision.date_prevue)))
