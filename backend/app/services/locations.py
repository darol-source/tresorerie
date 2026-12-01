"""Location : l'entreprise loue des biens a ses clients.

Un contrat de location est une commande client completee par la table contrat_location. Il suit les regles des bons de commande,
avec deux differences : le contrat signe doit etre joint avant tout encaissement, et un contrat a loyers mensuels cree
lui-meme sa creance avec son plan, pour que chaque loyer entre dans les previsions a sa date."""
from datetime import date

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import (Categorie, CategorieLocative, Commande, EcheanceFacture, Facture, MouvementTresorerie, Nature, PieceCommande,
                      Prevision, Statut, StatutCommande, StatutPrevision, TypeCommande, TypeFacture, TypeMouvement, Utilisateur, ContratLocation)
from .commandes import encaisse_par_commande, facture_par_commande
from .factures import construire_plan
from .tresorerie import D, generer_reference

NOM_CATEGORIE = "Locatif"
MESSAGE_CONTRAT = "Joignez d'abord le contrat de location signe (section Location) : aucun encaissement n'est accepte sans lui"


def assurer_categorie(db: Session) -> None:
    """Cree la categorie « Locatif » au premier demarrage, ou adopte la categorie de recette qui porte deja ce nom."""
    if db.scalar(select(CategorieLocative).limit(1)):
        return
    memes = db.scalars(select(Categorie).where(func.lower(Categorie.libelle_categorie) == NOM_CATEGORIE.lower())).all()
    cat = next((c for c in memes if c.nature == Nature.RECETTE and not c.reservee_reglement), None)
    if not cat:
        cat = Categorie(libelle_categorie=f"{NOM_CATEGORIE} (recettes)" if memes else NOM_CATEGORIE, nature=Nature.RECETTE)
        db.add(cat)
    cat.exige_bon_commande, cat.actif = True, True
    db.flush()
    db.add(CategorieLocative(id_categorie=cat.id_categorie))
    db.commit()


def categorie_active(db: Session) -> Categorie:
    cat = db.scalar(select(Categorie).join(CategorieLocative, CategorieLocative.id_categorie == Categorie.id_categorie)
                    .where(Categorie.actif.is_(True)))
    if not cat:
        raise HTTPException(400, "La categorie de location est desactivee : reactivez-la dans Categories")
    return cat


def probleme(db: Session, categorie: Categorie, commande: Commande | None) -> str | None:
    """Coherence entre la categorie d'une recette et le bon ou contrat qu'elle regle."""
    contrat = bool(commande and commande.location)
    if categorie.locative:
        if not contrat:
            return f"La categorie « {categorie.libelle_categorie} » exige un contrat de location (section Location)"
        if not db.get(PieceCommande, commande.id_commande):
            return MESSAGE_CONTRAT
    elif contrat:
        if not categorie.reservee_reglement:
            return "Le reglement d'un contrat de location porte la categorie de location"
        if not db.get(PieceCommande, commande.id_commande):
            return MESSAGE_CONTRAT
    return None


def creer_creance(db: Session, c: Commande, user: Utilisateur) -> None:
    """Contrat signe a loyers mensuels : sa creance et son plan (sans effet dans les autres cas)."""
    loc = c.location
    if not loc or loc.mode != "PAR_MOIS" or c.type_commande != TypeCommande.BON_COMMANDE:
        return
    if db.scalar(select(Facture.id_facture).where(Facture.id_commande == c.id_commande, Facture.annulee.is_(False)).limit(1)):
        return
    plan = construire_plan(D(c.montant), loc.nb_mensualites, loc.date_premiere_echeance)
    f = Facture(reference=generer_reference("FAC-C"), type_facture=TypeFacture.CREANCE, date_facture=c.date_commande,
                date_echeance=plan[-1][1], montant=c.montant, description=f"Loyers du contrat {c.numero_document}"[:255],
                id_client=c.id_client, id_commande=c.id_commande, mode_reglement="PAR_MOIS", id_utilisateur=user.id_utilisateur)
    for i, (montant, jour) in enumerate(plan, 1):
        f.plan_echeances.append(EcheanceFacture(numero=i, date_echeance=jour, montant=montant))
    db.add(f)


def annuler_creance_mensuelle(db: Session, c: Commande) -> None:
    """A l'annulation d'un contrat : sa creance de loyers disparait avec lui tant qu'aucun loyer n'a ete saisi."""
    if not c.location or c.location.mode != "PAR_MOIS":
        return
    for f in db.scalars(select(Facture).where(Facture.id_commande == c.id_commande, Facture.annulee.is_(False))).unique():
        if db.scalar(select(MouvementTresorerie.id_mouvement).where(
                MouvementTresorerie.id_facture == f.id_facture, MouvementTresorerie.statut != Statut.ANNULE).limit(1)):
            raise HTTPException(400, "Des loyers de ce contrat sont deja saisis ou encaisses : le contrat ne peut plus etre annule")
        f.annulee = True
    db.flush()


def attendues(db: Session, jusqua: date, inclure_devis: bool, factures_ouvertes: list) -> dict:
    """Detail, paiement par paiement, de la part « location » des previsions jusqu'a `jusqua` (retards compris) :
    creances de loyers, contrats pas encore factures, previsions saisies dans la categorie de location.
    Les memes regles que le calcul des previsions s'appliquent ; les projets sont listes meme quand ils ne sont pas comptes."""
    contrats = {c.id_commande: c for c in db.scalars(select(Commande).join(
        ContratLocation, ContratLocation.id_commande == Commande.id_commande)).unique()}
    joints = set(db.scalars(select(PieceCommande.id_commande)))
    aujourdhui = date.today()
    lignes: list[dict] = []

    def ajouter(jour, montant, nature, numero=None, client=None, objet=None, projet=False, id_commande=None):
        if jour <= jusqua and montant > 0:
            lignes.append({"date": jour, "montant": montant, "nature": nature, "numero": numero, "client": client, "objet": objet,
                           "projet": projet, "comptee": inclure_devis or not projet, "en_retard": not projet and jour < aujourdhui,
                           "sans_contrat": id_commande is not None and not projet and id_commande not in joints})

    for f in factures_ouvertes:
        c = contrats.get(f.id_commande)
        if not c or f.type_facture != TypeFacture.CREANCE:
            continue
        commun = {"numero": c.numero_document, "client": c.tiers_nom, "objet": c.description, "id_commande": c.id_commande}
        if f.mode_reglement == "PAR_MOIS" and f.echeances:
            for e in f.echeances:
                ajouter(e["date_echeance"], D(e["reste"]), "LOYER", **commun)
        else:
            ajouter(f.date_echeance, D(f.reste), "PAIEMENT", **commun)

    factures = facture_par_commande(db)
    directs = encaisse_par_commande(db)
    for c in contrats.values():
        reste = D(c.montant) - factures.get(c.id_commande, 0) - directs.get(c.id_commande, 0)
        if c.statut != StatutCommande.OUVERTE or reste <= 0:
            continue
        loc = c.location
        mensuel = loc.mode == "PAR_MOIS" and reste == D(c.montant)
        parts = construire_plan(reste, loc.nb_mensualites, loc.date_premiere_echeance) if mensuel else [(reste, c.date_paiement_prevue)]
        for montant, jour in parts:
            ajouter(jour, montant, "LOYER" if mensuel else "PAIEMENT", c.numero_document, c.tiers_nom, c.description,
                    c.type_commande == TypeCommande.DEVIS, c.id_commande)

    for p in db.scalars(select(Prevision).join(CategorieLocative, CategorieLocative.id_categorie == Prevision.id_categorie).where(
            Prevision.statut == StatutPrevision.PREVU, Prevision.type_prevision == TypeMouvement.ENCAISSEMENT)):
        ajouter(p.date_prevue, D(p.montant), "ESTIMATION", objet=p.libelle)

    lignes.sort(key=lambda x: (x["date"], x["numero"] or ""))
    return {"lignes": lignes, "total": sum((x["montant"] for x in lignes if x["comptee"]), D(0))}
