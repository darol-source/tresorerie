from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import ROLES_SAISIE, ROLES_VALIDATION, get_current_user, require_roles
from ..models import (Budget, Categorie, Client, Commande, Fournisseur, MouvementTresorerie, Nature, SensCommande, Statut, StatutCommande,
                      TypeCommande, TypeMouvement, Utilisateur)
from ..schemas import AnnulationIn, CommandeIn, CommandeOut, EncaissementCommandeIn, MouvementIn
from ..services import budgets as svc_budgets
from ..services.commandes import contexte, enrichir, facture_par_commande, reste_commande
from .mouvements import creer_mouvement
from ..services.tresorerie import generer_reference

router = APIRouter(prefix="/commandes", tags=["Devis et bons de commande"])


def charger(db: Session, id_commande: int) -> Commande:
    c = db.get(Commande, id_commande)
    if not c:
        raise HTTPException(404, "Commande introuvable")
    return c


def verifier_tiers(db: Session, data: CommandeIn) -> None:
    tiers = db.get(Client, data.id_client) if data.sens == SensCommande.CLIENT else db.get(Fournisseur, data.id_fournisseur)
    if not tiers or not tiers.actif:
        raise HTTPException(400, "Client ou fournisseur inexistant ou inactif")
    if not data.id_categorie:
        raise HTTPException(400, "Un bon de commande porte une categorie " + ("de vente" if data.sens == SensCommande.CLIENT else "d'achat") + " : choisissez-la")
    if data.id_categorie:  # une commande client se rattache a une categorie de recette, une commande fournisseur a une categorie de depense
        cat = db.get(Categorie, data.id_categorie)
        attendu = Nature.RECETTE if data.sens == SensCommande.CLIENT else Nature.DEPENSE
        if not cat or not cat.actif or cat.nature != attendu:
            raise HTTPException(400, "La categorie doit etre active et de nature " + ("recette" if attendu == Nature.RECETTE else "depense"))
        if cat.reservee_reglement:
            raise HTTPException(400, "Cette categorie est reservee au reglement d'une facture : choisissez-en une autre")
        if not cat.exige_bon_commande:
            raise HTTPException(400, "La categorie d'un bon de commande doit etre une categorie " + ("de vente" if data.sens == SensCommande.CLIENT else "d'achat")
                                + " (case « Exige un bon de commande » dans Categories)")


def avertissement_budget(db: Session, c: Commande) -> str | None:
    """Previent (sans bloquer) quand ce bon de commande fournisseur fait depasser le budget de sa categorie."""
    if c.sens != SensCommande.FOURNISSEUR or c.type_commande != TypeCommande.BON_COMMANDE or c.statut != StatutCommande.OUVERTE or not c.id_categorie:
        return None
    for b in db.scalars(select(Budget).where(Budget.id_categorie == c.id_categorie, Budget.actif.is_(True),
                                             Budget.date_debut <= c.date_paiement_prevue, Budget.date_fin >= c.date_paiement_prevue)).unique():
        calcul = svc_budgets.calculer(db, b)
        if calcul["engage"] > b.montant_previsionnel:
            depasse = int(calcul["engage"] - b.montant_previsionnel)
            return (f"Attention : avec ce bon de commande, le budget « {b.categorie_libelle} » est depasse de {depasse:,} Ar "
                    f"(engage {int(calcul['engage']):,} sur {int(b.montant_previsionnel):,} Ar).").replace(",", " ")
    return None


def sortie(db: Session, c: Commande) -> CommandeOut:
    out = enrichir(c, contexte(db))
    out.avertissement = avertissement_budget(db, c)
    return out


@router.get("", response_model=list[CommandeOut])
def lister(sens: SensCommande | None = None, type_commande: TypeCommande | None = None, statut: StatutCommande | None = None,
           q: str | None = None, db: Session = Depends(get_db), _=Depends(get_current_user)):
    stmt = select(Commande).order_by(Commande.date_paiement_prevue, Commande.id_commande)
    if sens:
        stmt = stmt.where(Commande.sens == sens)
    if type_commande:
        stmt = stmt.where(Commande.type_commande == type_commande)
    if statut:
        stmt = stmt.where(Commande.statut == statut)
    if q:
        stmt = stmt.where(Commande.numero_document.ilike(f"%{q}%") | Commande.reference.ilike(f"%{q}%")
                          | Commande.description.ilike(f"%{q}%"))
    ctx = contexte(db)
    return [enrichir(c, ctx) for c in db.scalars(stmt).unique()]


@router.post("", response_model=CommandeOut, status_code=201)
def creer(data: CommandeIn, db: Session = Depends(get_db), user: Utilisateur = Depends(require_roles(*ROLES_SAISIE))):
    verifier_tiers(db, data)
    c = Commande(**data.model_dump(), reference=generer_reference("CMD"), id_utilisateur=user.id_utilisateur)
    db.add(c)
    db.commit()
    return sortie(db, charger(db, c.id_commande))


@router.put("/{id_commande}", response_model=CommandeOut)
def modifier(id_commande: int, data: CommandeIn, db: Session = Depends(get_db), _=Depends(require_roles(*ROLES_SAISIE))):
    c = charger(db, id_commande)
    if c.statut != StatutCommande.OUVERTE:
        raise HTTPException(400, "Une commande annulee ne peut pas etre modifiee")
    if facture_par_commande(db).get(id_commande):
        raise HTTPException(400, "Une commande deja facturee (meme en partie) ne peut plus etre modifiee")
    verifier_tiers(db, data)
    for champ, valeur in data.model_dump().items():
        setattr(c, champ, valeur)
    db.commit()
    return sortie(db, charger(db, id_commande))


@router.post("/{id_commande}/confirmer", response_model=CommandeOut)
def confirmer(id_commande: int, db: Session = Depends(get_db), _=Depends(require_roles(*ROLES_VALIDATION))):
    """Le devis accepte devient un bon de commande : il entre alors dans les previsions."""
    c = charger(db, id_commande)
    if c.statut != StatutCommande.OUVERTE or c.type_commande != TypeCommande.DEVIS:
        raise HTTPException(400, "Seul un devis ouvert peut etre confirme")
    c.type_commande = TypeCommande.BON_COMMANDE
    db.commit()
    return sortie(db, charger(db, id_commande))


@router.post("/{id_commande}/annuler", response_model=CommandeOut)
def annuler(id_commande: int, data: AnnulationIn, db: Session = Depends(get_db), _=Depends(require_roles(*ROLES_VALIDATION))):
    c = charger(db, id_commande)
    if c.statut == StatutCommande.ANNULEE:
        raise HTTPException(400, "Deja annulee")
    c.statut = StatutCommande.ANNULEE
    c.motif_annulation = data.motif
    db.commit()
    return sortie(db, charger(db, id_commande))


def regler(db: Session, id_commande: int, data: EncaissementCommandeIn, user: Utilisateur, sens: SensCommande) -> CommandeOut:
    """Le bon de commande est regle EN UNE SEULE FOIS : cree la recette (client) ou la depense (fournisseur) pour la totalite du reste.
    Une fois validee, le bon est solde et sort des previsions."""
    client = sens == SensCommande.CLIENT
    c = charger(db, id_commande)
    if c.sens != sens or c.type_commande != TypeCommande.BON_COMMANDE or c.statut != StatutCommande.OUVERTE:
        raise HTTPException(400, f"Seul un bon de commande {'client' if client else 'fournisseur'} ouvert peut etre {'encaisse' if client else 'decaisse'}")
    if facture_par_commande(db).get(id_commande):
        raise HTTPException(400, "Ce bon de commande a deja une " + ("creance : encaissez-la" if client else "dette : payez-la") + " depuis Creances et dettes")
    if db.scalar(select(MouvementTresorerie.id_mouvement).where(
            MouvementTresorerie.id_commande == id_commande, MouvementTresorerie.statut != Statut.ANNULE).limit(1)):
        raise HTTPException(400, "Un reglement est deja enregistre pour ce bon de commande")
    reste = reste_commande(db, c)
    if reste <= 0:
        raise HTTPException(400, "Ce bon de commande est deja regle")
    id_categorie = data.id_categorie or c.id_categorie
    if not id_categorie:
        raise HTTPException(400, "Choisissez la categorie de " + ("la recette" if client else "la depense"))
    creer_mouvement(db, MouvementIn(
        date_mouvement=data.date_mouvement or date.today(), libelle=f"{'Encaissement' if client else 'Paiement'} {c.numero_document or c.reference}",
        montant=reste, type_mouvement=TypeMouvement.ENCAISSEMENT if client else TypeMouvement.DECAISSEMENT,
        id_compte=data.id_compte, id_categorie=id_categorie, id_mode=data.id_mode, id_client=c.id_client, id_fournisseur=c.id_fournisseur,
        reference_paiement=data.reference_paiement), user, id_commande=id_commande)
    return sortie(db, charger(db, id_commande))


@router.post("/{id_commande}/encaisser", response_model=CommandeOut, status_code=201)
def encaisser(id_commande: int, data: EncaissementCommandeIn, db: Session = Depends(get_db),
              user: Utilisateur = Depends(require_roles(*ROLES_SAISIE))):
    return regler(db, id_commande, data, user, SensCommande.CLIENT)


@router.post("/{id_commande}/decaisser", response_model=CommandeOut, status_code=201)
def decaisser(id_commande: int, data: EncaissementCommandeIn, db: Session = Depends(get_db),
              user: Utilisateur = Depends(require_roles(*ROLES_SAISIE))):
    return regler(db, id_commande, data, user, SensCommande.FOURNISSEUR)
