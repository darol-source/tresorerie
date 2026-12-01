from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import get_current_user
from ..models import Categorie, MouvementTresorerie, Statut, TypeMouvement, Utilisateur
from ..services.decisionnel import tableau_decisionnel
from ..services.factures import totaux_creances_dettes
from ..services.flux import evolution_mensuelle
from ..services.previsions_recurrentes import synchroniser
from ..services.tresorerie import D, perimetre, somme_mouvements, soldes_comptes
from ..schemas import MouvementOut

router = APIRouter(prefix="/dashboard", tags=["Tableau de bord"])

ENC, DEC = TypeMouvement.ENCAISSEMENT, TypeMouvement.DECAISSEMENT


def repartition(db: Session, type_mouvement: TypeMouvement, ids_comptes: list[int] | None = None) -> list[dict]:
    M = MouvementTresorerie
    lignes = db.execute(
        select(Categorie.libelle_categorie, func.sum(M.montant))
        .join(Categorie, Categorie.id_categorie == M.id_categorie)
        .where(M.statut == Statut.VALIDE, M.type_mouvement == type_mouvement,
               *([M.id_compte.in_(ids_comptes)] if ids_comptes is not None else []))
        .group_by(Categorie.libelle_categorie)
        .order_by(func.sum(M.montant).desc())
    ).all()
    total = sum((D(m) for _, m in lignes), Decimal("0"))
    return [
        {"categorie": nom, "montant": D(m),
         "pourcentage": round(float(D(m) / total * 100), 2) if total else 0.0}
        for nom, m in lignes
    ]


@router.get("")
def tableau_de_bord(db: Session = Depends(get_db), _=Depends(get_current_user)):
    M = MouvementTresorerie
    aujourdhui = date.today()
    debut_mois = aujourdhui.replace(day=1)

    per = perimetre(db)  # source unique : comptes actifs en devise de base (voir services/tresorerie.py)
    ids = per.ids
    calcules = soldes_comptes(db, per.comptes)
    soldes = []
    for c in per.comptes:
        solde = calcules[c.id_compte]
        soldes.append({
            "id_compte": c.id_compte, "libelle": c.libelle_compte, "type": c.type_compte.value,
            "solde": solde, "seuil_minimum": D(c.seuil_minimum), "solde_faible": solde < D(c.seuil_minimum),
        })
    solde_total = sum((s["solde"] for s in soldes), Decimal("0"))

    tr = somme_mouvements(db, ENC, ids_comptes=ids)
    td = somme_mouvements(db, DEC, ids_comptes=ids)
    taux_depenses = round(float(td / tr * 100), 2) if tr else None  # cas TR = 0

    evolution = evolution_mensuelle(db, per)

    derniers = db.scalars(
        select(M).order_by(M.date_mouvement.desc(), M.id_mouvement.desc()).limit(8)
    ).unique().all()
    en_attente = db.scalar(select(func.count()).select_from(M).where(M.statut == Statut.BROUILLON)) or 0

    alertes = [f"Solde faible sur le compte {s['libelle']}" for s in soldes if s["solde_faible"]]
    if en_attente:
        alertes.append(f"{en_attente} operation(s) en attente de validation")

    tc, tdt = totaux_creances_dettes(db)

    return {
        "solde_total": solde_total,
        "total_recettes": tr,
        "total_depenses": td,
        "variation_nette": tr - td,
        "taux_depenses": taux_depenses,
        "recettes_jour": somme_mouvements(db, ENC, debut=aujourdhui, fin=aujourdhui, ids_comptes=ids),
        "depenses_jour": somme_mouvements(db, DEC, debut=aujourdhui, fin=aujourdhui, ids_comptes=ids),
        "recettes_mois": somme_mouvements(db, ENC, debut=debut_mois, fin=aujourdhui, ids_comptes=ids),
        "depenses_mois": somme_mouvements(db, DEC, debut=debut_mois, fin=aujourdhui, ids_comptes=ids),
        "soldes_comptes": soldes,
        "recettes_par_categorie": repartition(db, ENC, ids),
        "depenses_par_categorie": repartition(db, DEC, ids),
        "evolution": evolution[-12:],
        "dernieres_transactions": [MouvementOut.model_validate(m) for m in derniers],
        "operations_en_attente": en_attente,
        "total_creances": tc,
        "total_dettes": tdt,
        "position_nette": tc - tdt,
        "alertes": alertes,
        # ajouts (non utilises par l'assistant) : perimetre de consolidation explicite
        "devise": settings.devise_base,
        "comptes_exclus_devise": [{"id_compte": c.id_compte, "libelle": c.libelle_compte, "devise": c.devise} for c in per.exclus],
    }


@router.get("/decisionnel")
def decisionnel(periode: str = Query("mois", pattern="^(mois|trimestre|annee)$"), horizon: int = Query(90, ge=7, le=365),
                db: Session = Depends(get_db), user: Utilisateur = Depends(get_current_user)):
    """Indicateurs, projection, comparaisons et decisions proposees : tout ce qu'affiche l'ecran d'accueil."""
    synchroniser(db)  # les previsions recurrentes entrent dans la projection et les budgets
    return tableau_decisionnel(db, user.role_libelle, periode, horizon)
