from datetime import date, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db, verrouiller_ligne
from ..deps import DG, RF, ROLES_SAISIE, get_current_user, require_roles
from ..models import (Categorie, CompteTresorerie, LienPrevision, MouvementTresorerie, Nature, Prevision, Statut,
                      StatutPrevision, TypeMouvement, Utilisateur)
from ..schemas import DoublonIn, MouvementOut, PrevisionIn, PrevisionOut, RealisationIn
from ..services import locations, previsions_liees
from ..services.factures import factures_ouvertes
from ..services.previsions_recurrentes import synchroniser
from ..services.flux import flux_prevus
from ..services.tresorerie import D, perimetre, somme_mouvements, soldes_comptes

router = APIRouter(prefix="/previsions", tags=["Previsions de tresorerie"])
ENC, DEC = TypeMouvement.ENCAISSEMENT, TypeMouvement.DECAISSEMENT


def cle_periode(d: date, granularite: str, aujourdhui: date) -> str:
    d = max(d, aujourdhui)  # les echeances depassees tombent dans la premiere periode
    if granularite == "jour":
        return d.isoformat()
    if granularite == "semaine":
        return (d - timedelta(days=d.weekday())).isoformat()
    return f"{d.year}-{d.month:02d}"


@router.get("", response_model=list[PrevisionOut])
def lister(statut: StatutPrevision | None = None, db: Session = Depends(get_db), _=Depends(get_current_user)):
    synchroniser(db)  # les regles recurrentes alimentent toujours les 12 prochains mois
    stmt = select(Prevision).order_by(Prevision.date_prevue, Prevision.id_prevision)
    if statut:
        stmt = stmt.where(Prevision.statut == statut)
    prises = previsions_liees.reservations(db)
    sorties = [PrevisionOut.model_validate(p) for p in db.scalars(stmt)]
    for s in sorties:
        s.reservee_par = prises.get(s.id_prevision) if s.statut == StatutPrevision.PREVU else None
    return sorties


@router.get("/correspondances")
def correspondances(type_mouvement: TypeMouvement, id_categorie: int, date_mouvement: date, montant: Decimal = Query(gt=0),
                    id_mouvement: int | None = None, db: Session = Depends(get_db), _=Depends(require_roles(*ROLES_SAISIE))):
    """Previsions que l'operation en cours de saisie pourrait payer, et la reponse deja donnee."""
    synchroniser(db)
    trouvees = previsions_liees.candidates(db, type_mouvement, id_categorie, montant, date_mouvement, id_mouvement)
    lien = db.get(LienPrevision, id_mouvement) if id_mouvement else None
    return {"previsions": [PrevisionOut.model_validate(p) for p in trouvees],
            "reponse": (lien.id_prevision or 0) if lien else None, "solder": bool(lien and lien.solder)}


@router.get("/doublons")
def doublons(db: Session = Depends(get_db), _=Depends(require_roles(*ROLES_SAISIE))):
    synchroniser(db)
    return [{"mouvement": MouvementOut.model_validate(mv), "previsions": [PrevisionOut.model_validate(p) for p in liste]}
            for mv, liste in previsions_liees.doublons(db)]


@router.post("/doublons/{id_mouvement}", status_code=204)
def repondre_doublon(id_mouvement: int, data: DoublonIn, db: Session = Depends(get_db), _=Depends(require_roles(*ROLES_SAISIE))):
    """« C'est la meme » : la prevision est realisee. « Non » : l'operation n'est plus proposee."""
    mv = verrouiller_ligne(db, MouvementTresorerie, id_mouvement)
    if not mv:
        raise HTTPException(404, "Mouvement introuvable")
    if mv.statut != Statut.VALIDE or previsions_liees.hors_question(mv):
        raise HTTPException(400, "Cette operation ne peut pas etre rapprochee d'une prevision")
    if db.get(LienPrevision, id_mouvement) or previsions_liees.deja_realisee_par(db, id_mouvement):
        raise HTTPException(400, "Une reponse a deja ete donnee pour cette operation")
    if data.id_prevision:
        p = verrouiller_ligne(db, Prevision, data.id_prevision)
        previsions_liees.verifier_disponible(db, p, mv)
        previsions_liees.realiser_avec(db, p, mv, data.solder)
    db.add(LienPrevision(id_mouvement=id_mouvement, id_prevision=data.id_prevision, solder=data.solder))
    db.commit()


def verifier_categorie(db: Session, id_categorie: int | None, type_prevision: TypeMouvement) -> None:
    """Une prevision de depense se rattache a une categorie de depense (et inversement) : c'est ce qui l'alimente dans le budget."""
    if id_categorie is None:
        return
    c = db.get(Categorie, id_categorie)
    if not c or not c.actif:
        raise HTTPException(400, "Categorie inconnue ou inactive")
    if c.reservee_reglement:
        raise HTTPException(400, "Cette categorie sert uniquement a regler une facture : les creances et dettes sont deja comptees dans les previsions")
    if c.nature != (Nature.DEPENSE if type_prevision == DEC else Nature.RECETTE):
        raise HTTPException(400, "La categorie doit etre de nature " + ("depense" if type_prevision == DEC else "recette"))


@router.post("", response_model=PrevisionOut, status_code=201)
def creer(data: PrevisionIn, db: Session = Depends(get_db), user: Utilisateur = Depends(require_roles(DG, RF))):
    verifier_categorie(db, data.id_categorie, data.type_prevision)
    if data.id_compte and not db.get(CompteTresorerie, data.id_compte):
        raise HTTPException(400, "Compte inconnu")
    p = Prevision(**data.model_dump(), id_utilisateur=user.id_utilisateur)
    db.add(p)
    db.commit()
    db.refresh(p)
    return p


@router.put("/{id_prevision}/annuler", response_model=PrevisionOut)
def annuler(id_prevision: int, db: Session = Depends(get_db), _=Depends(require_roles(DG, RF))):
    p = db.get(Prevision, id_prevision)
    if not p:
        raise HTTPException(404, "Prevision introuvable")
    if p.statut != StatutPrevision.PREVU:
        raise HTTPException(400, "Seule une prevision en attente peut etre annulee")
    operation = previsions_liees.reservations(db).get(id_prevision)
    if operation:
        raise HTTPException(400, f"L'operation {operation} en attente paie cette prevision : refusez-la d'abord")
    p.statut = StatutPrevision.ANNULE
    db.commit()
    return p


@router.post("/{id_prevision}/realiser", response_model=PrevisionOut)
def realiser(id_prevision: int, data: RealisationIn, db: Session = Depends(get_db),
             _=Depends(require_roles(*ROLES_SAISIE))):
    """Lie la prevision a l'operation reelle : elle sort du solde previsionnel (pas de double comptage)."""
    mv = verrouiller_ligne(db, MouvementTresorerie, data.id_mouvement)  # operation d'abord : voir l'ordre des verrous
    p = verrouiller_ligne(db, Prevision, id_prevision)
    if not p or not mv:
        raise HTTPException(404, "Prevision ou mouvement introuvable")
    previsions_liees.verifier_disponible(db, p, mv)
    if mv.statut != Statut.VALIDE:
        raise HTTPException(400, "Seule une operation validee peut realiser une prevision")
    if previsions_liees.deja_realisee_par(db, mv.id_mouvement):
        raise HTTPException(400, "Cette operation realise deja une autre prevision")
    previsions_liees.realiser_avec(db, p, mv, data.solder)
    db.commit()
    return p


@router.get("/solde")
def solde_previsionnel(jusqua: date | None = None, granularite: str = Query("mois", pattern="^(jour|semaine|mois)$"),
                       inclure_echeances: bool = True, inclure_devis: bool = False, db: Session = Depends(get_db), _=Depends(get_current_user)):
    """SP = SA + EP - DP, ventile par periode, avec detection des periodes a risque."""
    synchroniser(db)
    aujourdhui = date.today()
    jusqua = jusqua or aujourdhui + timedelta(days=90)
    if jusqua < aujourdhui:
        raise HTTPException(400, "La date limite doit etre dans le futur")

    per = perimetre(db)  # meme perimetre que le tableau de bord et les rapports
    comptes = per.comptes
    sa = sum(soldes_comptes(db, comptes).values(), Decimal("0"))
    seuil = sum((D(c.seuil_minimum) for c in comptes), Decimal("0"))

    flux, cmd = flux_prevus(db, jusqua, inclure_echeances, inclure_devis)

    periodes: dict[str, dict] = {}
    for d, type_mv, montant in flux:
        p = periodes.setdefault(cle_periode(d, granularite, aujourdhui),
                                {"encaissements": Decimal("0"), "decaissements": Decimal("0")})
        p["encaissements" if type_mv == ENC else "decaissements"] += montant

    resultat, cumul = [], sa
    for cle in sorted(periodes):
        p = periodes[cle]
        cumul += p["encaissements"] - p["decaissements"]
        risque = "NEGATIF" if cumul < 0 else "SOUS_SEUIL" if cumul < seuil else None
        resultat.append({"periode": cle, **p, "solde_previsionnel": cumul, "risque": risque})

    ep = sum((p["encaissements"] for p in periodes.values()), Decimal("0"))
    dp = sum((p["decaissements"] for p in periodes.values()), Decimal("0"))
    return {
        "solde_actuel": sa, "seuil_total": seuil, "jusqua": jusqua, "granularite": granularite,
        "total_encaissements": ep, "total_decaissements": dp, "solde_previsionnel": sa + ep - dp,
        "periodes": resultat, "periodes_a_risque": sum(1 for p in resultat if p["risque"]),
        "locations": locations.attendues(db, jusqua, inclure_devis, factures_ouvertes(db) if inclure_echeances else []),
        "commandes": {"nombre": len(cmd["flux"]), "encaissements": cmd["encaissements"], "decaissements": cmd["decaissements"],
                      "devis_inclus": inclure_devis, "devis_exclus": cmd["devis_exclus"]},
    }


@router.get("/realisation")
def realisation(debut: date, fin: date, db: Session = Depends(get_db), _=Depends(get_current_user)):
    """Compare previsions et realisations : E = reel - prevu, TRP et TDP en pourcentage."""
    if debut > fin:
        raise HTTPException(400, "Periode invalide")
    prevu = {ENC: Decimal("0"), DEC: Decimal("0")}
    for p in db.scalars(select(Prevision).where(Prevision.statut != StatutPrevision.ANNULE,
                                                Prevision.date_prevue >= debut, Prevision.date_prevue <= fin)):
        prevu[p.type_prevision] += D(p.montant)
    ids = perimetre(db).ids
    reel = {ENC: somme_mouvements(db, ENC, debut=debut, fin=fin, ids_comptes=ids),
            DEC: somme_mouvements(db, DEC, debut=debut, fin=fin, ids_comptes=ids)}

    def ligne(t):
        return {"prevu": prevu[t], "reel": reel[t], "ecart": reel[t] - prevu[t],
                "taux_realisation": round(float(reel[t] / prevu[t] * 100), 2) if prevu[t] else None}

    return {"debut": debut, "fin": fin, "recettes": ligne(ENC), "depenses": ligne(DEC)}
