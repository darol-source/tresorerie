"""Logique de decision de l'assistant : expliquer une variation, verdict de paiement, priorites.

Module PUR (bibliotheque standard + langage.py) : tout est en Decimal, deterministe et verifiable, sans base de donnees ni IA.
Chaque resultat expose ses calculs (valeurs, seuils, regles appliquees) pour que l'utilisateur puisse les controler."""
from datetime import date
from decimal import Decimal

from .langage import ar, fr, pluriel

ZERO = Decimal("0")
JOURS_A_VENIR = 7


def D(v) -> Decimal:
    return Decimal(str(v if v is not None else 0))


# ---------------------------------------------------------------- 1. expliquer / comparer
def contributions(ra: dict, rb: dict) -> dict:
    """Decompose la difference de resultat net (recettes - depenses) entre deux periodes, categorie par categorie.

    Invariant : somme des contributions == net(A) - net(B)  (le `residu` doit valoir 0). Une hausse de recettes contribue
    positivement, une hausse de depenses negativement."""
    def par_categorie(r, cle):
        return {x["categorie"]: D(x["montant"]) for x in r[cle]}

    rec_a, rec_b = par_categorie(ra, "recettes_par_categorie"), par_categorie(rb, "recettes_par_categorie")
    dep_a, dep_b = par_categorie(ra, "depenses_par_categorie"), par_categorie(rb, "depenses_par_categorie")
    lignes = []
    for cat in set(rec_a) | set(rec_b):
        avant, apres = rec_b.get(cat, ZERO), rec_a.get(cat, ZERO)
        lignes.append({"categorie": cat, "sens": "recette", "avant": avant, "apres": apres, "contribution": apres - avant})
    for cat in set(dep_a) | set(dep_b):
        avant, apres = dep_b.get(cat, ZERO), dep_a.get(cat, ZERO)
        lignes.append({"categorie": cat, "sens": "depense", "avant": avant, "apres": apres, "contribution": -(apres - avant)})
    lignes.sort(key=lambda x: (-abs(x["contribution"]), x["categorie"], x["sens"]))
    net_a = D(ra["total_recettes"]) - D(ra["total_depenses"])
    net_b = D(rb["total_recettes"]) - D(rb["total_depenses"])
    variation = net_a - net_b
    return {"net_a": net_a, "net_b": net_b, "variation": variation, "lignes": lignes,
            "residu": variation - sum((x["contribution"] for x in lignes), ZERO)}


def rendre_variation(lib_a: str, ra: dict, lib_b: str, rb: dict, res: dict, titre: str, source: str) -> str:
    def ligne(lib, r):
        return (f"- {lib} (du {fr(r['debut'])} au {fr(r['fin'])}) : recettes {ar(r['total_recettes'])}, "
                f"dépenses {ar(r['total_depenses'])}, résultat net {ar(D(r['total_recettes']) - D(r['total_depenses']))}")

    v = res["variation"]
    sens = "n'a pas varié" if v == 0 else f"{'progresse' if v > 0 else 'recule'} de {ar(abs(v))}"
    sorties = [titre, ligne(lib_a, ra), ligne(lib_b, rb), f"Le résultat net {sens}."]
    facteurs = [x for x in res["lignes"] if abs(x["contribution"]) >= 1][:4]
    if facteurs:
        sorties.append("Principaux facteurs :")
        for x in facteurs:
            mot = "Recettes" if x["sens"] == "recette" else "Dépenses"
            sorties.append(f"- {x['categorie']} ({mot.lower()}) : {ar(x['avant'])} → {ar(x['apres'])}, "
                           f"{'+' if x['contribution'] > 0 else '−'}{ar(abs(x['contribution']))} sur le résultat")
    ext = D(ra.get("transferts_externes_nets"))
    if ext != 0:
        sorties.append(f"Transferts vers/depuis un compte hors périmètre sur la période : {ar(ext)} (non inclus dans le résultat net).")
    if abs(res["residu"]) >= 1:
        sorties.append(f"Écart non expliqué par les catégories : {ar(res['residu'])}.")
    sorties.append("Il s'agit de flux de trésorerie validés, pas d'un bénéfice comptable.")
    sorties.append(source)
    return "\n".join(sorties)


# ---------------------------------------------------------------- 2. puis-je payer ?
def verdict_paiement(montant, solde, seuil, soldes_previsionnels, seuil_total, seuil_validation, libelle: str) -> dict:
    """Verdict deterministe pour un paiement.

    Regles, dans cet ordre :
      1. solde insuffisant                                    -> NON  (l'application refuserait la validation)
      2. solde apres paiement < seuil minimum du compte        -> ATTENTION
      3. solde previsionnel le plus bas (apres paiement) < 0   -> ATTENTION   ; < seuil total -> ATTENTION
      4. montant > seuil de validation                         -> information : validation par la direction
    soldes_previsionnels : [(periode, solde_previsionnel_cumule)] ; le paiement est deduit de chacun."""
    montant, solde, seuil = D(montant), D(solde), D(seuil)
    raisons, niveau = [], 0
    apres = solde - montant
    if montant > solde:
        niveau = 2
        raisons.append(f"Solde insuffisant sur {libelle} : {ar(solde)} disponibles pour {ar(montant)}.")
    elif apres < seuil:
        niveau = 1
        raisons.append(f"Après ce paiement il resterait {ar(apres)} sur {libelle}, sous le seuil minimum de {ar(seuil)}.")
    else:
        raisons.append(f"Après ce paiement il resterait {ar(apres)} sur {libelle} (seuil minimum : {ar(seuil)}).")

    if soldes_previsionnels:
        periode, bas = min(soldes_previsionnels, key=lambda x: D(x[1]))
        bas_apres = D(bas) - montant
        if bas_apres < 0:
            niveau = max(niveau, 1)
            raisons.append(f"Prévision : le solde le plus bas serait de {ar(bas_apres)} ({periode}) si vous payez maintenant : trésorerie négative.")
        elif bas_apres < D(seuil_total):
            niveau = max(niveau, 1)
            raisons.append(f"Prévision : le solde le plus bas serait de {ar(bas_apres)} ({periode}), sous le seuil minimum total de {ar(seuil_total)}.")
        else:
            raisons.append(f"Prévision : le solde le plus bas resterait à {ar(bas_apres)} ({periode}), au-dessus du seuil minimum.")
    else:
        raisons.append("Aucune échéance ni prévision à venir : seule la situation actuelle est évaluée.")

    if montant > D(seuil_validation):
        raisons.append(f"Ce montant dépasse {ar(seuil_validation)} : gros montant à faire valider par la direction (comme toute opération, par le Directeur général).")
    return {"verdict": ("OUI", "ATTENTION", "NON")[niveau], "raisons": raisons, "solde_apres": apres, "montant": montant}


def rendre_verdict(res: dict, supplement: str, source: str) -> str:
    titre = {"OUI": "Oui, c'est possible", "ATTENTION": "Possible, mais avec réserve", "NON": "Non, pas en l'état"}[res["verdict"]]
    lignes = [f"{titre} pour {ar(res['montant'])}."] + [f"- {r}" for r in res["raisons"]]
    if supplement:
        lignes.append(supplement)
    lignes.append("Ce verdict applique des règles chiffrées sur vos données ; il ne remplace pas votre jugement.")
    lignes.append(source)
    return "\n".join(lignes)


# ---------------------------------------------------------------- 3. priorites
def plan_priorites(creances: list[dict], dettes: list[dict], solde, seuil, aujourdhui: date) -> dict:
    """Relances classees par retard puis montant ; dettes a payer par priorite tant que le solde reste au-dessus du seuil.

    Priorite des dettes : en retard d'abord (le plus ancien en tete), puis echeance la plus proche, puis plus petit montant.
    Capacite = max(solde total - seuil minimum total, 0) ; chaque dette payable la consomme."""
    def ouvertes(lst):
        return [f for f in lst if D(f["reste"]) > 0 and not f.get("annulee")]

    cr, de = ouvertes(creances), ouvertes(dettes)
    relances = sorted((f for f in cr if f["en_retard"]), key=lambda f: (-int(f["jours_retard"]), -D(f["reste"]), f["reference"]))
    a_venir = [f for f in cr if not f["en_retard"] and 0 <= (date.fromisoformat(str(f["date_echeance"])[:10]) - aujourdhui).days <= JOURS_A_VENIR]
    ordre = sorted(de, key=lambda f: (0 if f["en_retard"] else 1, -int(f["jours_retard"]) if f["en_retard"] else 0,
                                      str(f["date_echeance"]), D(f["reste"]), f["reference"]))
    capacite = max(D(solde) - D(seuil), ZERO)
    depart, plan = capacite, []
    for f in ordre:
        reste = D(f["reste"])
        if reste <= capacite:
            capacite -= reste
            plan.append({**f, "statut": "PAYABLE", "manque": ZERO})
        else:
            plan.append({**f, "statut": "A_DIFFERER", "manque": reste - capacite})
    return {"capacite_depart": depart, "capacite_restante": capacite, "relances": relances,
            "total_relances": sum((D(f["reste"]) for f in relances), ZERO), "a_venir": a_venir,
            "total_a_venir": sum((D(f["reste"]) for f in a_venir), ZERO), "dettes": plan}


def rendre_priorites(res: dict, source: str, max_lignes: int = 5) -> str:
    sorties = []
    if res["relances"]:
        sorties.append(f"1. Relancer {pluriel(len(res['relances']), 'créance')} en retard : {ar(res['total_relances'])} à encaisser.")
        for f in res["relances"][:max_lignes]:
            sorties.append(f"- {f['tiers_nom']} : {f['reference']}, reste {ar(f['reste'])}, {f['jours_retard']} j de retard")
        if len(res["relances"]) > max_lignes:
            sorties.append(f"... et {len(res['relances']) - max_lignes} autre(s).")
    else:
        sorties.append("1. Aucune créance en retard.")
    if res["a_venir"]:
        sorties.append(f"À encaisser sous {JOURS_A_VENIR} jours : {ar(res['total_a_venir'])} ({pluriel(len(res['a_venir']), 'facture')}).")
    if res["dettes"]:
        sorties.append(f"2. Dettes fournisseurs, par priorité (marge de paiement : {ar(res['capacite_depart'])} au-dessus du seuil minimum) :")
        for f in res["dettes"][:max_lignes]:
            retard = f", {f['jours_retard']} j de retard" if f["en_retard"] else ""
            etat = "à payer maintenant" if f["statut"] == "PAYABLE" else f"à différer (il manque {ar(f['manque'])})"
            sorties.append(f"- {f['tiers_nom']} : {f['reference']}, {ar(f['reste'])}, échéance {fr(f['date_echeance'])}{retard} : {etat}")
        if len(res["dettes"]) > max_lignes:
            sorties.append(f"... et {len(res['dettes']) - max_lignes} autre(s).")
    else:
        sorties.append("2. Aucune dette fournisseur ouverte.")
    sorties.append("La marge est calculée sur le solde total, hors encaissements attendus. Les paiements restent à saisir et à valider par vos responsables.")
    sorties.append(source)
    return "\n".join(sorties)
