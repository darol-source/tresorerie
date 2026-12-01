"""Devis et bons de commande : part restant a facturer et flux de tresorerie prevus.

Regle anti double comptage : le reste d'une commande = montant - factures liees non annulees. Chaque facture compte ensuite a son
echeance (services/factures.py) jusqu'a son paiement, de sorte qu'un meme ariary n'est jamais prevu deux fois."""
from datetime import date
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import verrouiller_ligne
from ..models import (PieceCommande, Commande, Facture, MouvementTresorerie, SensCommande, Statut, StatutCommande, TypeCommande, TypeFacture,
                       TypeMouvement)
from ..schemas import CommandeOut
from .factures import construire_plan, detail_echeances, payes_par_facture
from .tresorerie import D

ZERO = Decimal("0")


def facture_par_commande(db: Session) -> dict[int, Decimal]:
    lignes = db.execute(
        select(Facture.id_commande, func.sum(Facture.montant))
        .where(Facture.id_commande.is_not(None), Facture.annulee.is_(False))
        .group_by(Facture.id_commande)).all()
    return {i: D(m) for i, m in lignes}


def encaisse_par_commande(db: Session) -> dict[int, Decimal]:
    """Mouvements VALIDES qui reglent un bon de commande en une seule fois : recette (client) ou depense (fournisseur)."""
    lignes = db.execute(
        select(MouvementTresorerie.id_commande, func.sum(MouvementTresorerie.montant))
        .where(MouvementTresorerie.id_commande.is_not(None), MouvementTresorerie.statut == Statut.VALIDE)
        .group_by(MouvementTresorerie.id_commande)).all()
    return {i: D(m) for i, m in lignes}


def reste_commande(db: Session, commande: Commande) -> Decimal:
    facture = D(db.scalar(select(func.coalesce(func.sum(Facture.montant), 0)).where(
        Facture.id_commande == commande.id_commande, Facture.annulee.is_(False))))
    return D(commande.montant) - facture - encaisse_par_commande(db).get(commande.id_commande, ZERO)


def reglement_direct(db: Session, id_commande: int, sauf: int | None = None) -> MouvementTresorerie | None:
    """Reglement en une fois (brouillon ou valide) deja enregistre sur le bon, hors operation `sauf`."""
    M = MouvementTresorerie
    stmt = select(M).where(M.id_commande == id_commande, M.statut != Statut.ANNULE)
    if sauf is not None:
        stmt = stmt.where(M.id_mouvement != sauf)
    return db.scalars(stmt.limit(1)).first()


def verifier_reglement_commande(db: Session, id_commande: int, mouvement, id_courant: int | None = None) -> None:
    """Regles d'un reglement direct, appliquees a la creation, a la modification ET a la validation.

    `mouvement` : donnees saisies ou operation en base. Un tiers laisse vide est repris du bon de commande."""
    c = verrouiller_ligne(db, Commande, id_commande)
    if not c or c.statut != StatutCommande.OUVERTE or c.type_commande != TypeCommande.BON_COMMANDE:
        raise HTTPException(400, "Le bon de commande de ce reglement n'est plus ouvert : annulez l'operation")
    client = c.sens == SensCommande.CLIENT
    nom = "contrat de location" if c.location else "bon de commande"
    if mouvement.type_mouvement != (TypeMouvement.ENCAISSEMENT if client else TypeMouvement.DECAISSEMENT):
        raise HTTPException(400, "Le type d'operation ne correspond pas au bon de commande")
    if mouvement.id_facture:
        raise HTTPException(400, "Un reglement de bon de commande ne peut pas etre rattache en plus a une facture")
    for champ in ("id_client", "id_fournisseur"):
        saisi, attendu = getattr(mouvement, champ), getattr(c, champ)
        if saisi is not None and saisi != attendu:
            raise HTTPException(400, "Le client ou fournisseur doit etre celui du bon de commande")
        setattr(mouvement, champ, attendu)
    if facture_par_commande(db).get(id_commande):
        raise HTTPException(400, "Ce bon de commande a deja une facture : annulez ce reglement et payez la facture")
    autre = reglement_direct(db, id_commande, id_courant)
    if autre:
        raise HTTPException(400, f"Ce bon de commande a deja un autre reglement : {autre.reference}")
    reste = reste_commande(db, c)
    if D(mouvement.montant) != reste:
        raise HTTPException(400, f"Le montant doit etre egal au reste du {nom} ({reste:,.2f} Ar)".replace(",", " "))


def contexte(db: Session) -> dict:
    """Donnees calculees une fois pour toute une liste de commandes."""
    liees = set(db.scalars(select(MouvementTresorerie.id_commande).where(
        MouvementTresorerie.id_commande.is_not(None), MouvementTresorerie.statut != Statut.ANNULE)))
    documents = set(db.scalars(select(PieceCommande.id_commande)))
    return {"factures": facture_par_commande(db), "directs": encaisse_par_commande(db), "liees": liees, "documents": documents}


def enrichir(c: Commande, ctx: dict) -> CommandeOut:
    out = CommandeOut.model_validate(c)
    out.a_document = c.id_commande in ctx["documents"]
    facture = ctx["factures"].get(c.id_commande, ZERO)
    direct = ctx["directs"].get(c.id_commande, ZERO)
    out.montant_facture = facture
    out.montant_encaisse = direct
    out.reste_a_facturer = max(D(c.montant) - facture - direct, ZERO)
    out.recette_enregistree = c.id_commande in ctx["liees"]
    if c.statut == StatutCommande.ANNULEE:
        out.statut_facturation = "ANNULEE"
    elif c.type_commande == TypeCommande.DEVIS:
        out.statut_facturation = "DEVIS"
    elif out.reste_a_facturer <= 0:
        out.statut_facturation = "ENCAISSEE" if direct > 0 and facture == 0 else "FACTUREE"
    else:
        out.statut_facturation = "PARTIELLE" if facture > 0 else "A_FACTURER"
    return out


def flux_commandes(db: Session, jusqua: date, inclure_devis: bool = False) -> dict:
    """Flux prevus par les commandes ouvertes jusqu'a `jusqua`. Les devis ne sont comptes que si `inclure_devis` ;
    sinon leur total est renvoye a part (`devis_exclus`) pour que l'ecran puisse le montrer."""
    factures = facture_par_commande(db)
    directs = encaisse_par_commande(db)
    flux: list[dict] = []
    exclus = {"encaissements": ZERO, "decaissements": ZERO}
    enc = dec = ZERO
    for c in db.scalars(select(Commande).where(Commande.statut == StatutCommande.OUVERTE)).unique():
        reste = D(c.montant) - factures.get(c.id_commande, ZERO) - directs.get(c.id_commande, ZERO)
        if reste <= 0:
            continue
        type_mv = TypeMouvement.ENCAISSEMENT if c.sens == SensCommande.CLIENT else TypeMouvement.DECAISSEMENT
        loc = c.location
        if loc and loc.mode == "PAR_MOIS" and reste == D(c.montant):  # loyers pas encore en creance : chacun a sa date
            parts = construire_plan(reste, loc.nb_mensualites, loc.date_premiere_echeance)
        else:
            parts = [(reste, c.date_paiement_prevue)]
        for montant, jour in parts:
            if jour > jusqua:
                continue
            if c.type_commande == TypeCommande.DEVIS and not inclure_devis:
                exclus["encaissements" if type_mv == TypeMouvement.ENCAISSEMENT else "decaissements"] += montant
                continue
            flux.append({"date": jour, "type": type_mv, "montant": montant})
            if type_mv == TypeMouvement.ENCAISSEMENT:
                enc += montant
            else:
                dec += montant
    return {"flux": flux, "encaissements": enc, "decaissements": dec, "devis_exclus": exclus}


def engage_commandes(db: Session, id_categorie: int, debut: date, fin: date) -> Decimal:
    """Depenses deja engagees par des commandes fournisseur de cette categorie, pour le budget de la periode [debut, fin] :
    - la part non encore facturee des bons de commande ouverts (les devis ne comptent pas) ;
    - le reste a payer des factures fournisseur issues de ces commandes (leurs paiements sont deja dans le reel).
    La part facturee quitte la commande pour passer dans la facture : aucun ariary n'est compte deux fois."""
    total = ZERO
    factures = facture_par_commande(db)
    directs = encaisse_par_commande(db)
    for c in db.scalars(select(Commande).where(
            Commande.statut == StatutCommande.OUVERTE, Commande.sens == SensCommande.FOURNISSEUR,
            Commande.type_commande == TypeCommande.BON_COMMANDE, Commande.id_categorie == id_categorie)).unique():
        if debut <= c.date_paiement_prevue <= fin:
            total += max(D(c.montant) - factures.get(c.id_commande, ZERO) - directs.get(c.id_commande, ZERO), ZERO)
    payes = payes_par_facture(db)
    for f in db.scalars(select(Facture).join(Commande, Facture.id_commande == Commande.id_commande).where(
            Facture.annulee.is_(False), Facture.type_facture == TypeFacture.DETTE, Commande.id_categorie == id_categorie)).unique():
        # reste a payer des echeances (ou de la seule echeance) comprises dans la periode du budget
        for e in detail_echeances(f, payes.get(f.id_facture, ZERO), date.today()):
            if debut <= e["date_echeance"] <= fin:
                total += e["reste"]
    return total
