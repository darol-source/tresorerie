"""Journal d'activité.

Deux mécanismes complémentaires :
1. Automatique : un écouteur SQLAlchemy (after_flush) enregistre chaque création, modification (anciennes et nouvelles valeurs)
   et suppression des tables métier, dans la même transaction. Rien ne peut être oublié, même dans du code futur.
2. Explicite : journaliser() pour ce qui n'écrit pas dans ces tables (connexion, export, e-mail, import de relevé).
"""
import json
import logging
from datetime import date, datetime
from decimal import Decimal
from enum import Enum

from sqlalchemy import event, insert, inspect
from sqlalchemy.orm import Session

from ..models import (Budget, Categorie, Client, Cloture, Commande, PrevisionRecurrente, CompteTresorerie, Facture, Fournisseur, JournalAudit, MouvementTresorerie,
                      Prevision, Rapprochement, Role, Transfert, Utilisateur)

log = logging.getLogger("audit")
SENSIBLES = {"mot_de_passe"}           # jamais journalisées en clair
IGNORES = {"date_creation", "date_modification", "cle_unique"}
VERBES_STATUT = {"VALIDE": "Validation", "ANNULE": "Annulation", "ANNULEE": "Annulation", "REALISE": "Réalisation", "BROUILLON": "Remise en attente",
                 "PREVU": "Remise en prévision", "EN_COURS": "Réouverture"}


def _valeur(v):
    if isinstance(v, Enum):
        return v.value
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    return v


def _ar(v) -> str:
    return f"{Decimal(str(v)):,.0f}".replace(",", " ") + " Ar"


def _nom(s: Session, modele, identifiant, attribut: str) -> str:
    if identifiant is None:
        return "—"
    o = s.get(modele, identifiant)
    return str(getattr(o, attribut)) if o is not None else f"#{identifiant}"


# classe -> (code d'entité, « de l'… », référence, détail)
META = {
    Utilisateur: ("UTILISATEUR", "de l'utilisateur", lambda s, o: f"{o.prenom} {o.nom}", lambda s, o: f"rôle {_nom(s, Role, o.id_role, 'libelle_role')}"),
    CompteTresorerie: ("COMPTE", "du compte", lambda s, o: o.libelle_compte, lambda s, o: o.type_compte.value if o.type_compte else ""),
    Categorie: ("CATEGORIE", "de la catégorie", lambda s, o: o.libelle_categorie, lambda s, o: o.nature.value if o.nature else ""),
    Client: ("CLIENT", "du client", lambda s, o: o.nom_client, None),
    Fournisseur: ("FOURNISSEUR", "du fournisseur", lambda s, o: o.nom_fournisseur, None),
    MouvementTresorerie: ("MOUVEMENT", "de l'opération", lambda s, o: o.reference,
                          lambda s, o: f"{'recette' if _valeur(o.type_mouvement) == 'ENCAISSEMENT' else 'dépense'} de {_ar(o.montant)} — {o.libelle}"),
    Transfert: ("TRANSFERT", "du transfert", lambda s, o: o.reference,
                lambda s, o: f"{_ar(o.montant)} de {_nom(s, CompteTresorerie, o.id_compte_source, 'libelle_compte')} vers {_nom(s, CompteTresorerie, o.id_compte_destination, 'libelle_compte')}"),
    Facture: ("FACTURE", "de la facture", lambda s, o: o.reference,
              lambda s, o: f"{'créance' if _valeur(o.type_facture) == 'CREANCE' else 'dette'} de {_ar(o.montant)} — "
                           + (_nom(s, Client, o.id_client, 'nom_client') if o.id_client else _nom(s, Fournisseur, o.id_fournisseur, 'nom_fournisseur'))),
    Commande: ("COMMANDE", "de la commande", lambda s, o: o.reference,
               lambda s, o: f"{'devis' if _valeur(o.type_commande) == 'DEVIS' else 'bon de commande'} {'client' if _valeur(o.sens) == 'CLIENT' else 'fournisseur'} de {_ar(o.montant)}"),
    Cloture: ("CLOTURE", "de la clôture", lambda s, o: f"jusqu'au {o.date_fin.strftime('%d/%m/%Y')}", lambda s, o: "période verrouillée"),
    PrevisionRecurrente: ("RECURRENCE", "de la prévision récurrente", lambda s, o: o.libelle,
                          lambda s, o: f"{_ar(o.montant)}, {_valeur(o.frequence).lower()}, le {o.jour_du_mois} du mois"),
    Budget: ("BUDGET", "du budget", lambda s, o: _nom(s, Categorie, o.id_categorie, "libelle_categorie"), lambda s, o: f"{_ar(o.montant_previsionnel)}, période {_valeur(o.periode).lower()}"),
    Prevision: ("PREVISION", "de la prévision", lambda s, o: o.libelle, lambda s, o: f"{_ar(o.montant)} le {_valeur(o.date_prevue)}"),
    Rapprochement: ("RAPPROCHEMENT", "du rapprochement", lambda s, o: f"{_nom(s, CompteTresorerie, o.id_compte, 'libelle_compte')} au {_valeur(o.date_rapprochement)}",
                    lambda s, o: f"écart {_ar(o.ecart)}"),
}


def _instantane(o) -> dict:
    etat = {}
    for attr in inspect(o).mapper.column_attrs:
        if attr.key in SENSIBLES or attr.key in IGNORES:
            continue
        v = _valeur(getattr(o, attr.key, None))
        if v is not None:
            etat[attr.key] = v
    return etat


def _modifications(o) -> dict:
    chg = {}
    etat = inspect(o)
    for attr in etat.mapper.column_attrs:
        if attr.key in IGNORES:
            continue
        h = etat.attrs[attr.key].history
        if not h.has_changes():
            continue
        avant = _valeur(h.deleted[0]) if h.deleted else None
        apres = _valeur(h.added[0]) if h.added else None
        if avant == apres:
            continue
        chg[attr.key] = {"avant": "(masqué)", "apres": "(modifié)"} if attr.key in SENSIBLES else {"avant": avant, "apres": apres}
    return chg


def _decrire(s: Session, o, operation: str, chg: dict) -> tuple[str, str]:
    code, de, ref_fn, detail_fn = META[type(o)]
    ref = ref_fn(s, o)
    detail = ""
    try:
        detail = detail_fn(s, o) if detail_fn else ""
    except Exception:  # le détail est un confort : ne jamais bloquer l'action
        pass
    suffixe = f" — {detail}" if detail else ""

    if operation == "insert":
        return f"{code}_CREE", f"Création {de} {ref}{suffixe}"
    if operation == "delete":
        return f"{code}_SUPPRIME", f"Suppression {de} {ref}"
    if "mot_de_passe" in chg:
        return "MOT_DE_PASSE_MODIFIE", f"Modification du mot de passe {de} {ref}"
    if "statut" in chg:
        nouveau = chg["statut"]["apres"]
        motif = f" — motif : {o.motif_annulation}" if getattr(o, "motif_annulation", None) else ""
        return f"{code}_{nouveau}", f"{VERBES_STATUT.get(nouveau, 'Changement de statut')} {de} {ref}{suffixe}{motif}"
    if chg.get("annulee", {}).get("apres") is True:
        return f"{code}_ANNULE", f"Annulation {de} {ref}{suffixe}"
    if "actif" in chg:
        on = chg["actif"]["apres"] is True
        return f"{code}_{'REACTIVE' if on else 'DESACTIVE'}", f"{'Réactivation' if on else 'Désactivation'} {de} {ref}"
    if "id_role" in chg and isinstance(o, Utilisateur):
        a, b = (_nom(s, Role, chg["id_role"][k], "libelle_role") for k in ("avant", "apres"))
        return "ROLE_MODIFIE", f"Changement de rôle {de} {ref} : {a} → {b}"
    return f"{code}_MODIFIE", f"Modification {de} {ref}"


@event.listens_for(Session, "after_flush")
def _journaliser_flush(session: Session, _contexte) -> None:
    objets = [(o, "insert") for o in session.new] + [(o, "update") for o in session.dirty] + [(o, "delete") for o in session.deleted]
    utilisateur = session.info.get("audit_user")
    source = " — via l'assistant" if session.info.get("audit_source") == "assistant" else ""
    lignes = []
    for o, operation in objets:
        if type(o) not in META:
            continue
        try:
            chg = _modifications(o) if operation == "update" else {}
            if operation == "update" and not chg:
                continue
            action, description = _decrire(session, o, operation, chg)
            code = META[type(o)][0]
            ref = META[type(o)][2](session, o)
            donnees = ({"modifications": chg} if operation == "update" else {"valeurs": _instantane(o)})
            identifiant = inspect(o).mapper.primary_key_from_instance(o)[0]
        except Exception:  # repli minimal : l'action est toujours tracée
            log.exception("Description du journal impossible pour %s", type(o).__name__)
            code, action, description, ref, donnees, identifiant = type(o).__name__.upper(), f"{type(o).__name__.upper()}_{operation.upper()}", f"{operation} sur {type(o).__name__}", None, None, None
        lignes.append({
            "date_action": datetime.now(), "id_utilisateur": utilisateur[0] if utilisateur else None,
            "utilisateur_nom": utilisateur[1] if utilisateur else "Système", "adresse_ip": utilisateur[2] if utilisateur else None,
            "action": action, "entite": code, "id_entite": identifiant, "reference": str(ref)[:150] if ref else None,
            "description": (description + source)[:500], "donnees": json.dumps(donnees, ensure_ascii=False, default=str) if donnees else None,
        })
    if lignes:  # écriture directe, dans la même transaction : l'action et sa trace réussissent ou échouent ensemble
        session.connection().execute(insert(JournalAudit.__table__), lignes)


# ---------------------------------------------------------------- journal en écriture seule
@event.listens_for(JournalAudit, "before_update")
@event.listens_for(JournalAudit, "before_delete")
def _interdire_modification(*_):
    raise RuntimeError("Le journal d'activité est en écriture seule : aucune modification ni suppression n'est permise")


def journaliser(db: Session, action: str, description: str, *, entite: str | None = None, id_entite: int | None = None,
                reference: str | None = None, details: dict | None = None, nom: str | None = None, ip: str | None = None) -> None:
    """Enregistre un événement qui n'est pas une écriture en base (connexion, export, e-mail, import...). Le commit reste à l'appelant."""
    u = db.info.get("audit_user")
    db.add(JournalAudit(
        date_action=datetime.now(), id_utilisateur=u[0] if u else None,
        utilisateur_nom=(u[1] if u else (nom or "Système"))[:150], adresse_ip=(u[2] if u else ip),
        action=action, entite=entite, id_entite=id_entite, reference=reference[:150] if reference else None,
        description=description[:500], donnees=json.dumps(details, ensure_ascii=False, default=str) if details else None,
    ))
