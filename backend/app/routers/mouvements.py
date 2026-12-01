import os
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import settings
from ..services.cloture import verifier_periode_ouverte
from ..database import get_db, verrouiller_ligne
from ..deps import (DG, RF, ROLES_SAISIE, ROLES_VALIDATION, ROLES_VALIDATION_ELEVEE,
                    get_current_user, require_roles)
from ..models import (Categorie, Client, Commande, CompteTresorerie, Facture, FactureReelle, Fournisseur, ModePaiement,
                      MouvementTresorerie, Nature, Statut, TypeFacture, TypeMouvement, Utilisateur)
from ..schemas import AnnulationIn, MouvementIn, MouvementOut
from ..services.commandes import verifier_reglement_commande
from ..services.ecarts import est_categorie_ecart, lier, verifier_ecart
from ..services.factures import reste_facture
from ..services import documents
from ..services.justificatifs import MESSAGE_MANQUANT, probleme_bon
from ..services.modes import verifier_compte_mode
from ..services.notifications import notifier
from ..services import locations, previsions_liees, reglements
from ..services.tresorerie import D, generer_reference, solde_compte

router = APIRouter(prefix="/mouvements", tags=["Recettes et depenses"])

MODES_SANS_REFERENCE = {"ESPECES"}  # tout autre mode laisse une trace chez un tiers (operateur, banque) : reference exigee pour une recette


def verifier_references(db: Session, data: MouvementIn, id_courant: int | None = None, id_commande: int | None = None) -> None:
    compte = db.get(CompteTresorerie, data.id_compte)
    if not compte or not compte.actif:
        raise HTTPException(400, "Compte inexistant ou inactif")
    categorie = db.get(Categorie, data.id_categorie)
    if not categorie or not categorie.actif:
        raise HTTPException(400, "Categorie inexistante ou inactive")
    if categorie.reservee_reglement and not data.id_facture:
        raise HTTPException(400, "Cette categorie est reservee au reglement d'une creance ou d'une dette : utilisez Encaisser ou Payer sur la facture")
    attendue = Nature.RECETTE if data.type_mouvement == TypeMouvement.ENCAISSEMENT else Nature.DEPENSE
    if categorie.nature != attendue:
        raise HTTPException(400, f"La categorie doit etre de nature {attendue.value}")
    verifier_ecart(db, data, categorie, id_courant)
    verifier_periode_ouverte(db, data.date_mouvement)
    mode = db.get(ModePaiement, data.id_mode)
    if not mode:
        raise HTTPException(400, "Mode de paiement inconnu")
    verifier_compte_mode(compte, mode)
    if (data.type_mouvement == TypeMouvement.ENCAISSEMENT and not data.reference_paiement
            and mode.libelle_mode.upper() not in MODES_SANS_REFERENCE):
        raise HTTPException(400, f"La reference du paiement est obligatoire pour une recette par {mode.libelle_mode.replace('_', ' ').lower()}")
    liee = db.get(Facture, data.id_facture) if data.id_facture else None
    numero_bon = id_commande or (liee.id_commande if liee else None)
    contrat = locations.probleme(db, categorie, db.get(Commande, numero_bon) if numero_bon else None)
    if contrat:
        raise HTTPException(400, contrat)
    cat = db.get(Categorie, data.id_categorie)
    if cat and cat.exige_bon_commande:  # achats (depenses) et ventes (recettes) passent obligatoirement par un bon de commande
        facture = db.get(Facture, data.id_facture) if data.id_facture else None
        if not id_commande and not (facture and facture.id_commande):
            if data.type_mouvement == TypeMouvement.DECAISSEMENT:
                raise HTTPException(400, f"La categorie « {cat.libelle_categorie} » exige un bon de commande fournisseur : payez une dette issue d'un bon, "
                                         "ou utilisez Decaisser sur le bon de commande")
            raise HTTPException(400, f"La categorie « {cat.libelle_categorie} » exige un bon de commande client : encaissez une creance issue d'un bon, "
                                     "ou utilisez Encaisser sur le bon de commande")
    if data.reference_paiement:
        existante = db.scalar(select(MouvementTresorerie).where(
            func.lower(MouvementTresorerie.reference_paiement) == data.reference_paiement.lower(),
            MouvementTresorerie.statut != Statut.ANNULE,
            *([MouvementTresorerie.id_mouvement != id_courant] if id_courant else [])).limit(1))
        if existante:
            raise HTTPException(400, f"Cette reference de paiement est deja utilisee par l'operation {existante.reference}")
    if data.id_facture:
        facture = db.get(Facture, data.id_facture)
        if not facture or facture.annulee:
            raise HTTPException(400, "Facture inexistante ou annulee")
        attendu = TypeFacture.CREANCE if data.type_mouvement == TypeMouvement.ENCAISSEMENT else TypeFacture.DETTE
        if facture.type_facture != attendu:
            raise HTTPException(400, "Le type de mouvement ne correspond pas au type de facture")
        if D(data.montant) > reste_facture(db, facture):
            raise HTTPException(400, "Le montant depasse le reste a payer de la facture")
        data.id_client, data.id_fournisseur = facture.id_client, facture.id_fournisseur
    if id_commande:
        verifier_reglement_commande(db, id_commande, data, id_courant)
    if data.id_client and (data.type_mouvement != TypeMouvement.ENCAISSEMENT or not db.get(Client, data.id_client)):
        raise HTTPException(400, "Client invalide (reserve aux encaissements)")
    if data.id_fournisseur and (data.type_mouvement != TypeMouvement.DECAISSEMENT or not db.get(Fournisseur, data.id_fournisseur)):
        raise HTTPException(400, "Fournisseur invalide (reserve aux decaissements)")


def verifier_categorie_du_bon(db: Session, id_commande: int | None, id_categorie: int) -> None:
    """Bon choisi dans le formulaire des recettes et depenses : l'operation porte la categorie de ce bon."""
    bon = db.get(Commande, id_commande) if id_commande else None
    if bon and bon.id_categorie and bon.id_categorie != id_categorie:
        raise HTTPException(400, "La categorie doit etre celle du bon de commande")


def charger(db: Session, id_mouvement: int, verrou: bool = False) -> MouvementTresorerie:
    """verrou=True avant tout changement : le statut est alors relu apres les modifications concurrentes."""
    mv = verrouiller_ligne(db, MouvementTresorerie, id_mouvement) if verrou else db.get(MouvementTresorerie, id_mouvement)
    if not mv:
        raise HTTPException(404, "Mouvement introuvable")
    return mv


@router.get("", response_model=list[MouvementOut])
def lister(
    date_debut: date | None = None, date_fin: date | None = None,
    type_mouvement: TypeMouvement | None = None, statut: Statut | None = None,
    id_compte: int | None = None, id_categorie: int | None = None,
    id_client: int | None = None, id_fournisseur: int | None = None,
    q: str | None = None, skip: int = 0, limit: int = Query(100, le=500),
    sans_justificatif: bool = False,
    tri: Annotated[str, Query(pattern="^(date|libelle|montant)$")] = "date",  # Annotated : les appels internes (export, assistant) gardent ces valeurs
    ordre: Annotated[str, Query(pattern="^(asc|desc)$")] = "desc",
    db: Session = Depends(get_db), _=Depends(get_current_user),
):
    M = MouvementTresorerie
    # tri fait ici (et non dans le navigateur) pour porter sur toutes les operations, pas seulement la page affichee ;
    # l'identifiant departage les egalites : la pagination reste stable
    colonne = {"date": M.date_mouvement, "libelle": M.libelle, "montant": M.montant}[tri]
    sens = (lambda c: c.asc()) if ordre == "asc" else (lambda c: c.desc())
    stmt = select(M).order_by(sens(colonne), sens(M.id_mouvement))
    filtres = [
        (date_debut, M.date_mouvement >= date_debut if date_debut else None),
        (date_fin, M.date_mouvement <= date_fin if date_fin else None),
        (type_mouvement, M.type_mouvement == type_mouvement),
        (statut, M.statut == statut),
        (id_compte, M.id_compte == id_compte),
        (id_categorie, M.id_categorie == id_categorie),
        (id_client, M.id_client == id_client),
        (id_fournisseur, M.id_fournisseur == id_fournisseur),
    ]
    for valeur, condition in filtres:
        if valeur is not None:
            stmt = stmt.where(condition)
    if sans_justificatif:  # memes sources que MouvementTresorerie.justificatif ; les operations annulees n'attendent rien
        stmt = stmt.where(M.statut != Statut.ANNULE, M.piece_justificative.is_(None), ~M.facture_reelle.has(FactureReelle.fichier.is_not(None)),
                          ~M.piece_commande.has(), ~M.rapprochement_ajuste.has())
    if q:
        stmt = stmt.where(M.libelle.ilike(f"%{q}%") | M.reference.ilike(f"%{q}%") | M.reference_paiement.ilike(f"%{q}%"))
    return db.scalars(stmt.offset(skip).limit(limit)).unique().all()


@router.get("/reglements")
def reglements_possibles(type_mouvement: TypeMouvement, id_categorie: int, id_mouvement: int | None = None,
                         db: Session = Depends(get_db), _=Depends(get_current_user)):
    """Bons de commande, creances et dettes qu'une vente ou un achat de cette categorie peut regler."""
    return reglements.propositions(db, type_mouvement, id_categorie, id_mouvement)


HORS_COLONNES = {"id_commande", "id_rapprochement", "reponse_prevision", "solder_prevision"}


def creer_mouvement(db: Session, data: MouvementIn, user: Utilisateur, id_commande: int | None = None) -> MouvementTresorerie:
    id_commande = id_commande or data.id_commande
    verifier_references(db, data, None, id_commande)
    prefixe = "REC" if data.type_mouvement == TypeMouvement.ENCAISSEMENT else "DEP"
    mv = MouvementTresorerie(
        **data.model_dump(exclude=HORS_COLONNES), reference=generer_reference(prefixe),
        statut=Statut.BROUILLON, id_utilisateur=user.id_utilisateur, id_commande=id_commande,
    )
    db.add(mv)
    db.flush()
    if data.id_rapprochement:
        lier(db, mv.id_mouvement, data.id_rapprochement)
        db.expire(mv, ["rapprochement_ajuste"])
    previsions_liees.repondre(db, mv, data.reponse_prevision, data.solder_prevision)
    db.commit()
    db.expire(mv, ["rapprochement_ajuste", "lien_prevision"])
    db.refresh(mv)
    return mv


def verifier_droit_ecart(data: MouvementIn, user: Utilisateur) -> None:
    if data.id_rapprochement and user.role_libelle not in (DG, RF):
        raise HTTPException(403, "La regularisation d'un ecart est reservee au directeur general et au responsable financier")


@router.post("", response_model=MouvementOut, status_code=201)
def creer(data: MouvementIn, db: Session = Depends(get_db), user: Utilisateur = Depends(require_roles(*ROLES_SAISIE))):
    verifier_droit_ecart(data, user)
    verifier_categorie_du_bon(db, data.id_commande, data.id_categorie)
    return creer_mouvement(db, data, user)


@router.put("/{id_mouvement}", response_model=MouvementOut)
def modifier(id_mouvement: int, data: MouvementIn, db: Session = Depends(get_db),
             user: Utilisateur = Depends(require_roles(*ROLES_SAISIE))):
    mv = charger(db, id_mouvement, verrou=True)
    if mv.statut != Statut.BROUILLON:
        raise HTTPException(400, "Seul un mouvement non valide peut etre modifie")
    if mv.id_rapprochement:
        verifier_droit_ecart(MouvementIn.model_validate({**data.model_dump(), "id_rapprochement": mv.id_rapprochement}), user)
    verifier_droit_ecart(data, user)
    # non transmis : le lien avec le bon de commande est conserve
    id_commande = data.id_commande if "id_commande" in data.model_fields_set else mv.id_commande
    verifier_references(db, data, id_mouvement, id_commande)
    if (id_commande, data.id_categorie) != (mv.id_commande, mv.id_categorie):
        verifier_categorie_du_bon(db, id_commande, data.id_categorie)
    for champ, valeur in data.model_dump(exclude=HORS_COLONNES).items():
        setattr(mv, champ, valeur)
    mv.id_commande = id_commande
    lier(db, id_mouvement, data.id_rapprochement)
    db.flush()
    db.expire(mv, ["rapprochement_ajuste"])
    previsions_liees.repondre(db, mv, data.reponse_prevision, data.solder_prevision)
    db.commit()
    db.expire(mv)
    db.refresh(mv)
    return mv


@router.post("/{id_mouvement}/valider", response_model=MouvementOut)
def valider(id_mouvement: int, db: Session = Depends(get_db), user: Utilisateur = Depends(get_current_user)):
    mv = charger(db, id_mouvement, verrou=True)
    if mv.statut != Statut.BROUILLON:
        raise HTTPException(400, "Seul un brouillon peut etre valide")
    verifier_periode_ouverte(db, mv.date_mouvement, "valider")
    autorises = ROLES_VALIDATION
    if mv.type_mouvement == TypeMouvement.DECAISSEMENT and D(mv.montant) > settings.seuil_validation_directeur:
        autorises = ROLES_VALIDATION_ELEVEE
    if user.role_libelle not in autorises:
        raise HTTPException(403, "Votre role ne permet pas de valider cette operation (seuil de validation)")
    verifier_compte_mode(mv.compte, mv.mode)  # une saisie anterieure a la regle se corrige avant validation
    if est_categorie_ecart(mv.categorie) and not mv.id_rapprochement:
        raise HTTPException(400, "Cette operation d'ecart n'est liee a aucun rapprochement : modifiez-la et choisissez l'ecart a regulariser")
    if mv.id_commande:  # le bon, ses factures ou l'operation ont pu changer depuis la saisie
        verifier_reglement_commande(db, mv.id_commande, mv, mv.id_mouvement)
    probleme = probleme_bon(db, mv)
    if probleme:
        raise HTTPException(400, probleme)
    if settings.justificatif_obligatoire and not mv.justificatif:
        raise HTTPException(400, MESSAGE_MANQUANT)
    if mv.id_facture:
        facture = verrouiller_ligne(db, Facture, mv.id_facture)  # deux paiements simultanes sont traites l'un apres l'autre
        if facture.annulee or D(mv.montant) > reste_facture(db, facture):
            raise HTTPException(400, "Le montant depasse le reste a payer de la facture")
    if mv.type_mouvement == TypeMouvement.DECAISSEMENT:
        compte = db.execute(
            select(CompteTresorerie).where(CompteTresorerie.id_compte == mv.id_compte).with_for_update()
        ).scalar_one()
        if solde_compte(db, compte) < D(mv.montant):
            raise HTTPException(400, "Solde insuffisant sur le compte")
    mv.statut = Statut.VALIDE
    mv.id_validateur = user.id_utilisateur
    mv.date_validation = datetime.now()
    previsions_liees.a_la_validation(db, mv)
    if mv.id_utilisateur != user.id_utilisateur:
        notifier(db, mv.id_utilisateur, "OPERATION_VALIDEE", f"Operation {mv.reference} validee",
                 f"VAL:{mv.id_mouvement}")
    db.commit()
    return charger(db, id_mouvement)


@router.post("/{id_mouvement}/annuler", response_model=MouvementOut)
def annuler(id_mouvement: int, data: AnnulationIn, db: Session = Depends(get_db),
            user: Utilisateur = Depends(get_current_user)):
    mv = charger(db, id_mouvement, verrou=True)
    if mv.statut == Statut.ANNULE:
        raise HTTPException(400, "Deja annule")
    verifier_periode_ouverte(db, mv.date_mouvement, "annuler")
    if user.role_libelle not in ROLES_VALIDATION and mv.id_utilisateur != user.id_utilisateur:
        raise HTTPException(403, "Permission insuffisante")
    if mv.statut == Statut.VALIDE and mv.type_mouvement == TypeMouvement.ENCAISSEMENT:
        if user.role_libelle not in ROLES_VALIDATION:
            raise HTTPException(403, "Seul un valideur peut annuler une operation validee")
        compte = db.execute(
            select(CompteTresorerie).where(CompteTresorerie.id_compte == mv.id_compte).with_for_update()
        ).scalar_one()
        if solde_compte(db, compte) < D(mv.montant):
            raise HTTPException(400, "Annulation impossible : le solde du compte deviendrait negatif")
    elif mv.statut == Statut.VALIDE and user.role_libelle not in ROLES_VALIDATION:
        raise HTTPException(403, "Seul un valideur peut annuler une operation validee")
    mv.statut = Statut.ANNULE
    mv.motif_annulation = data.motif
    previsions_liees.a_l_annulation(db, id_mouvement)  # le flux reste attendu
    if mv.id_utilisateur != user.id_utilisateur:
        notifier(db, mv.id_utilisateur, "OPERATION_REFUSEE",
                 f"Operation {mv.reference} annulee ou refusee : {data.motif}", f"ANN:{mv.id_mouvement}")
    db.commit()
    return charger(db, id_mouvement)


@router.post("/{id_mouvement}/piece", response_model=MouvementOut)
async def joindre_piece(id_mouvement: int, fichier: UploadFile = File(...), db: Session = Depends(get_db),
                        _=Depends(require_roles(*ROLES_SAISIE))):
    contenu, extension = await documents.lire_document(fichier, (".pdf", ".jpg", ".png"))
    mv = charger(db, id_mouvement, verrou=True)
    if mv.statut == Statut.ANNULE:
        raise HTTPException(400, "Cette opération est annulée")
    if mv.statut == Statut.VALIDE and mv.piece_justificative:  # la preuve examinee a la validation ne se remplace pas
        raise HTTPException(400, "Cette opération est validée : sa pièce justificative ne peut plus être remplacée")
    mv.piece_justificative = documents.enregistrer(contenu, extension)
    db.commit()
    return charger(db, id_mouvement)


@router.get("/{id_mouvement}/piece")
def telecharger_piece(id_mouvement: int, db: Session = Depends(get_db), _=Depends(get_current_user)):
    mv = charger(db, id_mouvement)
    if not mv.piece_justificative:
        raise HTTPException(404, "Aucune piece jointe")
    chemin = os.path.join(settings.upload_dir, os.path.basename(mv.piece_justificative))
    if not os.path.exists(chemin):
        raise HTTPException(404, "Fichier introuvable")
    return FileResponse(chemin)
