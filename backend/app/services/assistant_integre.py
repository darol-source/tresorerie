"""Assistant intégré : comprend des questions en français par règles (aucun modèle d'IA) et répond avec les vraies données.

Gratuit, instantané, hors ligne, sans « hallucination » : il ne dit que ce que l'application sait. En contrepartie, il ne comprend que
les formulations prévues. Les créations passent, comme pour les autres fournisseurs, par une proposition à confirmer.
"""
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from datetime import datetime
from enum import Enum

from fastapi import HTTPException
from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Categorie, Client, CompteTresorerie, Fournisseur, ModePaiement, Utilisateur
from .modes import completer_compte_mode
from ..routers import rapprochements as r_rap
from ..schemas import RapprochementOut
from . import agent as ag
from .assistant import conseil, guide
from .assistant.langage import (CREATION, INTENTIONS, fusionner_creation, MOIS, MOIS_LIB, a_une_periode, ar, fr, intention, montant, norm,  # noqa: F401
                                periode, pluriel)
from .assistant.langage import date_saisie as _date_saisie  # noqa: F401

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
            "- Conseil (rôles de direction, finance, comptabilité) : « Pourquoi ma trésorerie a baissé ce mois ? », « Compare octobre et novembre », « Puis-je payer 3 000 000 Ar à Rakoto ? », « Quelles sont mes priorités ? »\n"
            "- Autres données : « Mes derniers transferts », « Bons de commande ouverts », « Quelles prévisions sont saisies ? », « Jusqu'à quand est-ce clôturé ? », « Mes notifications », « Liste des clients », « Rappels envoyés », « Qui a validé aujourd'hui ? »\n"
            "- Mode d'emploi : « Comment faire un transfert ? », « Qui peut valider ? », « À quoi sert la clôture ? »\n"
            "- Saisie : « Crée le client Société Rakoto », « Enregistre une recette de 50 000 Ar en Ventes sur Caisse principale pour vente comptoir », « Crée une dette de 2 000 000 Ar pour le fournisseur X en Transport, échéance 31/12/2026 », « Enregistre le paiement de la facture FAC-… sur Banque en Achats », « Prévois un encaissement de 3 000 000 Ar le 15/12/2026 »\n"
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
    liste = [f for f in plat(conseil.toutes_les_factures(c.db, c.user, type_facture)) if f["reste"] > 0 and not f["annulee"]]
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
        return "Aucun budget actif. Vous pouvez en créer dans le menu Planification, onglet Budgets."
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
            + "\nSeul le directeur général peut les valider, dans le menu À traiter.")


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


# ---------------------------------------------------------------- autres données de l'application
def _liste(titre: str, lignes: list[str], vide: str, limite: int = 8) -> str:
    if not lignes:
        return vide
    return titre + "\n" + "\n".join(f"- {x}" for x in lignes[:limite]) + (f"\n... et {len(lignes) - limite} autre(s)." if len(lignes) > limite else "")


def h_transferts(c: Ctx) -> str:
    kw = {}
    if a_une_periode(c.n):
        debut, fin, _ = periode(c.n)
        kw = {"date_debut": debut.isoformat(), "date_fin": fin.isoformat()}
    t = c.lire("lister_transferts", **kw)
    return _liste("Derniers transferts :", [f"{fr(x['date_transfert'])} : {ar(x['montant'])} de {x['source_libelle']} vers {x['destination_libelle']}"
                                            + (" (annulé)" if x["statut"] == "ANNULE" else "") for x in t], "Aucun transfert sur la période.")


def h_commandes(c: Ctx) -> str:
    sens = "CLIENT" if re.search(r"clients?", c.n) else "FOURNISSEUR" if re.search(r"fournisseurs?", c.n) else None
    type_c = "DEVIS" if "devis" in c.n else "BON_COMMANDE" if re.search(r"bons?", c.n) else None
    if sens == "FOURNISSEUR":
        conseil.lien(c, "commandes-achats", "Ouvrir les commandes fournisseurs")
    liste = [x for x in c.lire("lister_commandes", sens=sens, type_commande=type_c, statut="OUVERTE") if x["reste_a_facturer"] > 0]
    total = sum(x["reste_a_facturer"] for x in liste)
    return _liste(f"{pluriel(len(liste), 'commande')} à facturer ou à régler, pour {ar(total)} :",
                  [f"{x['numero_document'] or x['reference']} ({'devis' if x['type_commande'] == 'DEVIS' else 'bon'} {x['sens'].lower()}) : {x['tiers_nom']}, "
                   f"{ar(x['reste_a_facturer'])}, paiement prévu le {fr(x['date_paiement_prevue'])}"
                   + (" (règlement à valider)" if x["recette_enregistree"] else "") for x in liste], "Aucune commande en attente.")


def h_liste_previsions(c: Ctx) -> str:
    d = c.lire("lister_previsions")
    if re.search(r"recurren", c.n):
        return _liste("Prévisions récurrentes actives :", [f"{x['libelle']} : {ar(x['montant'])}, prochaine date {fr(x['prochaine_date']) if x['prochaine_date'] else 'aucune'}"
                                                           for x in d["recurrentes"] if x["actif"]], "Aucune prévision récurrente active.")
    prevues = [x for x in d["previsions"] if x["statut"] == "PREVU"]
    retard = bool(re.search(r"retard|depasse|echu", c.n))
    if retard:
        prevues = [x for x in prevues if x["date_prevue"] < date.today().isoformat()]
    return _liste("Prévisions en retard :" if retard else "Prochaines prévisions en attente :",
                  [f"{fr(x['date_prevue'])} : {'encaissement' if x['type_prevision'] == 'ENCAISSEMENT' else 'décaissement'} de {ar(x['montant'])}, {x['libelle']}" for x in prevues],
                  "Aucune prévision en retard." if retard else "Aucune prévision en attente.")


def h_clotures(c: Ctx) -> str:
    d = c.lire("etat_clotures")
    if not d["verrou"]:
        return "Aucune période n'est clôturée."
    derniere = next(x for x in d["clotures"] if x["actif"])
    return f"La période est clôturée jusqu'au {fr(d['verrou'])} (par {derniere['utilisateur_nom']}). Aucune opération datée jusque-là ne peut être créée, validée ou annulée."


def h_rappels(c: Ctx) -> str:
    d = c.lire("rappels_clients")
    etat = "L'envoi d'e-mails n'est pas configuré." if not d["envoi_configure"] else \
        f"Envoi automatique {'activé' if d['automatique'] else 'désactivé'}{', mode test actif' if d['mode_test'] else ''}."
    return etat + "\n" + _liste("Derniers rappels :", [f"{fr(str(x['date'])[:10])} : {x['client']}, {x['facture']} ({'envoyé' if x['statut'] == 'ENVOYE' else 'échec'})"
                                                        for x in d["derniers_envois"]], "Aucun rappel envoyé.")


def h_journal(c: Ctx) -> str:
    kw = {}
    if a_une_periode(c.n):
        debut, fin, _ = periode(c.n)
        kw = {"date_debut": debut.isoformat(), "date_fin": fin.isoformat()}
    reference = re.search(r"(?i)\b(?:FAC-[CF]|REC|DEP|TRF|CMD)-\d{8}-[0-9A-F]{6}\b", c.texte)
    if reference:
        kw["recherche"] = reference.group().upper()
    lignes = c.lire("journal_activite", **kw)
    return _liste("Activité récente (les plus récentes d'abord) :", [f"{fr(str(x['date'])[:10])} {str(x['date'])[11:16]}, {x['utilisateur']} : {x['description']}" for x in lignes],
                  "Aucun événement trouvé.")


def h_notifications(c: Ctx) -> str:
    n = c.lire("lister_notifications", non_lues=True)
    return _liste(f"{pluriel(len(n), 'notification')} non lue(s) :", [x["message"] for x in n], "Aucune notification non lue.")


def h_tiers(c: Ctx) -> str:
    fournisseurs = bool(re.search(r"fournisseur", c.n))
    modele, colonne, mot = (Fournisseur, "nom_fournisseur", "fournisseur") if fournisseurs else (Client, "nom_client", "client")
    if fournisseurs:
        conseil.lien(c, "tiers-achats", "Ouvrir les fournisseurs")
    noms = [getattr(t, colonne) for t in c.db.scalars(select(modele).where(modele.actif.is_(True)).order_by(getattr(modele, colonne)))]
    return _liste(f"{pluriel(len(noms), mot)} actif(s) (coordonnées dans {'Achats, Fournisseurs' if fournisseurs else 'Ventes, Clients'}) :", noms, f"Aucun {mot} actif.", 15)


def h_action(c: Ctx, sujets: list[str]) -> str:
    return "Je ne fais pas cette action moi-même. Voici comment procéder.\n" + h_guide(c, sujets)


def h_guide(c: Ctx, sujets: list[str]) -> str:
    s = guide.SUJETS[sujets[0]]
    if s["page"]:
        conseil.lien(c, s["page"], f"Ouvrir : {s['titre']}")
    voisins = [guide.SUJETS[x]["titre"] for x in sujets[1:3]]
    return f"{s['titre']}\n{s['texte']}" + (f"\nVoir aussi : {' ; '.join(voisins)}." if voisins else "")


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
    modes = list(c.db.scalars(select(ModePaiement)))
    compte, mode, possibles = completer_compte_mode(n, comptes, modes, compte, norm)
    if not compte:
        manque.append("le compte (" + ", ".join(x.libelle_compte for x in possibles) + ")" if possibles
                      else "un compte compatible avec ce mode de paiement (créez-le dans Argent, onglet Comptes)")

    categories = [x for x in c.db.scalars(select(Categorie).where(Categorie.actif.is_(True))) if x.nature.value == nature]
    categorie = next((x for x in categories if norm(x.libelle_categorie) in n), None) or next(
        (x for x in categories if any(len(w) >= 5 and w in n for w in norm(x.libelle_categorie).split())), None)
    if not categorie:
        manque.append("la catégorie (" + ", ".join(x.libelle_categorie for x in categories) + ")")

    if manque:
        return "Il me manque : " + " ; ".join(manque) + ".\nExemple : « Enregistre une " + ("recette" if recette else "dépense") + " de 50 000 Ar en " + (categories[0].libelle_categorie if categories else "Ventes") + " sur " + (comptes[0].libelle_compte if comptes else "Caisse principale") + " pour vente comptoir »."

    if not mode:
        return "Aucun mode de paiement n'est configuré."
    pour = re.search(r"(?i)\bpour\s+(.+?)[.!?]*$", texte)
    libelle = (pour.group(1).strip() if pour else f"{'Recette' if recette else 'Dépense'} saisie via l'assistant")[:200]
    ref_paiement = re.search(r"(?i)\bref(?:[ée]rence)?\s*[:#]?\s*([A-Za-z0-9][A-Za-z0-9._/-]{3,})", texte)
    erreur = _proposer(c, "proposer_mouvement", {"type_mouvement": type_mv, "date_mouvement": _date_saisie(n).isoformat(), "libelle": libelle,
                                                 "montant": float(valeur), "id_compte": compte.id_compte, "id_categorie": categorie.id_categorie, "id_mode": mode.id_mode,
                                                 "reference_paiement": ref_paiement.group(1) if ref_paiement else None})
    return erreur or "Je prépare cette opération. Elle sera enregistrée en attente de validation après votre confirmation."


HANDLERS = {"explication": conseil.h_explication, "comparaison": conseil.h_comparaison, "faisabilite": conseil.h_faisabilite,
            "priorites": conseil.h_priorites, "aide": h_aide, "salut": h_salut, "solde": h_solde, "flux": h_flux, "categories": h_categories, "creances": h_creances, "dettes": h_dettes,
            "budgets": h_budgets, "prevision": h_prevision, "alertes": h_alertes, "attente": h_attente, "dernieres": h_dernieres, "rapprochement": h_rapprochement,
            "transferts": h_transferts, "commandes": h_commandes, "liste_previsions": h_liste_previsions, "clotures": h_clotures, "rappels": h_rappels,
            "journal": h_journal, "notifications": h_notifications, "tiers": h_tiers}


# Écran proposé sous la réponse (bouton), par sujet. Les clés sont celles de PAGES dans frontend/src/App.jsx.
LIENS = {"solde": ("comptes", "Voir les comptes"), "flux": ("rapports", "Ouvrir les rapports"), "categories": ("rapports", "Ouvrir les rapports"),
         "creances": ("factures", "Ouvrir les créances"), "dettes": ("factures-achats", "Ouvrir les dettes"), "budgets": ("budgets", "Ouvrir les budgets"),
         "prevision": ("previsions", "Ouvrir les prévisions"), "alertes": ("notifications", "Voir les notifications"),
         "attente": ("validations", "Ouvrir les validations"), "dernieres": ("mouvements", "Voir les recettes et dépenses"),
         "rapprochement": ("rapprochement", "Ouvrir le rapprochement"), "transferts": ("transferts", "Ouvrir les transferts"),
         "commandes": ("commandes", "Ouvrir les commandes clients"), "liste_previsions": ("previsions", "Ouvrir les prévisions"),
         "clotures": ("clotures", "Ouvrir les clôtures"), "rappels": ("rappels", "Ouvrir les rappels"), "journal": ("journal", "Ouvrir le journal"),
         "notifications": ("notifications", "Voir les notifications"), "tiers": ("tiers", "Ouvrir les clients")}


def repondre(db: Session, user: Utilisateur, historique: list[dict]) -> tuple[str, list[dict]]:
    """Retourne (texte, propositions), comme les autres fournisseurs de l'assistant."""
    questions = [m["content"] for m in historique if m["role"] == "user"]
    texte = questions[-1] if questions else ""
    texte = fusionner_creation(historique) or texte  # réponse à « Il me manque… » : rattachée à la saisie d'origine
    c = Ctx(db, user, texte, norm(texte))
    try:
        # « Comment créer… ? » demande le mode d'emploi : à examiner avant les saisies et les chiffres
        if guide.QUESTION_USAGE.search(c.n):
            sujets = guide.chercher(c.n)
            if sujets:
                return h_guide(c, sujets), c.propositions
        saisie_ecran = CREATION.search(c.n) and guide.SAISIE_ECRAN.search(c.n)
        if saisie_ecran or guide.ACTION_HUMAINE.search(c.n):
            sujets = guide.chercher(c.n)
            if sujets:
                return h_action(c, sujets), c.propositions
        if CREATION.search(c.n):
            return conseil.router_creation(c), c.propositions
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
            sujets = guide.chercher(c.n)  # « les mensualités », « clôture » : le mode d'emploi plutôt qu'un aveu d'incompréhension
            if sujets:
                return h_guide(c, sujets), c.propositions
            return "Je n'ai pas compris votre question.\n\n" + h_aide(c), []
        reponse = HANDLERS[nom](c)
        if nom in LIENS and not db.info.get("assistant_liens"):
            conseil.lien(c, *LIENS[nom])
        return reponse, c.propositions
    except (ag.ErreurAgent, HTTPException, ValueError, KeyError, TypeError) as e:
        db.rollback()
        return f"Je n'ai pas pu récupérer ces informations ({str(getattr(e, 'detail', e))[:120]}).", []
