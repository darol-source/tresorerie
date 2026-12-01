from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import DG, RF, ROLES_SAISIE, require_roles
from ..models import Client, Commande, ContratLocation, SensCommande, Utilisateur
from ..schemas import CommandeIn, CommandeOut, LocationIn
from ..services import locations
from ..services.factures import construire_plan
from ..services.tresorerie import D, generer_reference
from .commandes import charger, sortie, verifier_doublon

router = APIRouter(prefix="/locations", tags=["Location"])


@router.post("", response_model=CommandeOut, status_code=201)
def creer(data: LocationIn, db: Session = Depends(get_db), user: Utilisateur = Depends(require_roles(*ROLES_SAISIE))):
    """Enregistre un contrat. La liste, le contrat joint, la confirmation, l'annulation et l'encaissement passent par /commandes."""
    par_mois = data.mode == "PAR_MOIS"
    if par_mois and user.role_libelle not in (DG, RF):
        raise HTTPException(403, "Le paiement par mois est reserve au directeur general et au responsable financier")
    client = db.get(Client, data.id_client)
    if not client or not client.actif:
        raise HTTPException(400, "Client inexistant ou inactif")
    montant = D(data.loyer) * data.nb_mensualites if par_mois else D(data.montant)
    echeance = construire_plan(montant, data.nb_mensualites, data.date_premiere_echeance)[-1][1] if par_mois else data.date_paiement_prevue
    commande = CommandeIn(type_commande=data.type_commande, sens=SensCommande.CLIENT, numero_document=data.numero_document,
                          date_commande=data.date_commande, date_paiement_prevue=echeance, montant=montant, description=data.description,
                          id_categorie=locations.categorie_active(db).id_categorie, id_client=data.id_client)
    verifier_doublon(db, commande)
    c = Commande(**commande.model_dump(), reference=generer_reference("LOC"), id_utilisateur=user.id_utilisateur)
    c.location = ContratLocation(date_debut=data.date_debut, date_fin=data.date_fin, mode=data.mode,
                                 nb_mensualites=data.nb_mensualites if par_mois else None,
                                 date_premiere_echeance=data.date_premiere_echeance if par_mois else None)
    db.add(c)
    db.flush()
    locations.creer_creance(db, c, user)
    db.commit()
    return sortie(db, charger(db, c.id_commande))
