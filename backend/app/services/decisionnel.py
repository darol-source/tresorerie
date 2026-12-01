"""Indicateurs d'aide a la decision du tableau de bord. Lecture seule.

Perimetre : comptes actifs en devise de base. Seules les operations VALIDEES comptent dans le passe ; l'avenir vient des
previsions, des factures ouvertes et des bons de commande (memes flux que l'ecran « Previsions »)."""
import calendar
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import settings
from ..deps import COMPTABLE, DG, RF
from ..models import (Budget, Categorie, Client, Fournisseur, MouvementTresorerie, Rapprochement, Statut, Transfert, TypeFacture,
                      TypeMouvement)
from ..schemas import MouvementOut
from . import budgets as svc_budgets
from .ecarts import a_regulariser
from .factures import enrichir, payes_par_facture
from .flux import evolution_mensuelle, flux_prevus
from .tresorerie import D, _filtres_transferts_externes, perimetre, somme_mouvements, soldes_comptes

ENC, DEC = TypeMouvement.ENCAISSEMENT, TypeMouvement.DECAISSEMENT
ZERO = Decimal("0")
TRANCHES = ["Pas encore échu", "1 à 30 j", "31 à 60 j", "Plus de 60 j"]
CATEGORIES_MAX = 7  # au-dela, regroupees dans « Autres »


def ar(montant) -> str:
    return f"{int(D(montant).to_integral_value()):,}".replace(",", " ") + " Ar"


def mois_precedent(jour: date) -> tuple[date, date]:
    """Meme tranche de jours du mois precedent (du 1er au meme quantieme, ou a la fin du mois s'il est plus court)."""
    fin_prec = jour.replace(day=1) - timedelta(days=1)
    return fin_prec.replace(day=1), fin_prec.replace(day=min(jour.day, fin_prec.day))


def bornes(periode: str, jour: date) -> dict:
    """Periode analysee et periode de comparaison, de meme nature."""
    if periode == "trimestre":
        debut, fin = jour - timedelta(days=89), jour
        debut_prec, fin_prec = jour - timedelta(days=179), jour - timedelta(days=90)
    elif periode == "annee":
        debut, fin = date(jour.year, 1, 1), jour
        debut_prec = date(jour.year - 1, 1, 1)
        fin_prec = date(jour.year - 1, jour.month, min(jour.day, calendar.monthrange(jour.year - 1, jour.month)[1]))
    else:
        debut, fin = jour.replace(day=1), jour
        debut_prec, fin_prec = mois_precedent(jour)
    return {"debut": debut, "fin": fin, "debut_prec": debut_prec, "fin_prec": fin_prec}


def par_jour(db: Session, ids: list[int], debut: date, fin: date) -> dict[tuple[date, TypeMouvement], Decimal]:
    M = MouvementTresorerie
    lignes = db.execute(select(M.date_mouvement, M.type_mouvement, func.sum(M.montant)).where(
        M.statut == Statut.VALIDE, M.id_compte.in_(ids), M.date_mouvement >= debut, M.date_mouvement <= fin
    ).group_by(M.date_mouvement, M.type_mouvement))
    return {(d, t): D(m) for d, t, m in lignes}


def tendance_solde(db: Session, ids: list[int], solde: Decimal, jour: date, jours: int = 30) -> list[dict]:
    """Solde de fin de journee des `jours` derniers jours, reconstitue en remontant depuis le solde actuel."""
    debut = jour - timedelta(days=jours)
    mouvements = par_jour(db, ids, debut, date.max)
    nets: dict[date, Decimal] = {}
    for (d, t), m in mouvements.items():
        nets[d] = nets.get(d, ZERO) + (m if t == ENC else -m)
    if ids:
        for entrant, signe in ((True, 1), (False, -1)):
            for d, m in db.execute(select(Transfert.date_transfert, func.sum(Transfert.montant)).where(
                    *_filtres_transferts_externes(ids, entrant), Transfert.date_transfert >= debut).group_by(Transfert.date_transfert)):
                nets[d] = nets.get(d, ZERO) + signe * D(m)
    courant = solde - sum((m for d, m in nets.items() if d > jour), ZERO)
    points = []
    for k in range(jours + 1):
        d = jour - timedelta(days=k)
        points.append({"date": d, "solde": courant})
        courant -= nets.get(d, ZERO)
    return points[::-1]


def projection(db: Session, solde: Decimal, seuil: Decimal, jour: date, horizon: int) -> dict:
    """Solde attendu jour par jour, resume par semaine. « Prudent » : les encaissements deja en retard ne rentrent pas.
    Les montants en retard (entrees et sorties) sont places aujourd'hui."""
    fin = jour + timedelta(days=horizon)
    flux, _ = flux_prevus(db, fin)
    jours: dict[date, list[Decimal]] = {}  # [entrees, sorties, entrees en retard]
    for d, type_mv, montant in flux:
        cases = jours.setdefault(max(d, jour), [ZERO, ZERO, ZERO])
        cases[0 if type_mv == ENC else 1] += montant
        if type_mv == ENC and d < jour:
            cases[2] += montant
    attendu = prudent = solde
    points, bas, bas_prudent, risque = [], None, None, None
    entrees = sorties = ZERO
    for k in range(horizon + 1):
        d = jour + timedelta(days=k)
        e, s, retard = jours.get(d, [ZERO, ZERO, ZERO])
        attendu += e - s
        prudent += e - retard - s
        entrees, sorties = entrees + e, sorties + s
        if bas is None or attendu < bas["montant"]:
            bas = {"date": d, "montant": attendu}
        if bas_prudent is None or prudent < bas_prudent["montant"]:
            bas_prudent = {"date": d, "montant": prudent}
        if risque is None and (prudent < seuil or prudent < 0):
            risque = {"date": d, "montant": prudent, "negatif": prudent < 0}
        if k % 7 == 6 or k == horizon:  # fin de semaine (ou de l'horizon)
            points.append({"date": d, "attendu": attendu, "prudent": prudent, "encaissements": entrees, "decaissements": sorties})
            entrees = sorties = ZERO
    solde_30 = [ZERO, ZERO]
    for d, (e, s, retard) in jours.items():
        if d <= jour + timedelta(days=30):
            solde_30[0] += e - s
            solde_30[1] += e - retard - s
    return {"horizon": horizon, "points": points, "seuil": seuil, "bas": bas, "bas_prudent": bas_prudent, "premier_risque": risque,
            "solde_30j": solde + solde_30[0], "solde_30j_prudent": solde + solde_30[1]}


def rythme_du_mois(db: Session, ids: list[int], jour: date) -> list[dict]:
    """Cumul jour par jour des recettes et depenses : ce mois (jusqu'a aujourd'hui) contre le mois precedent."""
    debut = jour.replace(day=1)
    fin_prec = debut - timedelta(days=1)
    debut_prec = fin_prec.replace(day=1)
    donnees = par_jour(db, ids, debut_prec, jour)
    cumuls = {"recettes": ZERO, "depenses": ZERO, "recettes_prec": ZERO, "depenses_prec": ZERO}
    lignes = []
    for n in range(1, max(calendar.monthrange(jour.year, jour.month)[1], fin_prec.day) + 1):
        ligne: dict = {"jour": n}
        for suffixe, premier, dernier in (("", debut, jour), ("_prec", debut_prec, fin_prec)):
            present = n <= dernier.day
            for nom, t in (("recettes", ENC), ("depenses", DEC)):
                if present:
                    cumuls[nom + suffixe] += donnees.get((premier.replace(day=n), t), ZERO)
                ligne[nom + suffixe] = cumuls[nom + suffixe] if present else None
        lignes.append(ligne)
    return lignes


def montants_par(db: Session, colonne, jointure, cle, ids, type_mv, debut, fin) -> dict[str, Decimal]:
    M = MouvementTresorerie
    return {nom: D(m) for nom, m in db.execute(
        select(colonne, func.sum(M.montant)).join(jointure, cle).where(
            M.statut == Statut.VALIDE, M.type_mouvement == type_mv, M.id_compte.in_(ids),
            M.date_mouvement >= debut, M.date_mouvement <= fin).group_by(colonne))}


def categories(db: Session, ids: list[int], type_mv: TypeMouvement, b: dict) -> list[dict]:
    M = MouvementTresorerie
    args = (db, Categorie.libelle_categorie, Categorie, Categorie.id_categorie == M.id_categorie, ids, type_mv)
    actuel, avant = montants_par(*args, b["debut"], b["fin"]), montants_par(*args, b["debut_prec"], b["fin_prec"])
    lignes = [{"categorie": n, "montant": actuel.get(n, ZERO), "precedent": avant.get(n, ZERO)} for n in set(actuel) | set(avant)]
    lignes.sort(key=lambda x: (-x["montant"], -x["precedent"], x["categorie"]))
    if len(lignes) > CATEGORIES_MAX + 1:
        reste = lignes[CATEGORIES_MAX:]
        lignes = lignes[:CATEGORIES_MAX] + [{"categorie": f"Autres ({len(reste)})", "montant": sum((x["montant"] for x in reste), ZERO),
                                             "precedent": sum((x["precedent"] for x in reste), ZERO)}]
    return lignes


def principaux_tiers(db: Session, ids: list[int], b: dict) -> dict:
    M = MouvementTresorerie
    sorties = {}
    for cle, modele, nom, lien, type_mv in (("clients", Client, Client.nom_client, Client.id_client == M.id_client, ENC),
                                            ("fournisseurs", Fournisseur, Fournisseur.nom_fournisseur, Fournisseur.id_fournisseur == M.id_fournisseur, DEC)):
        montants = montants_par(db, nom, modele, lien, ids, type_mv, b["debut"], b["fin"])
        total = somme_mouvements(db, type_mv, debut=b["debut"], fin=b["fin"], ids_comptes=ids)
        sorties[cle] = [{"nom": n, "montant": m, "part": round(float(m / total * 100), 1) if total else 0.0}
                        for n, m in sorted(montants.items(), key=lambda x: (-x[1], x[0]))[:5]]
    return sorties


def tranche(jours_de_retard: int) -> int:
    return 0 if jours_de_retard <= 0 else 1 if jours_de_retard <= 30 else 2 if jours_de_retard <= 60 else 3


def factures(db: Session, jour: date) -> dict:
    """Creances et dettes : reste par anciennete du retard, taux de reglement et plus gros retardataires."""
    from ..models import Facture
    payes = payes_par_facture(db)
    toutes = [enrichir(f, payes, jour) for f in db.scalars(select(Facture).where(Facture.annulee.is_(False))).unique()]
    sorties: dict = {}
    for cle, type_facture in (("creances", TypeFacture.CREANCE), ("dettes", TypeFacture.DETTE)):
        lignes = [f for f in toutes if f.type_facture == type_facture]
        montants, retards = [ZERO] * len(TRANCHES), {}
        for f in lignes:
            echeances = f.echeances or [{"date_echeance": f.date_echeance, "reste": f.reste}]
            for e in echeances:
                if D(e["reste"]) <= 0:
                    continue
                age = (jour - e["date_echeance"]).days
                montants[tranche(age)] += D(e["reste"])
                if age > 0:
                    r = retards.setdefault(f.tiers_nom, {"tiers": f.tiers_nom, "montant": ZERO, "jours": 0})
                    r["montant"] += D(e["reste"])
                    r["jours"] = max(r["jours"], age)
        total = sum((D(f.montant) for f in lignes), ZERO)
        paye = sum((D(f.montant_paye) for f in lignes), ZERO)
        sorties[cle] = {
            "reste": sum(montants, ZERO), "en_retard": sum(montants[1:], ZERO), "taux": round(float(paye / total * 100), 1) if total else None,
            "anciennete": [{"tranche": n, "montant": m} for n, m in zip(TRANCHES, montants)],
            "retards": sorted(retards.values(), key=lambda r: (-r["montant"], r["tiers"]))[:5], "nombre_tiers_en_retard": len(retards),
        }
    return sorties


def budgets_en_cours(db: Session, jour: date) -> list[dict]:
    lignes = []
    for b in db.scalars(select(Budget).where(Budget.actif.is_(True), Budget.date_debut <= jour, Budget.date_fin >= jour)).unique():
        c = svc_budgets.calculer(db, b)
        bp = D(b.montant_previsionnel)
        duree = (b.date_fin - b.date_debut).days + 1
        lignes.append({"libelle": b.categorie_libelle, "budget": bp, "reel": c["depenses_reelles"], "engage": c["engage"], "etat": c["etat"],
                       "risque": c["risque_depassement"], "taux": c["taux_consommation"] or 0.0, "taux_engage": c["taux_engage"] or 0.0,
                       "temps_ecoule": round((jour - b.date_debut).days * 100 / duree + 100 / duree, 1), "fin": b.date_fin})
    return sorted(lignes, key=lambda x: (-x["taux_engage"], x["libelle"]))


def decisions(db: Session, role: str, jour: date, comptes: list[dict], marge: Decimal, p: dict, f: dict, budgets: list[dict],
              depenses: list[dict]) -> list[dict]:
    """Ce qu'il faut decider, du plus grave au moins grave. Chaque ligne dit pourquoi, et ou agir."""
    sorties: list[dict] = []

    def ajouter(niveau, titre, detail, page, action):
        sorties.append({"niveau": niveau, "titre": titre, "detail": detail, "page": page, "action": action})

    r = p["premier_risque"]
    bas = p["bas_prudent"]
    if r and (r["negatif"] or bas["montant"] < 0):
        ajouter("critique", f"Trésorerie négative attendue (jusqu'à {ar(bas['montant'])} le {bas['date']:%d/%m})",
                "Scénario prudent : reportez des dépenses ou sécurisez des encaissements avant cette date.", "previsions", "Voir les prévisions")
    elif r:
        ajouter("critique" if (r["date"] - jour).days <= 14 else "attention",
                f"Solde sous le seuil minimum à partir du {r['date']:%d/%m}",
                f"Point le plus bas : {ar(bas['montant'])} le {bas['date']:%d/%m}, pour un seuil de {ar(p['seuil'])} (scénario prudent).",
                "previsions", "Voir les prévisions")

    faibles = [c for c in comptes if c["solde"] < c["seuil_minimum"]]
    reserves = {c["id_compte"]: c["solde"] - c["seuil_minimum"] for c in comptes}
    for c in faibles:
        manque = c["seuil_minimum"] - c["solde"]
        donneurs = [x for x in comptes if reserves[x["id_compte"]] >= manque and x["id_compte"] != c["id_compte"]]
        if donneurs:
            source = max(donneurs, key=lambda x: reserves[x["id_compte"]])
            reserves[source["id_compte"]] -= manque
            ajouter("attention", f"Transférer {ar(manque)} de « {source['libelle']} » vers « {c['libelle']} »",
                    f"« {c['libelle']} » est sous son seuil ; « {source['libelle']} » reste au-dessus du sien après le transfert.", "transferts", "Faire un transfert")
        else:
            ajouter("attention", f"« {c['libelle']} » est sous son seuil de {ar(manque)}",
                    "Aucun autre compte ne peut combler seul l'écart sans passer sous son propre seuil.", "comptes", "Voir les comptes")

    cr, dt = f["creances"], f["dettes"]
    if cr["en_retard"] > 0:
        premier = cr["retards"][0]
        ajouter("attention", f"Relancer {ar(cr['en_retard'])} de créances en retard",
                f"{cr['nombre_tiers_en_retard']} client(s). En tête : {premier['tiers']} ({ar(premier['montant'])}, {premier['jours']} j de retard).",
                "factures", "Voir les créances")
    if dt["en_retard"] > 0:
        possible = marge >= dt["en_retard"]
        ajouter("attention" if possible else "critique", f"Payer {ar(dt['en_retard'])} de dettes en retard",
                (f"La marge au-dessus des seuils ({ar(marge)}) suffit." if possible
                 else f"La marge au-dessus des seuils ({ar(max(marge, ZERO))}) ne suffit pas : choisissez les fournisseurs prioritaires."),
                "factures-achats", "Voir les dettes")

    depasses = [b for b in budgets if b["etat"] == "DEPASSE"]
    a_risque = [b for b in budgets if b["risque"] and b["etat"] != "DEPASSE"]
    if depasses:
        ajouter("attention", f"{len(depasses)} budget(s) dépassé(s)", ", ".join(f"{b['libelle']} ({b['taux']:.0f} %)" for b in depasses[:3]) + ".", "budgets", "Voir les budgets")
    if a_risque:
        ajouter("info", f"{len(a_risque)} budget(s) bientôt dépassé(s)", "Les dépenses à venir les feraient dépasser : "
                + ", ".join(b["libelle"] for b in a_risque[:3]) + ".", "budgets", "Voir les budgets")

    M = MouvementTresorerie
    attente = dict(db.execute(select(M.type_mouvement, func.sum(M.montant)).where(M.statut == Statut.BROUILLON).group_by(M.type_mouvement)).all())
    nombre = db.scalar(select(func.count()).select_from(M).where(M.statut == Statut.BROUILLON)) or 0
    if nombre:
        net = D(attente.get(ENC)) - D(attente.get(DEC))
        valideur = role == DG
        ajouter("attention" if valideur else "info", f"{nombre} opération(s) en attente de validation",
                f"Non comptées dans les soldes ni les prévisions. Effet net si tout est validé : {'+' if net >= 0 else '−'}{ar(abs(net))}.",
                "validations" if valideur else "mouvements", "Valider" if valideur else "Voir les opérations")

    if role in (DG, RF, COMPTABLE):
        ecarts = [x for x in db.scalars(select(Rapprochement)).unique() if a_regulariser(x) and x.statut.value != "VALIDE"]
        if ecarts:
            ajouter("info", f"{len(ecarts)} écart(s) de rapprochement à traiter", f"Total des écarts : {ar(sum((abs(D(x.ecart)) for x in ecarts), ZERO))}.",
                    "rapprochement", "Voir les rapprochements")

    hausses = sorted((x for x in depenses if x["montant"] > x["precedent"] > 0 and (x["montant"] - x["precedent"]) / x["precedent"] >= Decimal("0.2")),
                     key=lambda x: x["precedent"] - x["montant"])
    if hausses:
        h = hausses[0]
        ajouter("info", f"Dépenses « {h['categorie']} » en hausse de {float((h['montant'] - h['precedent']) / h['precedent'] * 100):.0f} %",
                f"{ar(h['montant'])} contre {ar(h['precedent'])} sur la période précédente.", "rapports", "Analyser")

    ordre = {"critique": 0, "attention": 1, "info": 2}
    return sorted(sorties, key=lambda x: ordre[x["niveau"]])


def tableau_decisionnel(db: Session, role: str, periode: str = "mois", horizon: int = 90, jour: date | None = None) -> dict:
    jour = jour or date.today()
    per = perimetre(db)
    ids = per.ids
    soldes = soldes_comptes(db, per.comptes)
    comptes = [{"id_compte": c.id_compte, "libelle": c.libelle_compte, "type": c.type_compte.value, "solde": soldes[c.id_compte],
                "seuil_minimum": D(c.seuil_minimum)} for c in per.comptes]
    solde = sum((c["solde"] for c in comptes), ZERO)
    seuil = sum((c["seuil_minimum"] for c in comptes), ZERO)

    # depense mensuelle moyenne sur les 90 derniers jours (ou depuis la premiere operation, avec au moins 30 jours de recul)
    M = MouvementTresorerie
    premiere = db.scalar(select(func.min(M.date_mouvement)).where(M.statut == Statut.VALIDE, M.id_compte.in_(ids)))
    recul = min((jour - premiere).days + 1, 90) if premiere else 0
    mensuelle = None
    if recul >= 30:
        mensuelle = (somme_mouvements(db, DEC, debut=jour - timedelta(days=recul - 1), fin=jour, ids_comptes=ids) * 30 / recul).quantize(Decimal("1"))

    tendance = tendance_solde(db, ids, solde, jour)
    p = projection(db, solde, seuil, jour, horizon)
    mois_courant, mois_avant = bornes("mois", jour), mois_precedent(jour)
    du_mois = {nom: somme_mouvements(db, t, debut=mois_courant["debut"], fin=jour, ids_comptes=ids) for nom, t in (("recettes", ENC), ("depenses", DEC))}
    avant = {nom: somme_mouvements(db, t, debut=mois_avant[0], fin=mois_avant[1], ids_comptes=ids) for nom, t in (("recettes", ENC), ("depenses", DEC))}
    f = factures(db, jour)
    b = bornes(periode, jour)
    cats = {"depenses": categories(db, ids, DEC, b), "recettes": categories(db, ids, ENC, b)}
    budgets = budgets_en_cours(db, jour)
    derniers = db.scalars(select(M).order_by(M.date_mouvement.desc(), M.id_mouvement.desc()).limit(8)).unique().all()
    return {
        "date": jour, "devise": settings.devise_base,
        "comptes_exclus_devise": [{"libelle": c.libelle_compte, "devise": c.devise} for c in per.exclus],
        "indicateurs": {
            "solde_total": solde, "solde_il_y_a_30j": tendance[0]["solde"], "seuil_total": seuil, "marge": solde - seuil,
            "depense_mensuelle": mensuelle, "autonomie_mois": round(float(solde / mensuelle), 1) if mensuelle and solde > 0 else None,
            "recettes_mois": du_mois["recettes"], "depenses_mois": du_mois["depenses"], "resultat_mois": du_mois["recettes"] - du_mois["depenses"],
            "recettes_mois_prec": avant["recettes"], "depenses_mois_prec": avant["depenses"], "resultat_mois_prec": avant["recettes"] - avant["depenses"],
        },
        "tendance": tendance, "projection": p, "comptes": comptes,
        "decisions": decisions(db, role, jour, comptes, solde - seuil, p, f, budgets, cats["depenses"]),
        "mois": evolution_mensuelle(db, per, jusqua=jour)[-12:],
        "rythme": rythme_du_mois(db, ids, jour),
        "periode": {"cle": periode, **b}, "categories": cats, "tiers": principaux_tiers(db, ids, b),
        "creances": f["creances"], "dettes": f["dettes"], "budgets": budgets,
        "dernieres_transactions": [MouvementOut.model_validate(m) for m in derniers],
    }
