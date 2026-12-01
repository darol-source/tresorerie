"""Ce qu'une vente ou un achat peut regler : les bons de commande, ou les creances et dettes qui en viennent."""
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..models import (Categorie, Commande, Facture, MouvementTresorerie, SensCommande, Statut, StatutCommande, TypeCommande, TypeFacture,
                      TypeMouvement)
from .commandes import contexte, enrichir
from .factures import enrichir as enrichir_facture, payes_par_facture
from .tresorerie import D


def propositions(db: Session, type_mouvement: TypeMouvement, id_categorie: int, id_mouvement: int | None = None) -> list[dict]:
    """Reglements possibles pour cette categorie, avec tout ce qu'il faut pour pre-remplir le formulaire.
    - BON : bon confirme, sans facture ni autre reglement : il se paie en une fois, pour son montant entier ;
    - FACTURE : creance ou dette issue d'un bon : paiement partiel possible, hors montants deja saisis en attente.
    `id_mouvement` : operation en cours de modification, qui ne compte pas comme un autre reglement."""
    vente = type_mouvement == TypeMouvement.ENCAISSEMENT
    M = MouvementTresorerie
    en_cours = [m for m in db.scalars(select(M).where(M.statut != Statut.ANNULE, (M.id_commande.is_not(None)) | (M.id_facture.is_not(None)))).unique()
                if m.id_mouvement != id_mouvement]
    bons_pris = {m.id_commande for m in en_cours if m.id_commande}
    en_attente: dict[int, object] = {}
    for m in en_cours:
        if m.id_facture and m.statut == Statut.BROUILLON:
            en_attente[m.id_facture] = en_attente.get(m.id_facture, 0) + D(m.montant)

    ctx = contexte(db)
    # un ancien bon enregistre sans categorie reste proposable
    categorie = db.get(Categorie, id_categorie)
    locative = bool(categorie and categorie.locative)
    de_la_categorie = (Commande.id_categorie == id_categorie if locative
                       else or_(Commande.id_categorie == id_categorie, Commande.id_categorie.is_(None)))
    sorties: list[dict] = []
    commandes = db.scalars(select(Commande).where(
        Commande.sens == (SensCommande.CLIENT if vente else SensCommande.FOURNISSEUR), de_la_categorie,
        Commande.type_commande == TypeCommande.BON_COMMANDE, Commande.statut == StatutCommande.OUVERTE
    ).order_by(Commande.date_paiement_prevue, Commande.id_commande)).unique().all()
    for c in commandes:
        o = enrichir(c, ctx)
        if o.montant_facture or c.id_commande in bons_pris or o.reste_a_facturer <= 0:
            continue
        numero = c.numero_document or c.reference
        sorties.append({"genre": "BON", "id_commande": c.id_commande, "id_facture": None, "numero": numero, "tiers_nom": o.tiers_nom,
                        "id_client": c.id_client, "id_fournisseur": c.id_fournisseur, "reste": o.reste_a_facturer, "montant": o.reste_a_facturer,
                        "date_prevue": c.date_paiement_prevue, "libelle": f"{'Encaissement' if vente else 'Paiement'} {numero}",
                        "sans_contrat": locative and c.id_commande not in ctx["documents"]})

    payes = payes_par_facture(db)
    factures = db.execute(select(Facture, Commande).join(Commande, Facture.id_commande == Commande.id_commande).where(
        Facture.type_facture == (TypeFacture.CREANCE if vente else TypeFacture.DETTE), Facture.annulee.is_(False),
        de_la_categorie, Commande.statut == StatutCommande.OUVERTE
    ).order_by(Facture.date_echeance, Facture.id_facture)).unique().all()
    for f, c in factures:
        o = enrichir_facture(f, payes)
        disponible = o.reste - en_attente.get(f.id_facture, 0)
        if disponible <= 0:
            continue
        echeance = o.montant_echeance_courante or disponible
        sorties.append({"genre": "FACTURE", "id_commande": None, "id_facture": f.id_facture, "numero": f.numero_reel or f.reference,
                        "bon": c.numero_document or c.reference, "tiers_nom": o.tiers_nom, "id_client": f.id_client,
                        "id_fournisseur": f.id_fournisseur, "reste": disponible, "montant": min(D(echeance), D(disponible)),
                        "date_prevue": o.date_echeance_courante or f.date_echeance,
                        "libelle": (f"{'Loyer' if f.mode_reglement == 'PAR_MOIS' else 'Location'} {c.numero_document}" if locative
                                    else f"Paiement facture {f.numero_reel or f.reference}"),
                        "sans_contrat": locative and c.id_commande not in ctx["documents"]})
    return sorties
