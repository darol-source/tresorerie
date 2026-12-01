"""Recherche globale : un mot, un numero ou un montant, dans les operations, transferts, factures, commandes, tiers et comptes."""
from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from ..models import (Client, Commande, CompteTresorerie, Facture, FactureReelle, Fournisseur, MouvementTresorerie, SensCommande, Statut, Transfert,
                      TypeCommande, TypeFacture, TypeMouvement)

router = APIRouter(prefix="/recherche", tags=["Recherche"])
PAR_TYPE = 5


def montant_cherche(q: str) -> Decimal | None:
    """« 1 500 000 » ou « 1500000,50 » ; None si la saisie n'est pas un montant."""
    texte = "".join(q.split()).replace(",", ".")
    if not texte.replace(".", "", 1).isdigit() or len(texte) > 16:
        return None
    try:
        return Decimal(texte)
    except InvalidOperation:
        return None


@router.get("")
def rechercher(q: str = Query(min_length=2, max_length=80), db: Session = Depends(get_db), _=Depends(get_current_user)):
    q = " ".join(q.split())
    montant = montant_cherche(q)

    def chercher(modele, textes, colonne_montant=None, ordre=None):
        criteres = [col.icontains(q, autoescape=True) for col in textes]
        if montant is not None and colonne_montant is not None:
            criteres.append(colonne_montant == montant)
        stmt = select(modele).where(or_(*criteres))
        return db.scalars(stmt.order_by(ordre if ordre is not None else textes[0]).limit(PAR_TYPE)).unique().all()

    resultats: list[dict] = []

    def ajouter(genre, titre, detail, page, cherche, montant_ligne=None, jour=None):
        resultats.append({"type": genre, "titre": titre, "detail": detail, "page": page, "cherche": cherche,
                          "montant": montant_ligne, "date": jour})

    for modele, nom, page, genre in ((Client, Client.nom_client, "tiers", "Client"), (Fournisseur, Fournisseur.nom_fournisseur, "tiers-achats", "Fournisseur")):
        for t in chercher(modele, [nom, modele.telephone, modele.email]):
            libelle = getattr(t, nom.key)
            ajouter(genre, libelle, t.telephone or t.email or "", page, libelle)
    for c in chercher(CompteTresorerie, [CompteTresorerie.libelle_compte, CompteTresorerie.numero_compte, CompteTresorerie.banque]):
        ajouter("Compte", c.libelle_compte, c.banque or "", "comptes", c.libelle_compte)

    M = MouvementTresorerie
    for m in chercher(M, [M.libelle, M.reference, M.reference_paiement], M.montant, M.id_mouvement.desc()):
        genre = "Recette" if m.type_mouvement == TypeMouvement.ENCAISSEMENT else "Dépense"
        etat = {Statut.BROUILLON: " · en attente", Statut.ANNULE: " · annulée"}.get(m.statut, "")
        ajouter(genre, m.libelle, f"{m.reference} · {m.compte_libelle}{etat}", "mouvements", m.reference, m.montant, m.date_mouvement)

    T = Transfert
    for t in chercher(T, [T.reference, T.motif], T.montant, T.id_transfert.desc()):
        ajouter("Transfert", t.motif or f"{t.source_libelle} → {t.destination_libelle}", t.reference, "transferts", t.reference, t.montant, t.date_transfert)

    F = Facture
    tiers_f = [F.client.has(Client.nom_client.icontains(q, autoescape=True)), F.fournisseur.has(Fournisseur.nom_fournisseur.icontains(q, autoescape=True))]
    criteres = [F.reference.icontains(q, autoescape=True), F.description.icontains(q, autoescape=True),
                F.reelle.has(FactureReelle.numero.icontains(q, autoescape=True)), *tiers_f]
    if montant is not None:
        criteres.append(F.montant == montant)
    for f in db.scalars(select(F).where(or_(*criteres)).order_by(F.id_facture.desc()).limit(PAR_TYPE)).unique():
        creance = f.type_facture == TypeFacture.CREANCE
        tiers = f.client.nom_client if f.client else f.fournisseur.nom_fournisseur if f.fournisseur else ""
        ajouter("Créance" if creance else "Dette", tiers, f"{f.numero_reel + ' · ' if f.numero_reel else ''}{f.reference}{' · annulée' if f.annulee else ''}",
                "factures" if creance else "factures-achats", f.reference, f.montant, f.date_echeance)

    C = Commande
    criteres = [C.reference.icontains(q, autoescape=True), C.numero_document.icontains(q, autoescape=True), C.description.icontains(q, autoescape=True),
                C.client.has(Client.nom_client.icontains(q, autoescape=True)), C.fournisseur.has(Fournisseur.nom_fournisseur.icontains(q, autoescape=True))]
    if montant is not None:
        criteres.append(C.montant == montant)
    for c in db.scalars(select(C).where(or_(*criteres)).order_by(C.id_commande.desc()).limit(PAR_TYPE)).unique():
        client = c.sens == SensCommande.CLIENT
        genre = ("Devis" if c.type_commande == TypeCommande.DEVIS else "Commande") + (" client" if client else " fournisseur")
        numero = c.numero_document or c.reference
        page = "commandes" if client else "commandes-achats"
        if c.location:
            genre, page = "Location" if c.type_commande != TypeCommande.DEVIS else "Projet de location", "locations"
        ajouter(genre, c.tiers_nom, numero, page, numero, c.montant, c.date_paiement_prevue)

    return resultats
