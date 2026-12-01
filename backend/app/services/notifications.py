from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import (Budget, CompteTresorerie, MouvementTresorerie, Notification, Statut,
                      TypeFacture)
from . import budgets as svc_budgets
from .factures import factures_ouvertes
from .tresorerie import D, soldes_comptes

JOURS_PREAVIS = 7


def notifier(db: Session, id_utilisateur: int, type_: str, message: str, cle: str) -> None:
    """Cree une notification une seule fois par (utilisateur, cle). Le commit est fait par l'appelant."""
    existe = db.scalar(select(Notification.id_notification).where(
        Notification.id_utilisateur == id_utilisateur, Notification.cle == cle))
    if not existe:
        db.add(Notification(id_utilisateur=id_utilisateur, type_notification=type_, message=message[:255], cle=cle))


def generer_alertes(db: Session, id_utilisateur: int, valideur: bool) -> None:
    aujourdhui = date.today()

    comptes = db.scalars(select(CompteTresorerie).where(CompteTresorerie.actif.is_(True))).all()
    soldes = soldes_comptes(db, comptes)  # 3 requetes pour tous les comptes (au lieu de 4 par compte)
    for c in comptes:
        if soldes[c.id_compte] < D(c.seuil_minimum):
            notifier(db, id_utilisateur, "SOLDE_FAIBLE", f"Solde faible sur le compte {c.libelle_compte}",
                     f"SOLDE:{c.id_compte}:{aujourdhui}")

    for f in factures_ouvertes(db):
        echeance = f.date_echeance_courante or f.date_echeance  # paiement par mois : la plus ancienne mensualite impayee
        jours = (echeance - aujourdhui).days
        mensuel = f.mode_reglement == "PAR_MOIS"
        cle = f"ECH:{f.id_facture}:M{f.numero_echeance_courante}" if mensuel else f"ECH:{f.id_facture}"
        detail = f", mensualite {f.numero_echeance_courante}" if mensuel else ""
        nature = "client" if f.type_facture == TypeFacture.CREANCE else "fournisseur"
        if jours < 0:
            notifier(db, id_utilisateur, "FACTURE_RETARD",
                     f"Facture {nature} {f.reference} ({f.tiers_nom}){detail} en retard de {-jours} jour(s)",
                     f"{cle}:RETARD")
        elif jours <= JOURS_PREAVIS:
            notifier(db, id_utilisateur, "FACTURE_ECHEANCE",
                     f"Facture {nature} {f.reference} ({f.tiers_nom}){detail} arrive a echeance le {echeance}",
                     f"{cle}:PROCHE")

    for b in db.scalars(select(Budget).where(Budget.actif.is_(True), Budget.date_debut <= aujourdhui,
                                             Budget.date_fin >= aujourdhui)).unique():
        calcul = svc_budgets.calculer(db, b)
        if calcul["etat"] == "DEPASSE":
            notifier(db, id_utilisateur, "BUDGET_DEPASSE", f"Budget depasse : {b.categorie_libelle}",
                     f"BUD:{b.id_budget}")
        elif calcul["risque_depassement"]:  # prevu + commandes depasseront le budget : prevenir avant que ce soit fait
            notifier(db, id_utilisateur, "BUDGET_A_SURVEILLER",
                     f"Budget a surveiller : {b.categorie_libelle}, engage {int(calcul['engage']):,} Ar sur {int(b.montant_previsionnel):,} Ar".replace(",", " "),
                     f"BUD:{b.id_budget}:RISQUE")

    if valideur:
        M = MouvementTresorerie
        n = db.scalar(select(func.count(M.id_mouvement)).where(M.statut == Statut.BROUILLON)) or 0
        if n:
            notifier(db, id_utilisateur, "EN_ATTENTE", f"{n} operation(s) en attente de validation",
                     f"ATT:{aujourdhui}:{n}")
    db.commit()
