"""Assistant de conseil : capacites qui s'appuient sur les donnees de l'application.

Deux niveaux, partages par l'assistant integre ET par les modeles d'IA (memes chiffres, memes droits) :
  - calc_*  (db, user, ...) -> dict structure et verifiable (lecture seule) ; `outil()` les expose aux modeles d'IA.
  - h_*     (Ctx) -> texte pour l'assistant integre ; les saisies (facture, paiement, prevision) preparent une PROPOSITION
            signee que l'utilisateur doit confirmer : rien n'est ecrit ici.

Regles inchangees : l'assistant ne valide, n'annule ni ne modifie jamais un solde, un utilisateur ou un role ; les capacites de
conseil sont reservees aux roles d'audit (Administrateur, DG, Responsable financier, Comptable)."""
import re
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select

from ...config import settings
from ...deps import ROLES_AUDIT
from ...models import Categorie, Client, CompteTresorerie, Fournisseur, ModePaiement, TypeFacture
from ..modes import completer_compte_mode
from ...routers import factures
from .. import agent as ag
from . import decisions as dec
from .langage import REFERENCE, ar, date_echeance, date_saisie, deux_periodes, fr, montant, norm, periode, retirer_echeance

HORIZON_JOURS = 30
MSG_ROLE = "Cette analyse est réservée aux rôles Administrateur, Directeur général, Responsable financier et Comptable."


def source() -> str:
    return f"Source : opérations validées, comptes actifs en {settings.devise_base}, au {fr(date.today())}."


def _garde(user) -> None:
    if user.role_libelle not in ROLES_AUDIT:
        raise ag.ErreurAgent(MSG_ROLE)


def lien(c, page: str, libelle: str) -> None:
    """Bouton de navigation affiche sous la reponse (lu par routers/agent.py)."""
    c.db.info.setdefault("assistant_liens", []).append({"page": page, "libelle": libelle})


def toutes_les_factures(db, user, type_facture: str | None = None) -> list[dict]:
    """Toutes les factures (sans la limite de 40 des outils), en dictionnaires."""
    liste = factures.lister(type_facture=TypeFacture(type_facture) if type_facture else None, statut_paiement=None, en_retard=None,
                            id_client=None, id_fournisseur=None, echeance_debut=None, echeance_fin=None, db=db, _=user)
    return [f.model_dump() for f in liste]


# ====================================================================== calculs (structures, verifiables)
def calc_variation(db, user, debut: date, fin: date, debut_b: date | None = None, fin_b: date | None = None) -> dict:
    """Explique l'ecart de resultat net entre [debut, fin] et une periode de comparaison (par defaut la precedente, meme duree)."""
    _garde(user)
    ra = ag._lire(db, user, "rapport_periode", {"debut": debut.isoformat(), "fin": fin.isoformat()})
    if debut_b is None or fin_b is None:
        debut_b, fin_b = ra["periode_precedente"]["debut"], ra["periode_precedente"]["fin"]
    rb = ag._lire(db, user, "rapport_periode", {"debut": debut_b.isoformat(), "fin": fin_b.isoformat()})
    return {"a": ra, "b": rb, "analyse": dec.contributions(ra, rb)}


def calc_faisabilite(db, user, montant_paiement, id_compte: int | None = None, horizon: int = HORIZON_JOURS) -> dict:
    """Verdict chiffre pour un paiement : solde, seuil du compte, solde previsionnel le plus bas sur `horizon` jours, seuil de validation."""
    _garde(user)
    valeur = Decimal(str(montant_paiement))
    if valeur <= 0:
        raise ag.ErreurAgent("Le montant doit être positif.")
    d = ag._lire(db, user, "get_tableau_de_bord", {})
    comptes = d["soldes_comptes"]
    cible = None
    if id_compte:
        cible = next((x for x in comptes if x["id_compte"] == id_compte), None)
        if not cible:
            raise ag.ErreurAgent("Compte introuvable ou hors périmètre (compte inactif ou en autre devise).")
    p = ag._lire(db, user, "solde_previsionnel", {"jusqua": (date.today() + timedelta(days=horizon)).isoformat(), "granularite": "semaine"})
    previsions = [(x["periode"], x["solde_previsionnel"]) for x in p["periodes"]]
    if cible:
        res = dec.verdict_paiement(valeur, cible["solde"], cible["seuil_minimum"], previsions, p["seuil_total"],
                                   settings.seuil_validation_directeur, cible["libelle"])
        supplement = ""
    else:
        res = dec.verdict_paiement(valeur, d["solde_total"], p["seuil_total"], previsions, p["seuil_total"],
                                   settings.seuil_validation_directeur, "la trésorerie totale")
        seuls = [x["libelle"] for x in comptes if dec.D(x["solde"]) - valeur >= dec.D(x["seuil_minimum"])]
        supplement = ("Comptes pouvant payer seuls : " + ", ".join(seuls) + "." if seuls
                      else "Aucun compte ne peut payer seul sans passer sous son seuil minimum : un transfert serait nécessaire.")
    return {"resultat": res, "supplement": supplement, "horizon_jours": horizon}


def calc_priorites(db, user) -> dict:
    _garde(user)
    d = ag._lire(db, user, "get_tableau_de_bord", {})
    seuil = sum((dec.D(x["seuil_minimum"]) for x in d["soldes_comptes"]), Decimal("0"))
    plan = dec.plan_priorites(toutes_les_factures(db, user, "CREANCE"), toutes_les_factures(db, user, "DETTE"),
                              d["solde_total"], seuil, date.today())
    return {"plan": plan}


def outil(db, user, nom: str, a: dict) -> dict:
    """Point d'entree des modeles d'IA (appele par agent._lire) : resultats compacts, chiffres exacts."""
    if nom == "analyser_variation":
        debut, fin = date.fromisoformat(a["debut"]), date.fromisoformat(a["fin"])
        cmp = (date.fromisoformat(a["debut_comparaison"]), date.fromisoformat(a["fin_comparaison"])) \
            if a.get("debut_comparaison") and a.get("fin_comparaison") else (None, None)
        r = calc_variation(db, user, debut, fin, *cmp)
        an = r["analyse"]
        return {"periode": {"debut": r["a"]["debut"], "fin": r["a"]["fin"]}, "periode_comparaison": {"debut": r["b"]["debut"], "fin": r["b"]["fin"]},
                "resultat_net": an["net_a"], "resultat_net_comparaison": an["net_b"], "variation": an["variation"],
                "facteurs": an["lignes"][:10], "residu_non_explique": an["residu"],
                "note": "Flux de trésorerie validés, pas un bénéfice comptable."}
    if nom == "verifier_paiement":
        r = calc_faisabilite(db, user, a["montant"], a.get("id_compte"))
        return {**r["resultat"], "informations": r["supplement"], "horizon_previsionnel_jours": r["horizon_jours"]}
    if nom == "plan_priorites":
        p = calc_priorites(db, user)["plan"]
        return {**p, "relances": p["relances"][:10], "dettes": p["dettes"][:10], "a_venir": p["a_venir"][:10]}
    raise ag.ErreurAgent(f"Outil inconnu : {nom}")


# ====================================================================== rendu texte (assistant integre)
def h_explication(c) -> str:
    try:
        debut, fin, lib = periode(c.n)
        r = calc_variation(c.db, c.user, debut, fin)
    except ag.ErreurAgent as e:
        return str(e)
    lien(c, "rapports", "Ouvrir les rapports")
    return dec.rendre_variation(lib, r["a"], "période précédente", r["b"], r["analyse"],
                                f"Évolution du résultat de trésorerie, {lib}, comparée à la période précédente de même durée :", source())


def h_comparaison(c) -> str:
    deux = deux_periodes(c.n)
    if deux is None:
        return h_explication(c)  # une seule periode citee : on la compare a la precedente
    (da, fa, la), (db_, fb, lb) = deux
    if da < db_:  # la periode la plus recente est toujours « A » : la variation se lit comme une progression
        (da, fa, la), (db_, fb, lb) = (db_, fb, lb), (da, fa, la)
    try:
        r = calc_variation(c.db, c.user, da, fa, db_, fb)
    except ag.ErreurAgent as e:
        return str(e)
    lien(c, "rapports", "Ouvrir les rapports")
    return dec.rendre_variation(la, r["a"], lb, r["b"], r["analyse"], f"Comparaison : {la} par rapport à {lb}.", source())


def _comptes_actifs(c) -> list:
    return list(c.db.scalars(select(CompteTresorerie).where(CompteTresorerie.actif.is_(True))))


def _compte_cite(c, comptes):
    for x in comptes:
        if norm(x.libelle_compte) in c.n:
            return x
    for mot, type_c in (("caisse", "CAISSE"), ("banque", "BANQUE"), ("mobile money", "MOBILE_MONEY")):
        candidats = [x for x in comptes if x.type_compte.value == type_c]
        if re.search(rf"\b{mot}\b", c.n) and len(candidats) == 1:
            return candidats[0]
    return None


def h_faisabilite(c) -> str:
    valeur = montant(retirer_echeance(c.n))
    if valeur is None:
        return "Quel montant souhaitez-vous payer ? Exemple : « Puis-je payer 3 000 000 Ar depuis la Caisse principale ? »"
    cible = _compte_cite(c, _comptes_actifs(c))
    try:
        r = calc_faisabilite(c.db, c.user, valeur, cible.id_compte if cible else None)
    except ag.ErreurAgent as e:
        return str(e)
    lien(c, "mouvements", "Saisir une opération")
    return dec.rendre_verdict(r["resultat"], r["supplement"], source())


def h_priorites(c) -> str:
    try:
        plan = calc_priorites(c.db, c.user)["plan"]
    except ag.ErreurAgent as e:
        return str(e)
    lien(c, "factures", "Ouvrir les créances")
    return dec.rendre_priorites(plan, source())


# ====================================================================== saisies (propositions a confirmer)
def _proposer(c, outil_nom: str, args: dict) -> str | None:
    from .. import assistant_integre as ai  # import tardif : assistant_integre importe ce module
    return ai._proposer(c, outil_nom, args)


def _resoudre(c, nature: str, obligatoire: bool = True):
    """(compte, categorie, mode, [manques]) a partir de la phrase. La categorie est deduite si une seule existe pour cette nature."""
    n = c.n
    comptes = _comptes_actifs(c)
    compte = _compte_cite(c, comptes)
    categories = [x for x in c.db.scalars(select(Categorie).where(Categorie.actif.is_(True))) if x.nature.value == nature]
    categorie = next((x for x in categories if norm(x.libelle_categorie) in n), None) or next(
        (x for x in categories if any(len(w) >= 5 and w in n for w in norm(x.libelle_categorie).split())), None)
    if not categorie and len(categories) == 1:
        categorie = categories[0]
    modes = list(c.db.scalars(select(ModePaiement)))
    compte, mode, possibles = completer_compte_mode(n, comptes, modes, compte, norm)
    manque = []
    if obligatoire and not compte:
        manque.append("le compte (" + ", ".join(x.libelle_compte for x in possibles) + ")" if possibles
                      else "un compte compatible avec ce mode de paiement (créez-le dans Argent, onglet Comptes)")
    if obligatoire and not categorie:
        manque.append("la catégorie (" + ", ".join(x.libelle_categorie for x in categories) + ")")
    return compte, categorie, mode, manque


def h_facture(c) -> str:
    """Creation d'une creance (client) ou d'une dette (fournisseur) : « Crée une créance de 2 000 000 Ar pour le client X, échéance 31/12/2026 »."""
    n = c.n
    creance, dette = bool(re.search(r"creance|client", n)), bool(re.search(r"dette|fournisseur", n))
    if creance == dette:
        return "Il me manque le type : s'agit-il d'une créance (client) ou d'une dette (fournisseur) ?"
    if creance and settings.creance_sur_commande:
        lien(c, "factures", "Ouvrir les créances")
        return "Une créance se crée à partir d'un bon de commande client : ouvrez Ventes, onglet Créances, puis « Créer depuis un bon de commande »."
    modele, colonne, mot = (Client, "nom_client", "client") if creance else (Fournisseur, "nom_fournisseur", "fournisseur")
    tiers = c.tiers(modele, colonne)
    manque = []
    categorie = None
    if dette and settings.dette_sur_commande:  # dette directe : hors achat, avec sa categorie
        possibles = [x for x in c.db.scalars(select(Categorie).where(Categorie.actif.is_(True)))
                     if x.nature.value == "DEPENSE" and not x.exige_bon_commande]
        categorie = next((x for x in possibles if norm(x.libelle_categorie) in n), possibles[0] if len(possibles) == 1 else None)
        if not categorie:
            manque.append("la catégorie de la dette, hors achat (" + ", ".join(x.libelle_categorie for x in possibles) + ")")
    if not tiers:
        manque.append(f"le {mot} (nom exact ; créez-le d'abord avec « Crée le {mot} … » s'il n'existe pas)")
    elif len(tiers) > 1:
        manque.append(f"le {mot} : plusieurs correspondent (" + ", ".join(getattr(t, colonne) for t in tiers) + ")")
    valeur = montant(retirer_echeance(n))
    if valeur is None:
        manque.append("le montant (exemple : 2 000 000 Ar)")
    echeance = date_echeance(n)
    if echeance is None:
        manque.append("la date d'échéance (exemple : 31/12/2026 ou « dans 30 jours »)")
    if manque:
        return "Il me manque : " + " ; ".join(manque) + "."
    aujourdhui = date.today() - timedelta(days=1) if re.search(r"\bhier\b", n) else date.today()
    t = tiers[0]
    erreur = _proposer(c, "proposer_creation_facture", {
        "type_facture": "CREANCE" if creance else "DETTE", "id_tiers": t.id_client if creance else t.id_fournisseur,
        "date_facture": aujourdhui.isoformat(), "date_echeance": echeance.isoformat(), "montant": float(valeur),
        "id_categorie": categorie.id_categorie if categorie else None})
    if erreur:
        return erreur
    return f"Je prépare {'une créance' if creance else 'une dette'} de {ar(valeur)} pour {getattr(t, colonne)}, échéance le {fr(echeance)}. Confirmez avec le bouton ci-dessous."


def h_paiement(c) -> str:
    """Reglement d'une facture : « Enregistre le paiement de la facture FAC-F-… sur Banque en Achats »."""
    n = c.n
    ouvertes = [f for f in toutes_les_factures(c.db, c.user) if f["reste"] > 0 and not f["annulee"]]
    trouvees = [f for f in ouvertes if norm(f["reference"]) in n]
    if not trouvees:  # pas de reference : un tiers cite avec une seule facture ouverte suffit
        noms = {norm(t.nom_client) for t in c.tiers(Client, "nom_client")} | {norm(t.nom_fournisseur) for t in c.tiers(Fournisseur, "nom_fournisseur")}
        trouvees = [f for f in ouvertes if norm(f["tiers_nom"]) in noms]
    if len(trouvees) != 1:
        pistes = "\n".join(f"- {f['reference']} : {f['tiers_nom']}, reste {ar(f['reste'])}" for f in ouvertes[:6])
        return "Il me manque : la facture concernée (indiquez sa référence)." + (f"\nFactures ouvertes :\n{pistes}" if pistes else "\nAucune facture ouverte.")
    f = trouvees[0]
    creance = getattr(f["type_facture"], "value", f["type_facture"]) == "CREANCE"
    sans_reference = n.replace(norm(f["reference"]), " ")
    valeur = montant(retirer_echeance(sans_reference))
    if valeur is None or re.search(r"\b(solde|totalite|integral\w*|en entier|tout)\b", sans_reference):
        valeur = Decimal(str(f["reste"]))
    if valeur > Decimal(str(f["reste"])):
        return f"Le montant dépasse le reste à payer de la facture {f['reference']} ({ar(f['reste'])})."
    compte, categorie, mode, manque = _resoudre(c, "RECETTE" if creance else "DEPENSE")
    if manque:
        return "Il me manque : " + " ; ".join(manque) + "."
    erreur = _proposer(c, "proposer_mouvement", {
        "type_mouvement": "ENCAISSEMENT" if creance else "DECAISSEMENT", "date_mouvement": date_saisie(sans_reference).isoformat(),
        "libelle": f"Paiement facture {f['reference']}", "montant": float(valeur), "id_compte": compte.id_compte,
        "id_categorie": categorie.id_categorie, "id_mode": mode.id_mode, "id_facture": f["id_facture"]})
    if erreur:
        return erreur
    return (f"Je prépare {'l’encaissement' if creance else 'le règlement'} de {ar(valeur)} pour la facture {f['reference']} ({f['tiers_nom']}). "
            "Il sera enregistré en attente de validation après votre confirmation.")


def h_prevision(c) -> str:
    """Prevision manuelle : « Prévois un décaissement de 3 000 000 Ar le 15/12/2026 en Loyer pour loyer bureau »."""
    n = c.n
    enc = bool(re.search(r"encaissement|recette|entree|vente|rentree", n))
    dep = bool(re.search(r"decaissement|depense|paiement|sortie|charge|achat", n))
    if enc == dep:
        return "S'agit-il d'une recette ou d'une dépense prévue ?"
    manque = []
    valeur = montant(retirer_echeance(n))
    if valeur is None:
        manque.append("le montant (exemple : 3 000 000 Ar)")
    prevue = date_echeance(n)
    if prevue is None:
        manque.append("la date prévue (exemple : 15/12/2026 ou « dans 30 jours »)")
    if manque:
        return "Il me manque : " + " ; ".join(manque) + "."
    compte, categorie, _, _ = _resoudre(c, "RECETTE" if enc else "DEPENSE", obligatoire=False)
    pour = re.search(r"(?i)\bpour\s+(.+?)[.!?]*$", c.texte)
    libelle = (pour.group(1).strip() if pour else f"{'Encaissement' if enc else 'Décaissement'} prévu via l'assistant")[:200]
    args = {"type_prevision": "ENCAISSEMENT" if enc else "DECAISSEMENT", "date_prevue": prevue.isoformat(), "montant": float(valeur), "libelle": libelle}
    if compte:
        args["id_compte"] = compte.id_compte
    if categorie:
        args["id_categorie"] = categorie.id_categorie
    erreur = _proposer(c, "proposer_creation_prevision", args)
    if erreur:
        return erreur
    return f"Je prépare une prévision {'d’encaissement' if enc else 'de décaissement'} de {ar(valeur)} le {fr(prevue)}. Confirmez avec le bouton ci-dessous."


def router_creation(c) -> str:
    """Oriente une demande de saisie vers le bon traitement (prevision, reglement de facture, creance/dette, client, operation)."""
    from .. import assistant_integre as ai
    n = c.n
    if re.search(r"^(\w+\s+)?(prevois|planifie|programme)\b", n):
        return h_prevision(c)
    reste = n  # un nom de categorie (« en Achats ») ne fait pas d'une facture ou de son reglement une nouvelle operation
    for categorie in c.db.scalars(select(Categorie).where(Categorie.actif.is_(True))):
        reste = reste.replace(norm(categorie.libelle_categorie), " ")
    operation = re.search(r"depense|recette|vente|achat|decaissement|encaissement", reste)
    if re.search(r"\bfac (c|f)\b|\bfacture\b", n) and re.search(r"paiement|paye|payer|payez|regle|reglez|reglement|encaisse", n):
        cite_reference = any(m.group().startswith("fac") for m in REFERENCE.finditer(n))
        if cite_reference or not operation:
            return h_paiement(c)
    if re.search(r"creance|dette|facture", n) and not operation:
        return h_facture(c)
    return ai.h_creation(c)
