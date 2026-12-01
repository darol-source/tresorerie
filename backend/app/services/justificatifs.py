"""Regles de preuve d'une operation : justificatif obligatoire et bon de commande exige."""
from sqlalchemy.orm import Session

from ..models import Commande, Facture, MouvementTresorerie, StatutCommande, TypeCommande, TypeMouvement
from . import locations

MESSAGE_MANQUANT = "Justificatif manquant : joignez la pièce (facture, reçu, relevé...) avant de valider cette opération"


def probleme_bon(db: Session, mv: MouvementTresorerie) -> str | None:
    """Une vente ou un achat sur bon ne s'effectue que si le bon de commande est toujours enregistre, confirme et non annule.
    Controle refait a la validation : la categorie ou le bon ont pu changer depuis la saisie."""
    facture = db.get(Facture, mv.id_facture) if mv.id_facture else None
    id_commande = mv.id_commande or (facture.id_commande if facture else None)
    bon = db.get(Commande, id_commande) if id_commande else None
    contrat = locations.probleme(db, mv.categorie, bon)
    if contrat:
        return contrat + " ; sinon refusez cette operation"
    if bon and bon.location and (bon.statut == StatutCommande.ANNULEE or bon.type_commande != TypeCommande.BON_COMMANDE):
        return f"Le contrat de location {bon.numero_document} est annulé ou n'est pas signé : l'opération ne peut pas être validée"
    if not mv.categorie.exige_bon_commande:
        return None
    vente = mv.type_mouvement == TypeMouvement.ENCAISSEMENT
    nature = "client" if vente else "fournisseur"
    if not bon:
        action = "Encaisser" if vente else "Décaisser"
        return (f"La catégorie « {mv.categorie.libelle_categorie} » exige un bon de commande {nature} : refusez cette opération, "
                f"puis utilisez « {action} » sur le bon de commande (ou sur la facture qui en vient)")
    if bon.statut == StatutCommande.ANNULEE or bon.type_commande != TypeCommande.BON_COMMANDE:
        return f"Le bon de commande {bon.numero_document or bon.reference} est annulé ou n'est pas confirmé : l'opération ne peut pas être validée"
    return None
