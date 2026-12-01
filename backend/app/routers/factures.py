from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db, verrouiller_ligne
from ..deps import DG, RF, ROLES_SAISIE, ROLES_VALIDATION, get_current_user, require_roles
from ..models import (Categorie, Client, Commande, EcheanceFacture, Facture, FactureReelle, Fournisseur, Nature, SensCommande, StatutCommande,
                      TypeCommande, TypeFacture, TypeMouvement, Utilisateur)
from ..schemas import AnnulationIn, FactureIn, FactureOut, MouvementIn, MouvementOut, NumeroReelIn, PaiementIn
from ..config import settings
from ..services import documents
from ..services.audit import journaliser
from ..services.commandes import reglement_direct, reste_commande
from ..services.factures import construire_plan, enrichir, payes_par_facture
from ..services.tresorerie import D, generer_reference
from .mouvements import creer_mouvement

router = APIRouter(prefix="/factures", tags=["Creances et dettes"])


def charger_facture(db: Session, id_facture: int) -> Facture:
    f = db.get(Facture, id_facture)
    if not f:
        raise HTTPException(404, "Facture introuvable")
    return f


def verifier_numero_reel(db: Session, type_facture: TypeFacture, id_client: int | None, id_fournisseur: int | None,
                         numero: str | None, sauf: int | None = None) -> None:
    """Une meme facture reelle ne s'enregistre pas deux fois pour le meme client ou fournisseur (hors factures annulees)."""
    if not numero:
        return
    verrouiller_ligne(db, Client if id_client else Fournisseur, id_client or id_fournisseur)  # pas de saisies simultanees
    stmt = (select(Facture).join(FactureReelle).where(
        Facture.type_facture == type_facture, Facture.annulee.is_(False), Facture.id_client == id_client,
        Facture.id_fournisseur == id_fournisseur, func.lower(FactureReelle.numero) == numero.lower()))
    if sauf:
        stmt = stmt.where(Facture.id_facture != sauf)
    autre = db.scalars(stmt).unique().first()
    if autre:
        raise HTTPException(400, f"La facture {numero} est déjà enregistrée pour ce tiers ({autre.reference})")


@router.get("", response_model=list[FactureOut])
def lister(type_facture: TypeFacture | None = None, statut_paiement: str | None = None,
           en_retard: bool | None = None, id_client: int | None = None, id_fournisseur: int | None = None,
           echeance_debut: date | None = None, echeance_fin: date | None = None,
           db: Session = Depends(get_db), _=Depends(get_current_user)):
    stmt = select(Facture).order_by(Facture.date_echeance, Facture.id_facture)
    if type_facture:
        stmt = stmt.where(Facture.type_facture == type_facture)
    if id_client:
        stmt = stmt.where(Facture.id_client == id_client)
    if id_fournisseur:
        stmt = stmt.where(Facture.id_fournisseur == id_fournisseur)
    if echeance_debut:
        stmt = stmt.where(Facture.date_echeance >= echeance_debut)
    if echeance_fin:
        stmt = stmt.where(Facture.date_echeance <= echeance_fin)
    payes = payes_par_facture(db)
    sorties = [enrichir(f, payes) for f in db.scalars(stmt).unique()]
    if statut_paiement:
        sorties = [o for o in sorties if o.statut_paiement == statut_paiement]
    if en_retard is not None:
        sorties = [o for o in sorties if o.en_retard == en_retard]
    return sorties


@router.post("", response_model=FactureOut, status_code=201)
def creer(data: FactureIn, db: Session = Depends(get_db), user: Utilisateur = Depends(require_roles(*ROLES_SAISIE))):
    if data.type_facture == TypeFacture.CREANCE:
        tiers = db.get(Client, data.id_client)
        data.id_fournisseur = None
    else:
        tiers = db.get(Fournisseur, data.id_fournisseur)
        data.id_client = None
    if not tiers or not tiers.actif:
        raise HTTPException(400, "Client ou fournisseur inexistant ou inactif")
    creance = data.type_facture == TypeFacture.CREANCE
    regle = settings.creance_sur_commande if creance else settings.dette_sur_commande
    nom = "creance" if creance else "dette"
    if creance:
        data.id_categorie = None
    plan: list[tuple] = []
    if data.mode_reglement == "PAR_MOIS":  # facilite de paiement : accordee par le DG ou le responsable financier
        if user.role_libelle not in (DG, RF):
            raise HTTPException(403, "Le paiement par mois est accorde par le directeur general ou le responsable financier")
        if not data.nb_mensualites or not data.date_premiere_echeance:
            raise HTTPException(400, "Indiquez le nombre de mensualites et la date de la premiere")
        if data.date_premiere_echeance < data.date_facture:
            raise HTTPException(400, "La premiere mensualite ne peut pas preceder la date de la facture")
        plan = construire_plan(D(data.montant), data.nb_mensualites, data.date_premiere_echeance)
        data.date_echeance = plan[-1][1]  # l'echeance de la facture est celle de la derniere mensualite
    if regle and not data.id_commande:
        if creance:
            raise HTTPException(400, "Une creance se cree a partir d'un bon de commande client confirme (menu Ventes)")
        # dette directe : uniquement hors categorie d'achat (un achat passe par un bon de commande fournisseur)
        if not data.id_categorie:
            raise HTTPException(400, "Choisissez la categorie de la dette (hors achat) ; un achat se cree a partir d'un bon de commande fournisseur")
        cat = db.get(Categorie, data.id_categorie)
        if not cat or not cat.actif or cat.nature != Nature.DEPENSE:
            raise HTTPException(400, "Categorie de depense inconnue ou inactive")
        if cat.exige_bon_commande:
            raise HTTPException(400, "Une dette de categorie d'achat se cree a partir d'un bon de commande fournisseur confirme (menu Achats)")
    if data.id_commande:  # facture issue d'une commande : sa part facturee sort de la prevision (pas de double comptage)
        cmd = verrouiller_ligne(db, Commande, data.id_commande)
        if not cmd or cmd.statut != StatutCommande.OUVERTE:
            raise HTTPException(400, "Commande inexistante ou annulee")
        if cmd.type_commande != TypeCommande.BON_COMMANDE:
            raise HTTPException(400, "Confirmez d'abord le devis en bon de commande avant de le facturer")
        attendu = SensCommande.CLIENT if data.type_facture == TypeFacture.CREANCE else SensCommande.FOURNISSEUR
        if cmd.sens != attendu or cmd.id_client != data.id_client or cmd.id_fournisseur != data.id_fournisseur:
            raise HTTPException(400, "La facture ne correspond pas au client ou au fournisseur de la commande")
        direct = reglement_direct(db, cmd.id_commande)
        if direct:
            raise HTTPException(400, f"Ce bon de commande a deja un reglement direct ({direct.reference}) : validez-le, ou annulez-le avant de creer la {nom}")
        data.id_categorie = cmd.id_categorie if not creance else None  # une dette issue d'un bon porte la categorie d'achat du bon
        reste = reste_commande(db, cmd)
        if D(data.montant) > reste:
            raise HTTPException(400, "Le montant depasse le reste a facturer de la commande")
        if regle:
            if D(data.montant) != reste:
                raise HTTPException(400, f"La {nom} doit porter sur la totalite du reste du bon de commande ({int(reste):,} Ar)".replace(",", " "))
            if data.date_echeance > cmd.date_paiement_prevue:
                raise HTTPException(400, f"L'echeance de la {nom} ne peut pas depasser la date de paiement prevue du bon de commande")
    verifier_numero_reel(db, data.type_facture, data.id_client, data.id_fournisseur, data.numero_reel)
    prefixe = "FAC-C" if data.type_facture == TypeFacture.CREANCE else "FAC-F"
    f = Facture(**data.model_dump(exclude={"nb_mensualites", "date_premiere_echeance", "numero_reel"}), reference=generer_reference(prefixe), id_utilisateur=user.id_utilisateur)
    if data.numero_reel:
        f.reelle = FactureReelle(numero=data.numero_reel)
    for i, (montant, jour) in enumerate(plan, 1):
        f.plan_echeances.append(EcheanceFacture(numero=i, date_echeance=jour, montant=montant))
    db.add(f)
    db.commit()
    return enrichir(charger_facture(db, f.id_facture), {})


@router.post("/{id_facture}/annuler", response_model=FactureOut)
def annuler(id_facture: int, data: AnnulationIn, db: Session = Depends(get_db),
            _=Depends(require_roles(*ROLES_VALIDATION))):
    verrouiller_ligne(db, Facture, id_facture)  # pas de paiement valide pendant l'annulation
    f = charger_facture(db, id_facture)
    payes = payes_par_facture(db)
    if payes.get(id_facture, Decimal("0")) > 0:
        raise HTTPException(400, "Une facture deja payee (meme partiellement) ne peut pas etre annulee")
    f.annulee = True
    db.commit()
    return enrichir(f, payes)


def facture_modifiable(db: Session, id_facture: int) -> Facture:
    verrouiller_ligne(db, Facture, id_facture)
    f = charger_facture(db, id_facture)
    if f.annulee:
        raise HTTPException(400, "Cette facture est annulée")
    return f


@router.put("/{id_facture}/numero-reel", response_model=FactureOut)
def renseigner_numero(id_facture: int, data: NumeroReelIn, db: Session = Depends(get_db), _=Depends(require_roles(*ROLES_SAISIE))):
    """Saisit, corrige ou efface le numero de la facture reelle ; chaque changement est inscrit au journal."""
    f = facture_modifiable(db, id_facture)
    avant = f.numero_reel
    if data.numero_reel != avant:
        verifier_numero_reel(db, f.type_facture, f.id_client, f.id_fournisseur, data.numero_reel, id_facture)
        f.reelle = f.reelle or FactureReelle()
        f.reelle.numero = data.numero_reel
        journaliser(db, "FACTURE_NUMERO_REEL", f"Numéro de facture réelle de {f.reference} : {avant or '(vide)'} → {data.numero_reel or '(vide)'}",
                    entite="FACTURE", id_entite=id_facture, reference=f.reference, details={"avant": avant, "apres": data.numero_reel})
        db.commit()
    return enrichir(f, payes_par_facture(db))


@router.post("/{id_facture}/document", response_model=FactureOut)
async def joindre_document(id_facture: int, fichier: UploadFile = File(...), db: Session = Depends(get_db),
                           _=Depends(require_roles(*ROLES_SAISIE))):
    contenu, extension = await documents.lire_document(fichier, (".pdf", ".jpg", ".png"))
    f = facture_modifiable(db, id_facture)
    if f.a_document:  # le document d'origine est une preuve : il ne se remplace pas
        raise HTTPException(400, "Cette facture a déjà son document")
    f.reelle = f.reelle or FactureReelle()
    f.reelle.fichier = documents.enregistrer(contenu, extension)
    journaliser(db, "FACTURE_DOCUMENT", f"Document joint à la facture {f.reference}", entite="FACTURE", id_entite=id_facture, reference=f.reference)
    db.commit()
    return enrichir(f, payes_par_facture(db))


@router.get("/{id_facture}/document")
def telecharger_document(id_facture: int, db: Session = Depends(get_db), _=Depends(get_current_user)):
    f = charger_facture(db, id_facture)
    if not f.a_document:
        raise HTTPException(404, "Aucun document joint")
    return documents.envoyer(f.reelle.fichier)


@router.post("/{id_facture}/paiements", response_model=MouvementOut, status_code=201)
def payer(id_facture: int, data: PaiementIn, db: Session = Depends(get_db),
          user: Utilisateur = Depends(require_roles(*ROLES_SAISIE))):
    """Cree un mouvement (brouillon) lie a la facture. Le reste n'est reduit qu'apres validation (regles 1 et 2)."""
    f = charger_facture(db, id_facture)
    type_mv = TypeMouvement.ENCAISSEMENT if f.type_facture == TypeFacture.CREANCE else TypeMouvement.DECAISSEMENT
    libelle = data.libelle or f"Paiement facture {f.reference}"
    mouvement = MouvementIn(
        date_mouvement=data.date_mouvement, libelle=libelle, montant=data.montant, type_mouvement=type_mv,
        id_compte=data.id_compte, id_categorie=data.id_categorie, id_mode=data.id_mode, id_facture=id_facture,
        reference_paiement=data.reference_paiement,
    )
    return creer_mouvement(db, mouvement, user)


@router.get("/synthese")
def synthese(db: Session = Depends(get_db), _=Depends(get_current_user)):
    payes = payes_par_facture(db)
    factures = [enrichir(f, payes) for f in db.scalars(select(Facture).where(Facture.annulee.is_(False))).unique()]

    def bloc(type_facture: TypeFacture) -> dict:
        lignes = [o for o in factures if o.type_facture == type_facture]
        par_tiers: dict[str, dict] = {}
        for o in lignes:
            t = par_tiers.setdefault(o.tiers_nom, {"tiers": o.tiers_nom, "facture": Decimal("0"),
                                                   "paye": Decimal("0"), "reste": Decimal("0"), "en_retard": 0})
            t["facture"] += D(o.montant)
            t["paye"] += o.montant_paye
            t["reste"] += o.reste
            t["en_retard"] += 1 if o.en_retard else 0
        for t in par_tiers.values():
            t["taux"] = round(float(t["paye"] / t["facture"] * 100), 2) if t["facture"] else None
        mtf = sum((D(o.montant) for o in lignes), Decimal("0"))
        mtp = sum((o.montant_paye for o in lignes), Decimal("0"))
        return {
            "total_facture": mtf, "total_paye": mtp, "reste": mtf - mtp,
            "taux": round(float(mtp / mtf * 100), 2) if mtf else None,  # TRC ou TRF
            "nombre_en_retard": sum(1 for o in lignes if o.en_retard),
            "montant_en_retard": sum((o.reste for o in lignes if o.en_retard), Decimal("0")),
            "tiers": sorted(par_tiers.values(), key=lambda t: t["reste"], reverse=True),
        }

    creances, dettes = bloc(TypeFacture.CREANCE), bloc(TypeFacture.DETTE)
    return {"creances": creances, "dettes": dettes, "position_nette": creances["reste"] - dettes["reste"]}
