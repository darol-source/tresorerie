"""Assistant intégré : comprend des questions en français par règles (aucun modèle d'IA) et répond avec les vraies données.

Gratuit, instantané, hors ligne, sans « hallucination » : il ne dit que ce que l'application sait. En contrepartie, il ne comprend que
les formulations prévues. Les créations passent, comme pour les autres fournisseurs, par une proposition à confirmer.
"""
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from datetime import datetime
from enum import Enum

from fastapi import HTTPException
from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Categorie, Client, CompteTresorerie, Fournisseur, ModePaiement, Utilisateur
from ..routers import rapprochements as r_rap
from ..schemas import RapprochementOut
from . import agent as ag

MOIS = {"janvier": 1, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12}
MOIS_LIB = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]


def plat(o):
    """Données de l'application -> types simples (nombres, textes, dates ISO), quelle que soit leur origine."""
    if isinstance(o, BaseModel):
        return plat(o.model_dump())
    if isinstance(o, dict):
        return {k: plat(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [plat(v) for v in o]
    if isinstance(o, Decimal):
        return float(o)
    if isinstance(o, Enum):
        return o.value
    if isinstance(o, (date, datetime)):
        return o.isoformat()
    return o


# ---------------------------------------------------------------- outils de texte
def norm(texte: str) -> str:
    t = unicodedata.normalize("NFKD", texte.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"[’'`\-]", " ", t)
    t = re.sub(r"[^a-z0-9/%.,\s-]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def ar(v) -> str:
    return f"{float(v):,.0f}".replace(",", " ") + " Ar"


def fr(d) -> str:
    d = date.fromisoformat(str(d)[:10])
    return d.strftime("%d/%m/%Y")


def pluriel(n: int, mot: str) -> str:
    return f"{n} {mot}{'s' if n > 1 else ''}"


# ---------------------------------------------------------------- intentions
# (expression régulière sur le texte normalisé, poids). L'ordre sert à départager les égalités.
INTENTIONS = {
    "aide": [(r"\baide\b|que sais tu|que peux tu|sais tu faire|peux tu faire|fonctionnalite|comment (ca )?(marche|fonctionne)", 4)],
    "salut": [(r"^(bonjour|bonsoir|salut|hello|coucou|salama|salam)\b", 2)],
    "prevision": [(r"prevision|previsionnel|prevoir|projection|futur", 4),
                  (r"dans \d+ (jour|semaine|mois)|dans (un|une) (mois|semaine)|(mois|semaine) prochaine?|prochains? (jours|mois|semaines)", 5), (r"risque|manquer|a court", 1)],
    "attente": [(r"en attente|a valider|validation|brouillon|non valide", 4), (r"\bvalider\b", 2)],
    "rapprochement": [(r"rapprochement|ecarts?|releve|controle de caisse", 4)],
    "dernieres": [(r"derniere?s? (operation|transaction|mouvement|saisie|depense|recette)", 5), (r"(operation|transaction|mouvement)s? recente?s?", 5),
                  (r"historique des (operations|mouvements|transactions)", 4)],
    "budgets": [(r"budget", 4), (r"depasse|consomm|enveloppe", 2)],
    "creances": [(r"creance", 4), (r"me doit|me doivent|doit moi|impaye|recouvrement|a encaisser|a recevoir", 3), (r"factures? clients?", 3),
                 (r"clients?.*retard|retard.*clients?", 2), (r"client", 1), (r"retard", 1), (r"relance|rappel", 1)],
    "dettes": [(r"dette", 4), (r"dois je|je dois|nous devons|on doit|a payer|a regler", 3), (r"factures? fournisseurs?", 3), (r"fournisseur", 2), (r"retard", 1)],
    "categories": [(r"categorie", 4), (r"repartition|ventilation|poste|ou part|ou va|plus (grosse|gros|importante?)", 3)],
    "alertes": [(r"alerte|seuil|probleme|attention|urgent|anomalie|a surveiller|faible", 3)],
    "flux": [(r"recette|encaisse|entrees?", 2), (r"depense|decaisse|sorties?|charges?", 2), (r"bilan|resume|synthese|rapport|chiffre d affaires|\bca\b", 3), (r"variation|benefice|resultat", 2)],
    "solde": [(r"\bsolde\b", 3), (r"tresorerie", 2), (r"combien (j ai|ai je|il y a|me reste|reste)", 3), (r"disponible|en caisse|en banque|argent", 1), (r"\b(caisse|banque|mobile money)\b", 1)],
}


def intention(n: str, categories_citees: bool = False) -> tuple[str | None, int]:
    meilleur, score = None, 0
    for nom, regles in INTENTIONS.items():
        s = sum(p for rx, p in regles if re.search(rx, n))
        if nom == "categories" and categories_citees:
            s += 3
        if s > score:
            meilleur, score = nom, s
    return meilleur, score


# ---------------------------------------------------------------- périodes
def periode(n: str, t: date | None = None) -> tuple[date, date, str]:
    t = t or date.today()
    premier = lambda d: d.replace(day=1)
    fin_mois = lambda d: (d.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    if re.search(r"aujourd hui|ce jour", n):
        return t, t, "aujourd'hui"
    if re.search(r"\bhier\b", n):
        return t - timedelta(days=1), t - timedelta(days=1), "hier"
    if re.search(r"semaine (derniere|precedente|passee)", n):
        lundi = t - timedelta(days=t.weekday() + 7)
        return lundi, lundi + timedelta(days=6), "la semaine dernière"
    if re.search(r"cette semaine", n):
        return t - timedelta(days=t.weekday()), t, "cette semaine"
    if re.search(r"mois (dernier|precedent|passe)", n):
        fin = premier(t) - timedelta(days=1)
        return premier(fin), fin, "le mois dernier"
    if re.search(r"annee (derniere|precedente|passee)", n):
        return date(t.year - 1, 1, 1), date(t.year - 1, 12, 31), "l'année dernière"
    if re.search(r"cette annee|annee en cours|depuis janvier", n):
        return date(t.year, 1, 1), t, "cette année"
    if re.search(r"ce trimestre|trimestre en cours", n):
        return date(t.year, 3 * ((t.month - 1) // 3) + 1, 1), t, "ce trimestre"
    m = re.search(r"(\d+) derniers? jours|sur (\d+) jours|depuis (\d+) jours", n)
    if m:
        jours = int(next(g for g in m.groups() if g))
        return t - timedelta(days=jours), t, f"les {jours} derniers jours"
    if re.search(r"depuis le debut|depuis toujours|au total", n):
        return date(2000, 1, 1), t, "depuis le début"
    for nom, num in MOIS.items():
        if re.search(rf"\b{nom}\b", n):
            a = re.search(r"\b(20\d\d)\b", n)
            annee = int(a.group(1)) if a else (t.year if num <= t.month else t.year - 1)
            debut = date(annee, num, 1)
            return debut, min(fin_mois(debut), t) if (annee, num) == (t.year, t.month) else fin_mois(debut), f"{MOIS_LIB[num - 1]} {annee}"
    return premier(t), t, "ce mois-ci"


def a_une_periode(n: str) -> bool:
    return periode(n)[2] != "ce mois-ci" or bool(re.search(r"ce mois|mois en cours", n))


# ---------------------------------------------------------------- contexte
@dataclass
class Ctx:
    db: Session
    user: Utilisateur
    texte: str
    n: str
    propositions: list = field(default_factory=list)

    def lire(self, nom: str, **args):
        return plat(ag._lire(self.db, self.user, nom, {k: v for k, v in args.items() if v is not None}))

    def tiers(self, modele, colonne: str) -> list:
        return [t for t in self.db.scalars(select(modele).where(modele.actif.is_(True))) if len(norm(getattr(t, colonne))) >= 3 and re.search(rf"\b{re.escape(norm(getattr(t, colonne)))}\b", self.n)]


# ---------------------------------------------------------------- réponses de lecture
def h_aide(c: Ctx) -> str:
    return ("Voici ce que je sais faire :\n"
            "- Situation : « Quel est mon solde ? », « Combien j'ai en caisse ? »\n"
            "- Flux : « Mes dépenses du mois dernier », « Résume le mois »\n"
            "- Catégories : « Dépenses par catégorie », « Combien en transport ce mois-ci ? »\n"
            "- Créances et dettes : « Qui me doit de l'argent ? », « Factures clients en retard », « Que dois-je aux fournisseurs ? »\n"
            "- Budgets et prévisions : « Où en sont mes budgets ? », « Quel sera mon solde dans 30 jours ? »\n"
            "- Contrôle : « Y a-t-il des alertes ? », « Opérations en attente de validation », « Dernières opérations », « Écarts de rapprochement »\n"
            "- Saisie : « Crée le client Société Rakoto », « Enregistre une recette de 50 000 Ar en Ventes sur Caisse principale pour vente comptoir »\n"
            "Rien n'est enregistré sans votre confirmation.")


def h_salut(c: Ctx) -> str:
    return f"Bonjour {c.user.prenom}. Posez-moi une question sur votre trésorerie, vos créances et dettes, vos budgets ou vos prévisions. Écrivez « aide » pour voir des exemples."


def h_solde(c: Ctx) -> str:
    d = c.lire("get_tableau_de_bord")
    comptes = d["soldes_comptes"]
    cibles = [x for x in comptes if norm(x["libelle"]) in c.n or (re.search(r"\bcaisse\b", c.n) and x["type"] == "CAISSE" and "caisse" not in norm(x["libelle"]) and len([y for y in comptes if y["type"] == "CAISSE"]) == 1)
              or (re.search(r"\bbanque\b", c.n) and x["type"] == "BANQUE" and len([y for y in comptes if y["type"] == "BANQUE"]) == 1)]
    cibles = cibles or []
    lignes = []
    if cibles and len(cibles) < len(comptes):
        for x in cibles:
            lignes.append(f"{x['libelle']} : {ar(x['solde'])}" + (f" (sous le seuil minimum de {ar(x['seuil_minimum'])})" if x["solde_faible"] else ""))
        return "\n".join(lignes)
    lignes.append(f"Solde total de trésorerie : {ar(d['solde_total'])}.")
    for x in comptes:
        lignes.append(f"- {x['libelle']} : {ar(x['solde'])}" + (f" (sous le seuil minimum de {ar(x['seuil_minimum'])})" if x["solde_faible"] else ""))
    lignes.append(f"Ce mois-ci : recettes {ar(d['recettes_mois'])}, dépenses {ar(d['depenses_mois'])}.")
    if d["alertes"]:
        lignes.append("À surveiller : " + " ; ".join(d["alertes"]) + ".")
    return "\n".join(lignes)


def h_flux(c: Ctx) -> str:
    debut, fin, lib = periode(c.n)
    r = c.lire("rapport_periode", debut=debut.isoformat(), fin=fin.isoformat())
    evo = lambda v: f" ({float(v):+.1f} % par rapport à la période précédente)" if v is not None else ""
    return (f"Période : {lib}, du {fr(debut)} au {fr(fin)}.\n"
            f"- Recettes : {ar(r['total_recettes'])}{evo(r['variation_recettes_pct'])}\n"
            f"- Dépenses : {ar(r['total_depenses'])}{evo(r['variation_depenses_pct'])}\n"
            f"Variation de trésorerie : {ar(r['variation_tresorerie'])}. Solde de {ar(r['solde_initial'])} à {ar(r['solde_final'])}.")


def h_categories(c: Ctx) -> str:
    debut, fin, lib = periode(c.n)
    r = c.lire("rapport_periode", debut=debut.isoformat(), fin=fin.isoformat())
    recettes = bool(re.search(r"recette|encaisse|entree|vente", c.n)) and not re.search(r"depense|decaisse|sortie|charge", c.n)
    liste = r["recettes_par_categorie"] if recettes else r["depenses_par_categorie"]
    nom = "recettes" if recettes else "dépenses"
    cites = [x for x in liste if norm(x["categorie"]) in c.n]
    if cites:
        return "\n".join(f"{x['categorie']} : {ar(x['montant'])} de {nom} ({x['pourcentage']} % du total), {lib}." for x in cites)
    if not liste:
        return f"Aucune {nom[:-1]} validée sur la période ({lib})."
    total = sum(x["montant"] for x in liste)
    return f"Répartition des {nom}, {lib} (total {ar(total)}) :\n" + "\n".join(f"- {x['categorie']} : {ar(x['montant'])} ({x['pourcentage']} %)" for x in liste[:8])


def _factures(c: Ctx, type_facture: str) -> str:
    creance = type_facture == "CREANCE"
    mot = "Créances clients" if creance else "Dettes fournisseurs"
    liste = [f for f in c.lire("lister_factures", type_facture=type_facture) if f["reste"] > 0 and not f["annulee"]]
    syn = c.lire("synthese_creances_dettes")["creances" if creance else "dettes"]
    cites = c.tiers(Client, "nom_client") if creance else c.tiers(Fournisseur, "nom_fournisseur")
    if cites:
        noms = {norm(t.nom_client if creance else t.nom_fournisseur) for t in cites}
        liste = [f for f in liste if norm(f["tiers_nom"]) in noms]
    retard_seul = bool(re.search(r"retard|impaye|echu|depasse", c.n))
    if retard_seul:
        liste = [f for f in liste if f["en_retard"]]
    liste.sort(key=lambda f: (-f["jours_retard"], -f["reste"]))
    if not liste:
        return f"Aucune {'créance' if creance else 'dette'}{' en retard' if retard_seul else ' ouverte'}{' pour ce tiers' if cites else ''}."
    total = sum(f["reste"] for f in liste)
    entete = (f"{mot} : {ar(total)} {'à recevoir' if creance else 'à payer'} sur {pluriel(len(liste), 'facture')}"
              + (f" (taux de {'recouvrement' if creance else 'règlement'} global : {syn['taux']} %)" if syn["taux"] is not None and not cites and not retard_seul else "") + ".")
    lignes = [f"- {f['tiers_nom']} : {f['reference']}, reste {ar(f['reste'])}, échéance le {fr(f['date_echeance'])}"
              + (f" ({f['jours_retard']} j de retard)" if f["en_retard"] else "") for f in liste[:8]]
    if len(liste) > 8:
        lignes.append(f"... et {len(liste) - 8} autre(s).")
    suite = "\nPour relancer un client, utilisez le bouton « Rappel » sur la facture." if creance and any(f["en_retard"] for f in liste) else ""
    return entete + "\n" + "\n".join(lignes) + suite


def h_creances(c: Ctx) -> str:
    return _factures(c, "CREANCE")


def h_dettes(c: Ctx) -> str:
    return _factures(c, "DETTE")


def h_budgets(c: Ctx) -> str:
    b = c.lire("lister_budgets")
    if not b:
        return "Aucun budget actif. Vous pouvez en créer dans le menu Budgets."
    b.sort(key=lambda x: -(x["taux_consommation"] or 0))
    lignes = [f"- {x['categorie_libelle']} : {x['taux_consommation']} % consommé ({ar(x['depenses_reelles'])} sur {ar(x['montant_previsionnel'])})"
              + (f", dépassé de {ar(x['depassement'])}" if x["etat"] == "DEPASSE" else f", reste {ar(x['budget_restant'])}") for x in b]
    depasses = sum(1 for x in b if x["etat"] == "DEPASSE")
    return f"{pluriel(len(b), 'budget')} actif(s), {depasses} dépassé(s) :\n" + "\n".join(lignes)


def h_prevision(c: Ctx) -> str:
    t = date.today()
    m = re.search(r"dans (\d+) (jour|semaine|mois)", c.n)
    if m:
        jours = int(m.group(1)) * {"jour": 1, "semaine": 7, "mois": 30}[m.group(2)]
    elif re.search(r"mois prochain|prochain mois", c.n):
        jours = 30
    elif re.search(r"semaine prochaine|prochaine semaine", c.n):
        jours = 7
    else:
        jours = 30
    jours = max(1, min(jours, 365))
    p = c.lire("solde_previsionnel", jusqua=(t + timedelta(days=jours)).isoformat(), granularite="mois")
    lignes = [f"Prévision au {fr(p['jusqua'])} (dans {jours} jours) :",
              f"- Solde actuel : {ar(p['solde_actuel'])}",
              f"- Encaissements prévus : {ar(p['total_encaissements'])} (prévisions saisies et échéances de créances)",
              f"- Décaissements prévus : {ar(p['total_decaissements'])} (prévisions saisies et échéances de dettes)",
              f"Solde prévisionnel : {ar(p['solde_previsionnel'])}."]
    risques = [x for x in p["periodes"] if x["risque"]]
    if risques:
        lignes.append("Périodes à risque : " + " ; ".join(f"{x['periode']} ({'solde négatif' if x['risque'] == 'NEGATIF' else 'sous le seuil minimum'}, {ar(x['solde_previsionnel'])})" for x in risques) + ".")
    else:
        lignes.append("Aucune période à risque détectée.")
    return "\n".join(lignes)


def h_alertes(c: Ctx) -> str:
    d = c.lire("get_tableau_de_bord")
    syn = c.lire("synthese_creances_dettes")
    budgets = [b for b in c.lire("lister_budgets") if b["etat"] == "DEPASSE"]
    points = list(d["alertes"])
    if syn["creances"]["nombre_en_retard"]:
        points.append(f"{pluriel(syn['creances']['nombre_en_retard'], 'créance')} en retard pour {ar(syn['creances']['montant_en_retard'])}")
    if syn["dettes"]["nombre_en_retard"]:
        points.append(f"{pluriel(syn['dettes']['nombre_en_retard'], 'dette')} fournisseur en retard pour {ar(syn['dettes']['montant_en_retard'])}")
    points += [f"Budget « {b['categorie_libelle']} » dépassé de {ar(b['depassement'])}" for b in budgets]
    if not points:
        return "Aucune alerte : aucun solde sous le seuil, aucune facture en retard, aucun budget dépassé."
    return "Points d'attention :\n" + "\n".join(f"- {p}" for p in points)


def h_attente(c: Ctx) -> str:
    m = c.lire("lister_mouvements", statut="BROUILLON", limite=30)
    if not m:
        return "Aucune opération n'est en attente de validation."
    rec = sum(x["montant"] for x in m if x["type_mouvement"] == "ENCAISSEMENT")
    dep = sum(x["montant"] for x in m if x["type_mouvement"] == "DECAISSEMENT")
    lignes = [f"- {x['reference']} : {'recette' if x['type_mouvement'] == 'ENCAISSEMENT' else 'dépense'} de {ar(x['montant'])}, {x['libelle']} (saisi par {x['utilisateur_nom']})" for x in m[:8]]
    return (f"{pluriel(len(m), 'opération')} en attente : {ar(rec)} de recettes et {ar(dep)} de dépenses.\n" + "\n".join(lignes)
            + ("\nLes dépenses supérieures à 500 000 Ar doivent être validées par la direction. Allez dans le menu Validations." if dep else ""))


def h_dernieres(c: Ctx) -> str:
    kw = {}
    if re.search(r"depense", c.n) and not re.search(r"recette", c.n):
        kw["type_mouvement"] = "DECAISSEMENT"
    elif re.search(r"recette", c.n) and not re.search(r"depense", c.n):
        kw["type_mouvement"] = "ENCAISSEMENT"
    m = c.lire("lister_mouvements", limite=8, **kw)
    if not m:
        return "Aucune opération enregistrée."
    statuts = {"BROUILLON": "en attente", "VALIDE": "validée", "ANNULE": "annulée"}
    return "Dernières opérations :\n" + "\n".join(
        f"- {fr(x['date_mouvement'])} : {'recette' if x['type_mouvement'] == 'ENCAISSEMENT' else 'dépense'} de {ar(x['montant'])}, {x['libelle']} ({statuts[x['statut']]})" for x in m)


def h_rapprochement(c: Ctx) -> str:
    r = plat([RapprochementOut.model_validate(x) for x in r_rap.lister(id_compte=None, db=c.db, _=c.user)])
    if not r:
        return "Aucun rapprochement enregistré. Saisissez le solde réel d'une caisse ou d'un relevé dans le menu Rapprochement."
    ecarts = [x for x in r if x["anomalie"]]
    if not ecarts:
        return f"{pluriel(len(r), 'rapprochement')} enregistré(s), aucun écart."
    return f"{pluriel(len(ecarts), 'écart')} sur {len(r)} rapprochement(s) :\n" + "\n".join(
        f"- {x['compte_libelle']} au {fr(x['date_rapprochement'])} : écart de {ar(x['ecart'])} ({'validé' if x['statut'] == 'VALIDE' else 'en cours'})" for x in ecarts[:8])


# ---------------------------------------------------------------- créations (avec confirmation)
def _proposer(c: Ctx, outil: str, args: dict) -> str | None:
    """Prépare l'action comme le font les autres fournisseurs. Retourne un message d'erreur, ou None si la proposition est créée."""
    try:
        action, params, description = ag._preparer(c.db, c.user, outil, args)
    except ag.ErreurAgent as e:
        return str(e)
    except HTTPException as e:
        return str(e.detail)
    except (ValidationError, ValueError, KeyError, TypeError) as e:
        return f"Informations invalides : {str(e)[:200]}"
    c.propositions.append({"token": ag._signer(c.user, action, params), "action": action, "description": description})
    return None


def montant(n: str) -> Decimal | None:
    sans_dates = re.sub(r"\d{1,2}/\d{1,2}(/\d{2,4})?", " ", n)
    for m in re.finditer(r"(\d+(?:[ .]\d{3})*(?:[.,]\d+)?)\s*(millions?|mille|milliers?|k)?(?![a-z0-9])", sans_dates):
        brut = m.group(1).replace(" ", "")
        if re.fullmatch(r"\d{1,3}(\.\d{3})+", brut):
            brut = brut.replace(".", "")
        try:
            v = Decimal(brut.replace(",", "."))
        except InvalidOperation:
            continue
        unite = m.group(2) or ""
        v *= 1_000_000 if unite.startswith("million") else 1000 if unite else 1
        if v > 0:
            return v
    return None


def _date_saisie(n: str) -> date:
    m = re.search(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", n)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        except ValueError:
            pass
    return date.today() - timedelta(days=1) if re.search(r"\bhier\b", n) else date.today()


def h_creation(c: Ctx) -> str:
    n, texte = c.n, c.texte
    est_mouvement = re.search(r"recette|encaissement|vente|depense|decaissement|achat|paiement", n)
    m = re.search(r"(?i)\b(client|fournisseur)\b\s*(?:nomm[ée]e?|appel[ée]e?|:)?\s*[«\"]?\s*(.+?)\s*[»\"]?\s*[.!?]*$", texte)
    if not est_mouvement and m:
        genre, nom = m.group(1).lower(), re.sub(r"(?i)\s*(s'il (te|vous) pla[iî]t|stp|svp)\s*$", "", m.group(2)).strip(" .!?\"«»")
        if len(nom) < 2:
            return f"Quel est le nom du {genre} à créer ?"
        erreur = _proposer(c, "proposer_creation_client" if genre == "client" else "proposer_creation_fournisseur", {"nom": nom[:100]})
        return erreur or f"Je prépare la création du {genre} « {nom} ». Confirmez avec le bouton ci-dessous pour l'enregistrer."
    if re.search(r"creance|dette|facture", n):
        return "Pour créer une créance ou une dette, utilisez l'écran Créances et dettes : il faut le tiers, le montant et la date d'échéance."
    if not est_mouvement:
        return "Je peux créer un client, un fournisseur, une recette ou une dépense. Exemple : « Enregistre une dépense de 20 000 Ar en Transport sur Caisse principale pour taxi »."

    recette = bool(re.search(r"recette|encaissement|vente|encaisse|entree", n))
    depense = bool(re.search(r"depense|decaissement|achat|paiement|paye|sortie|charge", n))
    if recette == depense:
        return "S'agit-il d'une recette ou d'une dépense ?"
    type_mv, nature = ("ENCAISSEMENT", "RECETTE") if recette else ("DECAISSEMENT", "DEPENSE")
    manque = []
    valeur = montant(n)
    if valeur is None:
        manque.append("le montant (exemple : 50 000 Ar)")

    comptes = list(c.db.scalars(select(CompteTresorerie).where(CompteTresorerie.actif.is_(True))))
    compte = next((x for x in comptes if norm(x.libelle_compte) in n), None)
    if not compte:
        for mot, type_c in (("caisse", "CAISSE"), ("banque", "BANQUE"), ("mobile money", "MOBILE_MONEY")):
            candidats = [x for x in comptes if x.type_compte.value == type_c]
            if mot in n and len(candidats) == 1:
                compte = candidats[0]
    if not compte:
        manque.append("le compte (" + ", ".join(x.libelle_compte for x in comptes) + ")")

    categories = [x for x in c.db.scalars(select(Categorie).where(Categorie.actif.is_(True))) if x.nature.value == nature]
    categorie = next((x for x in categories if norm(x.libelle_categorie) in n), None) or next(
        (x for x in categories if any(len(w) >= 5 and w in n for w in norm(x.libelle_categorie).split())), None)
    if not categorie:
        manque.append("la catégorie (" + ", ".join(x.libelle_categorie for x in categories) + ")")

    if manque:
        return "Il me manque : " + " ; ".join(manque) + ".\nExemple : « Enregistre une " + ("recette" if recette else "dépense") + " de 50 000 Ar en " + (categories[0].libelle_categorie if categories else "Ventes") + " sur " + (comptes[0].libelle_compte if comptes else "Caisse principale") + " pour vente comptoir »."

    modes = list(c.db.scalars(select(ModePaiement)))
    mode = next((x for x in modes if norm(x.libelle_mode).replace("_", " ") in n or norm(x.libelle_mode)[:6] in n), None) or next((x for x in modes if x.libelle_mode == "ESPECES"), modes[0] if modes else None)
    if not mode:
        return "Aucun mode de paiement n'est configuré."
    pour = re.search(r"(?i)\bpour\s+(.+?)[.!?]*$", texte)
    libelle = (pour.group(1).strip() if pour else f"{'Recette' if recette else 'Dépense'} saisie via l'assistant")[:200]
    erreur = _proposer(c, "proposer_mouvement", {"type_mouvement": type_mv, "date_mouvement": _date_saisie(n).isoformat(), "libelle": libelle,
                                                 "montant": float(valeur), "id_compte": compte.id_compte, "id_categorie": categorie.id_categorie, "id_mode": mode.id_mode})
    return erreur or "Je prépare cette opération. Elle sera enregistrée en attente de validation après votre confirmation."


HANDLERS = {"aide": h_aide, "salut": h_salut, "solde": h_solde, "flux": h_flux, "categories": h_categories, "creances": h_creances, "dettes": h_dettes,
            "budgets": h_budgets, "prevision": h_prevision, "alertes": h_alertes, "attente": h_attente, "dernieres": h_dernieres, "rapprochement": h_rapprochement}
CREATION = re.compile(r"^(?:\w+\s+)?(cree|creer|creez|ajoute|ajouter|ajoutez|enregistre|enregistrer|enregistrez|saisis|saisir|inscris|nouveau|nouvelle)\b")


def repondre(db: Session, user: Utilisateur, historique: list[dict]) -> tuple[str, list[dict]]:
    """Retourne (texte, propositions), comme les autres fournisseurs de l'assistant."""
    questions = [m["content"] for m in historique if m["role"] == "user"]
    texte = questions[-1] if questions else ""
    c = Ctx(db, user, texte, norm(texte))
    try:
        if CREATION.search(c.n):
            return h_creation(c), c.propositions
        cats = [x for x in db.scalars(select(Categorie).where(Categorie.actif.is_(True))) if len(norm(x.libelle_categorie)) >= 4 and re.search(rf"\b{re.escape(norm(x.libelle_categorie))}\b", c.n)]
        nom, score = intention(c.n, categories_citees=bool(cats))
        if score < 2:
            for ancienne in reversed(questions[:-1]):  # « et le mois dernier ? » : on reprend le sujet précédent
                prec, sc = intention(norm(ancienne))
                if sc >= 2 and (a_une_periode(c.n) or c.n.startswith("et ")):
                    nom, score = prec, sc
                    break
        if score < 2:
            tiers_c, tiers_f = c.tiers(Client, "nom_client"), c.tiers(Fournisseur, "nom_fournisseur")
            nom = "creances" if tiers_c else "dettes" if tiers_f else None
        if not nom:
            return "Je n'ai pas compris votre question.\n\n" + h_aide(c), []
        return HANDLERS[nom](c), c.propositions
    except (ag.ErreurAgent, HTTPException, ValueError, KeyError, TypeError) as e:
        db.rollback()
        return f"Je n'ai pas pu récupérer ces informations ({str(getattr(e, 'detail', e))[:120]}).", []
