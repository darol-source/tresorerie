"""« A traiter » : ce qui attend une action, selon le role. Lecture seule ; les actions se font sur les ecrans indiques."""
from datetime import date, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import COMPTABLE, DG, RF, ROLES_SAISIE, ROLES_VALIDATION, get_current_user
from ..models import (ContratLocation, PieceCommande, Budget, Commande, Facture, MouvementTresorerie, Prevision, Rapprochement, SensCommande, Statut, StatutCommande,
                      StatutPrevision, StatutRapprochement, TypeCommande, TypeFacture, TypeMouvement, Utilisateur)
from ..services import budgets as svc_budgets
from ..services import commandes as svc_commandes
from ..services import previsions_liees
from ..services.ecarts import a_regulariser
from ..services.factures import enrichir, payes_par_facture
from ..services.previsions_recurrentes import synchroniser
from ..services.tresorerie import D

router = APIRouter(prefix="/a-traiter", tags=["A traiter"])

HORIZON = 7  # jours : les echeances proches apparaissent avant d'etre en retard
APERCU = 5   # elements montres par groupe


def element(titre: str, detail: str = "", montant=None, jour: date | None = None, cherche: str = "", retard: bool = False) -> dict:
    return {"titre": titre, "detail": detail, "montant": montant, "date": jour, "cherche": cherche, "retard": retard}


def groupe(cle: str, titre: str, aide: str, page: str, elements: list[dict], compte: bool = True) -> dict:
    """compte=False : pour information, sans action attendue de cet utilisateur (hors pastille du menu)."""
    montants = [D(e["montant"]) for e in elements if e["montant"] is not None]
    return {"cle": cle, "titre": titre, "aide": aide, "page": page, "compte": compte, "nombre": len(elements),
            "montant": sum(montants, Decimal("0")) if montants else None, "elements": elements[:APERCU]}


def operations(db: Session, user: Utilisateur | None = None, sans_justificatif: bool = False) -> list[dict]:
    M = MouvementTresorerie
    stmt = select(M).where(M.statut == Statut.BROUILLON).order_by(M.date_mouvement, M.id_mouvement)
    if user:
        stmt = stmt.where(M.id_utilisateur == user.id_utilisateur)
    return [element(m.libelle, f"{'Recette' if m.type_mouvement == TypeMouvement.ENCAISSEMENT else 'Dépense'} · {m.compte_libelle} · {m.utilisateur_nom}",
                    m.montant, m.date_mouvement, m.reference) for m in db.scalars(stmt).unique() if not (sans_justificatif and m.justificatif)]


def factures(db: Session, limite: date, aujourdhui: date) -> dict[TypeFacture, list[dict]]:
    """Factures a regler dans les prochains jours, hors celles dont le paiement saisi attend deja la validation."""
    M = MouvementTresorerie
    saisis: dict[int, Decimal] = {}
    for m in db.scalars(select(M).where(M.statut == Statut.BROUILLON, M.id_facture.is_not(None))).unique():
        saisis[m.id_facture] = saisis.get(m.id_facture, Decimal("0")) + D(m.montant)
    payes = payes_par_facture(db)
    sorties: dict[TypeFacture, list[dict]] = {TypeFacture.CREANCE: [], TypeFacture.DETTE: []}
    for f in db.scalars(select(Facture).where(Facture.annulee.is_(False))).unique():
        o = enrichir(f, payes, aujourdhui)
        echeance = o.date_echeance_courante or o.date_echeance
        if D(o.reste) <= 0 or echeance > limite or saisis.get(f.id_facture, 0) >= D(o.reste):
            continue
        montant = o.montant_echeance_courante or o.reste
        detail = f"{o.reference} · en retard de {o.jours_retard} j" if o.en_retard else f"{o.reference} · à échéance"
        sorties[f.type_facture].append(element(o.tiers_nom, detail, montant, echeance, o.reference, o.en_retard))
    for liste in sorties.values():
        liste.sort(key=lambda e: e["date"])
    return sorties


def contrats_a_joindre(db: Session) -> list[dict]:
    """Contrats de location signes sans leur document : rien ne peut etre encaisse."""
    stmt = select(Commande).join(ContratLocation, ContratLocation.id_commande == Commande.id_commande).where(
        Commande.statut == StatutCommande.OUVERTE, Commande.type_commande == TypeCommande.BON_COMMANDE,
        Commande.id_commande.not_in(select(PieceCommande.id_commande))).order_by(Commande.date_commande)
    return [element(c.tiers_nom, c.numero_document, c.montant, c.date_commande, c.numero_document) for c in db.scalars(stmt).unique()]


def commandes(db: Session, limite: date, aujourdhui: date) -> tuple[dict, dict]:
    """(bons de commande a regler ou facturer, devis dont la date prevue est depassee), par sens."""
    ctx = svc_commandes.contexte(db)
    en_cours = set(db.scalars(select(MouvementTresorerie.id_commande).where(
        MouvementTresorerie.statut == Statut.BROUILLON, MouvementTresorerie.id_commande.is_not(None))))
    bons = {SensCommande.CLIENT: [], SensCommande.FOURNISSEUR: [], "LOCATION": []}
    devis = {SensCommande.CLIENT: [], SensCommande.FOURNISSEUR: [], "LOCATION": []}
    stmt = select(Commande).where(Commande.statut == StatutCommande.OUVERTE, Commande.date_paiement_prevue <= limite).order_by(Commande.date_paiement_prevue)
    for c in db.scalars(stmt).unique():
        o = svc_commandes.enrichir(c, ctx)
        retard = c.date_paiement_prevue < aujourdhui
        e = element(c.tiers_nom, c.numero_document or c.reference, None, c.date_paiement_prevue, c.numero_document or c.reference, retard)
        cle = "LOCATION" if c.location else c.sens
        if c.type_commande == TypeCommande.DEVIS:
            if retard:
                devis[cle].append({**e, "montant": c.montant})
        elif D(o.reste_a_facturer) > 0 and c.id_commande not in en_cours:
            bons[cle].append({**e, "montant": o.reste_a_facturer})
    return bons, devis


@router.get("")
def a_traiter(db: Session = Depends(get_db), user: Utilisateur = Depends(get_current_user)):
    role, aujourdhui = user.role_libelle, date.today()
    limite = aujourdhui + timedelta(days=HORIZON)
    valideur, saisie, gere = role in ROLES_VALIDATION, role in ROLES_SAISIE, role in (DG, RF)
    rapproche = role in (DG, RF, COMPTABLE)
    groupes: list[dict] = []

    if valideur:
        groupes.append(groupe("validations", "Opérations à valider", "Elles ne modifient pas le solde tant qu'elles ne sont pas validées.",
                              "validations", operations(db)))

    if saisie:  # sans justificatif, l'operation ne peut pas etre validee ; le directeur la compte deja dans « a valider »
        groupes.append(groupe("justificatifs", "Justificatifs à joindre", "Sans pièce, ces opérations en attente ne peuvent pas être validées.",
                              "mouvements", operations(db, sans_justificatif=True), compte=not valideur))

    if rapproche:
        R = Rapprochement
        tous = db.scalars(select(R).order_by(R.date_rapprochement, R.id_rapprochement)).unique().all()
        ecarts = [r for r in tous if a_regulariser(r) and r.statut != StatutRapprochement.VALIDE]
        groupes.append(groupe("ecarts", "Écarts de rapprochement à traiter", "Justifiez-les ou régularisez-les.", "rapprochement", [
            element(r.compte_libelle, "Excédent" if r.ecart > 0 else "Manquant", abs(D(r.ecart)), r.date_rapprochement, r.compte_libelle) for r in ecarts]))
        if valideur:
            groupes.append(groupe("rapprochements", "Rapprochements à valider", "Sans écart, ou déjà régularisés.", "rapprochement", [
                element(r.compte_libelle, "En cours", None, r.date_rapprochement, r.compte_libelle)
                for r in tous if r.statut != StatutRapprochement.VALIDE and not a_regulariser(r)
                and not (r.ajustement and r.ajustement.statut == Statut.BROUILLON)]))

    if saisie:
        par_type = factures(db, limite, aujourdhui)
        bons, devis = commandes(db, limite, aujourdhui)
        groupes += [
            groupe("contrats", "Contrats de location à joindre", "Sans le contrat signé, aucun loyer ne peut être encaissé.", "locations", contrats_a_joindre(db)),
            groupe("locations", "Locations à encaisser", f"Paiement prévu dépassé ou sous {HORIZON} jours.", "locations", bons["LOCATION"]),
            groupe("creances", "Créances à encaisser", f"En retard ou à échéance sous {HORIZON} jours.", "factures", par_type[TypeFacture.CREANCE]),
            groupe("dettes", "Dettes à payer", f"En retard ou à échéance sous {HORIZON} jours.", "factures-achats", par_type[TypeFacture.DETTE]),
            groupe("commandes-clients", "Commandes clients à encaisser ou facturer", f"Paiement prévu dépassé ou sous {HORIZON} jours.", "commandes", bons[SensCommande.CLIENT]),
            groupe("commandes-fournisseurs", "Commandes fournisseurs à régler", f"Paiement prévu dépassé ou sous {HORIZON} jours.", "commandes-achats", bons[SensCommande.FOURNISSEUR]),
        ]
        if valideur:
            groupes += [
                groupe("projets-location", "Projets de location sans réponse", "Date prévue dépassée : confirmez-les ou annulez-les.", "locations", devis["LOCATION"]),
                groupe("devis-clients", "Devis clients sans réponse", "Date prévue dépassée : confirmez-les ou annulez-les.", "commandes", devis[SensCommande.CLIENT]),
                groupe("devis-fournisseurs", "Devis fournisseurs sans réponse", "Date prévue dépassée : confirmez-les ou annulez-les.", "commandes-achats", devis[SensCommande.FOURNISSEUR]),
            ]
        synchroniser(db)  # previsions recurrentes a jour
        P = Prevision
        prises = previsions_liees.reservations(db)  # un paiement saisi attend deja la validation : rien a faire de plus
        passees = [p for p in db.scalars(select(P).where(P.statut == StatutPrevision.PREVU, P.date_prevue < aujourdhui).order_by(P.date_prevue))
                   if p.id_prevision not in prises]
        groupes.append(groupe("doublons", "Prévisions peut-être déjà payées", "Une opération validée y ressemble : confirmez, sinon le montant est compté deux fois.", "previsions", [
            element(mv.libelle, f"Prévision « {trouvees[0].libelle} » encore attendue", mv.montant, mv.date_mouvement)
            for mv, trouvees in previsions_liees.doublons(db)]))
        groupes.append(groupe("previsions", "Prévisions dépassées", "Réalisez-les avec l'opération correspondante, ou annulez-les.", "previsions", [
            element(p.libelle, "Recette prévue" if p.type_prevision == TypeMouvement.ENCAISSEMENT else "Dépense prévue", p.montant, p.date_prevue, p.libelle, True)
            for p in passees]))

    if gere:
        depasses = []
        for b in db.scalars(select(Budget).where(Budget.actif.is_(True), Budget.date_debut <= aujourdhui, Budget.date_fin >= aujourdhui)).unique():
            c = svc_budgets.calculer(db, b)
            if c["etat"] == "DEPASSE" or c["risque_depassement"]:
                depasses.append(element(b.categorie_libelle, "Dépassé" if c["etat"] == "DEPASSE" else "Dépassement à venir",
                                        c["depassement"] if c["etat"] == "DEPASSE" else c["engage"] - D(b.montant_previsionnel),
                                        None, b.categorie_libelle))
        groupes.append(groupe("budgets", "Budgets à surveiller", "Montant : ce qui dépasse le budget.", "budgets", depasses))

    if saisie and not valideur:
        groupes.append(groupe("mes-saisies", "Mes saisies en attente de validation", "Pour information : le directeur général doit les valider.",
                              "mouvements", operations(db, user), compte=False))

    groupes = [g for g in groupes if g["nombre"]]
    return {"total": sum(g["nombre"] for g in groupes if g["compte"]), "groupes": groupes}
