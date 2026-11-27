"""Assistant - logique pure (aucune base de donnees, aucun reseau, bibliotheque standard seulement).

Contient le jeu de questions de reference : chaque phrase doit etre classee dans la bonne intention. Ajouter ici toute formulation
qui a un jour ete mal comprise : c'est la protection contre les regressions du langage de l'assistant."""
import json
from datetime import date
from decimal import Decimal

from app.services.assistant import decisions as dec
from app.services.assistant import langage as lg
from app.services.assistant.reduction import MARQUE, reduire

T = date(2026, 11, 16)  # lundi : date fixe pour des tests reproductibles

QUESTIONS = [
    # --- existant (non-regression) ---
    ("Quel est mon solde ?", "solde"), ("Combien j'ai en caisse ?", "solde"), ("Quel est mon solde en banque ?", "solde"),
    ("Mes dépenses du mois dernier", "flux"), ("Résume le mois", "flux"), ("Quelles sont mes recettes cette semaine ?", "flux"),
    ("Dépenses par catégorie", "categories"), ("Répartition des dépenses", "categories"),
    ("Qui me doit de l'argent ?", "creances"), ("Factures clients en retard", "creances"), ("Quelles factures clients sont en retard ?", "creances"),
    ("Combien me doit Société Rakoto ?", "creances"),
    ("Que dois-je aux fournisseurs ?", "dettes"), ("Dois-je payer des fournisseurs en retard ?", "dettes"), ("Factures fournisseurs à régler", "dettes"),
    ("Où en sont mes budgets ?", "budgets"), ("Quel budget est dépassé ?", "budgets"),
    ("Quel sera mon solde dans 30 jours ?", "prevision"), ("Prévision de trésorerie pour le mois prochain", "prevision"),
    ("Y a-t-il des alertes ?", "alertes"), ("Y a-t-il des anomalies ?", "alertes"), ("Un compte est-il sous le seuil ?", "alertes"),
    ("Opérations en attente de validation", "attente"), ("Quels brouillons sont à valider ?", "attente"),
    ("Dernières opérations", "dernieres"), ("Quelles sont mes dernières dépenses ?", "dernieres"),
    ("Écarts de rapprochement", "rapprochement"), ("Y a-t-il des écarts sur le relevé ?", "rapprochement"),
    ("Aide", "aide"), ("Que sais-tu faire ?", "aide"), ("Bonjour", "salut"), ("Salama", "salut"),
    # --- nouveau : expliquer ---
    ("Pourquoi ma trésorerie a baissé ce mois ?", "explication"), ("Pourquoi mes dépenses ont augmenté ?", "explication"),
    ("Explique-moi la variation de ma trésorerie", "explication"), ("Qu'est-ce qui explique la baisse des recettes ?", "explication"),
    ("Pourquoi mes créances augmentent ?", "creances"),  # un sujet précis garde la priorité
    # --- nouveau : comparer ---
    ("Compare octobre et novembre", "comparaison"), ("Compare ce mois avec le mois dernier", "comparaison"),
    ("Mes recettes par rapport au mois dernier", "comparaison"), ("Différence entre cette année et l'année dernière", "comparaison"),
    # --- nouveau : puis-je payer ? ---
    ("Puis-je payer 3 000 000 Ar à Rakoto ?", "faisabilite"), ("Est-ce que je peux payer le loyer ?", "faisabilite"),
    ("Ai-je les moyens de régler 2 millions ?", "faisabilite"), ("Peut-on payer ce fournisseur demain ?", "faisabilite"),
    ("Ai-je assez pour payer les salaires ?", "faisabilite"),
    # --- nouveau : priorités ---
    ("Quelles sont mes priorités ?", "priorites"), ("Que dois-je faire aujourd'hui ?", "priorites"), ("Par quoi commencer ?", "priorites"),
    ("Un conseil pour ma trésorerie ?", "priorites"), ("Quel plan d'action cette semaine ?", "priorites"),
]
INCONNUES = ["Quelle est la capitale de la France ?", "Raconte-moi une blague", "azerty"]


def test_jeu_de_questions_de_reference():
    erreurs = []
    for question, attendu in QUESTIONS:
        obtenu, score = lg.intention(lg.norm(question))
        if obtenu != attendu:
            erreurs.append(f"{question!r} : attendu {attendu}, obtenu {obtenu} (score {score})")
    assert not erreurs, "\n" + "\n".join(erreurs)
    assert len(QUESTIONS) >= 50


def test_questions_hors_sujet_non_reconnues():
    for q in INCONNUES:
        assert lg.intention(lg.norm(q))[1] < 2, q


def test_verbes_de_saisie_detectes_sans_capturer_les_questions():
    for ok in ["Crée le client Rakoto", "Enregistre une dépense de 20 000 Ar", "Prévois un encaissement de 3 millions le 15/12/2026",
               "Paye la facture FAC-F-20261110-AB12", "Règle la facture FAC-F-20261110-AB12", "Planifie un paiement"]:
        assert lg.CREATION.search(lg.norm(ok)), ok
    for non in ["Quel est mon solde ?", "Puis-je payer 3 000 000 Ar ?", "Prévision pour le mois prochain", "Combien j'ai encaissé ?",
                "Pourquoi ma trésorerie a baissé ?"]:
        assert not lg.CREATION.search(lg.norm(non)), non


def test_periodes():
    assert lg.periode("le mois dernier", T)[:2] == (date(2026, 10, 1), date(2026, 10, 31))
    assert lg.periode("octobre", T)[:2] == (date(2026, 10, 1), date(2026, 10, 31))
    assert lg.periode("decembre", T)[:2] == (date(2025, 12, 1), date(2025, 12, 31))  # pas encore arrivé : année précédente
    assert lg.periode("novembre", T)[:2] == (date(2026, 11, 1), T)  # mois en cours : jusqu'à aujourd'hui
    assert lg.periode("ce mois", T)[:2] == (date(2026, 11, 1), T)


def test_deux_periodes():
    a, b = lg.deux_periodes(lg.norm("Compare octobre et novembre"), T)
    assert a[:2] == (date(2026, 10, 1), date(2026, 10, 31)) and b[:2] == (date(2026, 11, 1), T)
    a, b = lg.deux_periodes(lg.norm("Compare ce mois avec le mois dernier"), T)
    assert a[:2] == (date(2026, 11, 1), T) and b[:2] == (date(2026, 10, 1), date(2026, 10, 31))
    a, b = lg.deux_periodes(lg.norm("le mois dernier par rapport à ce mois"), T)  # l'ordre de la phrase est conservé
    assert a[:2] == (date(2026, 10, 1), date(2026, 10, 31))
    a, b = lg.deux_periodes(lg.norm("janvier 2025 et janvier 2026"), T)
    assert a[0] == date(2025, 1, 1) and b[0] == date(2026, 1, 1)
    assert lg.deux_periodes(lg.norm("mes dépenses"), T) is None
    assert lg.deux_periodes(lg.norm("compare avec le mois dernier"), T) is None  # une seule période : le traitement choisit l'autre


def test_montants():
    m = lambda s: lg.montant(lg.retirer_echeance(lg.norm(s)))
    assert m("dépense de 50 000 Ar") == 50000
    assert m("2 millions") == 2_000_000 and m("1,5 million") == 1_500_000 and m("20k") == 20000
    assert m("3 000 000 Ar le 15/12/2026") == 3_000_000
    assert m("2 000 000 Ar dans 30 jours") == 2_000_000
    assert m("échéance dans 30 jours pour 2 000 000 Ar") == 2_000_000  # « 30 jours » n'est pas un montant
    assert m("aucun chiffre ici") is None


def test_dates_d_echeance():
    d = lambda s: lg.date_echeance(lg.norm(s), T)
    assert d("échéance le 31/12/2026") == date(2026, 12, 31)
    assert d("dans 30 jours") == date(2026, 12, 16) and d("dans 2 mois") == date(2027, 1, 15) and d("dans 2 semaines") == date(2026, 11, 30)
    assert d("à 45 jours") == date(2026, 12, 31)
    assert d("fin du mois") == date(2026, 11, 30)
    assert d("le 15/01") == date(2027, 1, 15) and d("le 20/11") == date(2026, 11, 20)  # sans année : prochaine occurrence
    assert d("le 31/02/2026") is None and d("sans date") is None


def _h(*messages):
    return [{"role": "user" if i % 2 == 0 else "assistant", "content": c} for i, c in enumerate(messages)]


def test_reprise_d_une_saisie_sur_plusieurs_tours():
    manque = "Il me manque : le compte (Caisse principale) ; la catégorie (Transport).\nExemple : ..."
    fusion = lg.fusionner_creation(_h("Enregistre une dépense de 20 000 Ar pour taxi", manque, "en Transport sur Caisse principale"))
    assert fusion == "Enregistre une dépense de 20 000 Ar en Transport sur Caisse principale pour taxi"
    # deux tours de questions
    fusion = lg.fusionner_creation(_h("Enregistre une recette pour vente", "Il me manque : le montant", "50 000 Ar",
                                      "Il me manque : le compte", "sur Caisse principale en Ventes"))
    assert fusion == "Enregistre une recette 50 000 Ar sur Caisse principale en Ventes pour vente"
    # recette ou dépense ?
    assert lg.fusionner_creation(_h("Enregistre 20 000 Ar sur Caisse principale", "S'agit-il d'une recette ou d'une dépense ?", "une dépense")) \
        == "Enregistre 20 000 Ar sur Caisse principale une dépense"
    # une reponse contenant « dans 30 jours » reste une reponse (et non une question de prevision)
    assert lg.fusionner_creation(_h("Crée une dette pour le fournisseur Rakoto", "Il me manque : le montant ; la date d'échéance.",
                                    "800 000 Ar dans 30 jours")) == "Crée une dette 800 000 Ar dans 30 jours pour le fournisseur Rakoto"
    # une nouvelle demande n'est jamais fusionnée, avec ou sans point d'interrogation
    for nouvelle in ("quel est mon solde", "Combien j'ai en caisse", "puis-je payer 1 000 Ar", "Compare octobre et novembre", "Pourquoi ma trésorerie a baissé"):
        assert lg.fusionner_creation(_h("Enregistre une dépense", manque, nouvelle)) is None, nouvelle
    assert lg.fusionner_creation(_h("Enregistre une dépense", manque, "Quel est mon solde ?")) is None
    assert lg.fusionner_creation(_h("Enregistre une dépense", manque, "Crée le client Rakoto")) is None
    assert lg.fusionner_creation(_h("Bonjour", "Bonjour Super.", "50 000 Ar")) is None  # pas une suite de saisie
    assert lg.fusionner_creation(_h("Quel est mon solde ?")) is None


# ------------------------------------------------------------------ reduction des résultats volumineux
def test_reduction_conserve_ce_qui_tient():
    petit = {"a": [1, 2, 3], "b": "x"}
    assert reduire(petit, 1000) == json.dumps(petit, ensure_ascii=False)


def test_reduction_garde_un_json_valide_et_signale_la_troncature():
    lignes = [{"ref": f"FAC-{i:04d}", "reste": i * 1000, "tiers": "Société « é » " + "x" * 30} for i in range(200)]
    for valeur, limite in (({"factures": lignes, "total": 200}, 3000), (lignes, 2000), ({"x": {"y": lignes}}, 2500)):
        texte = reduire(valeur, limite)
        assert len(texte) <= limite
        resultat = json.loads(texte)  # toujours un JSON valide
        marque = resultat["_tronque"]
        (nom, info), = marque.items()
        assert info["total"] == 200 and 1 <= info["affiches"] < 200


def test_reduction_dernier_recours_signale():
    texte = reduire({"enorme": "z" * 5000}, 1000)
    assert texte.endswith(MARQUE) and len(texte) <= 1000 + len(MARQUE)


# ------------------------------------------------------------------ décisions
def _rapport(rec, dep, debut="2026-11-01", fin="2026-11-16"):
    return {"debut": debut, "fin": fin, "total_recettes": sum(rec.values()), "total_depenses": sum(dep.values()),
            "recettes_par_categorie": [{"categorie": k, "montant": v} for k, v in rec.items()],
            "depenses_par_categorie": [{"categorie": k, "montant": v} for k, v in dep.items()]}


def test_contributions_expliquent_exactement_la_variation():
    ra = _rapport({"Ventes": 5_000_000, "Services": 1_000_000}, {"Achats": 2_000_000, "Transport": 300_000})
    rb = _rapport({"Ventes": 4_000_000}, {"Achats": 1_500_000, "Loyer": 500_000})
    res = dec.contributions(ra, rb)
    assert res["variation"] == Decimal("1700000") and res["residu"] == 0  # invariant : tout est expliqué
    par = {(x["categorie"], x["sens"]): x["contribution"] for x in res["lignes"]}
    assert par[("Ventes", "recette")] == 1_000_000 and par[("Achats", "depense")] == -500_000 and par[("Loyer", "depense")] == 500_000
    assert abs(res["lignes"][0]["contribution"]) == max(abs(x["contribution"]) for x in res["lignes"])  # tri par poids
    texte = dec.rendre_variation("ce mois-ci", ra, "période précédente", rb, res, "Titre", "Source : test")
    assert "progresse de 1 700 000 Ar" in texte and "pas d'un bénéfice comptable" in texte and texte.endswith("Source : test")


def test_contributions_periodes_identiques_et_vides():
    r = _rapport({"Ventes": 100}, {"Achats": 40})
    assert dec.contributions(r, r)["variation"] == 0
    vide = _rapport({}, {})
    res = dec.contributions(vide, vide)
    assert res["variation"] == 0 and res["lignes"] == [] and res["residu"] == 0


def test_verdict_paiement():
    prevs_ok = [("S47", 9_000_000)]
    v = dec.verdict_paiement(2_000_000, 10_000_000, 1_000_000, prevs_ok, 1_000_000, 500_000, "Caisse")
    assert v["verdict"] == "OUI" and v["solde_apres"] == 8_000_000
    assert any("direction" in r for r in v["raisons"])  # 2 M > 500 000 : validation de la direction

    v = dec.verdict_paiement(400_000, 10_000_000, 1_000_000, prevs_ok, 1_000_000, 500_000, "Caisse")
    assert v["verdict"] == "OUI" and not any("direction" in r for r in v["raisons"])

    assert dec.verdict_paiement(12_000_000, 10_000_000, 0, [], 0, 500_000, "Caisse")["verdict"] == "NON"  # solde insuffisant
    assert dec.verdict_paiement(1_500_000, 3_000_000, 2_000_000, [], 0, 500_000, "Caisse")["verdict"] == "ATTENTION"  # sous le seuil
    neg = dec.verdict_paiement(5_000_000, 10_000_000, 0, [("S48", 4_000_000)], 0, 500_000, "Caisse")
    assert neg["verdict"] == "ATTENTION" and any("négative" in r for r in neg["raisons"])  # prévision négative
    sous = dec.verdict_paiement(1_000_000, 10_000_000, 0, [("S48", 1_500_000)], 1_000_000, 500_000, "Caisse")
    assert sous["verdict"] == "ATTENTION"  # 500 000 < seuil total 1 000 000
    assert dec.verdict_paiement(12_000_000, 10_000_000, 0, [("S48", -1)], 0, 500_000, "C")["verdict"] == "NON"  # NON l'emporte
    exact = dec.verdict_paiement(10_000_000, 10_000_000, 0, [], 0, 500_000, "C")
    assert exact["verdict"] == "OUI" and exact["solde_apres"] == 0  # tout le solde, seuil à 0 : permis
    texte = dec.rendre_verdict(v, "Comptes : Caisse.", "Source : test")
    assert texte.startswith("Oui") and "ne remplace pas votre jugement" in texte


def _facture(ref, tiers, reste, retard, jours, echeance):
    return {"reference": ref, "tiers_nom": tiers, "reste": reste, "annulee": False, "en_retard": retard, "jours_retard": jours, "date_echeance": echeance}


def test_plan_priorites_alloue_la_marge_dans_l_ordre():
    dettes = [_facture("D3", "C", 400_000, False, 0, "2026-11-20"), _facture("D2", "B", 800_000, True, 3, "2026-11-13"),
              _facture("D1", "A", 1_500_000, True, 10, "2026-11-06")]
    creances = [_facture("C1", "X", 700_000, True, 20, "2026-10-27"), _facture("C2", "Y", 900_000, True, 20, "2026-10-27"),
                _facture("C3", "Z", 200_000, False, 0, "2026-11-18"), _facture("C4", "W", 0, False, 0, "2026-11-18"),
                {**_facture("C5", "V", 5_000_000, True, 99, "2026-08-01"), "annulee": True}]
    res = dec.plan_priorites(creances, dettes, 3_000_000, 1_000_000, T)
    assert [f["reference"] for f in res["dettes"]] == ["D1", "D2", "D3"]  # plus en retard d'abord
    assert [(f["reference"], f["statut"]) for f in res["dettes"]] == [("D1", "PAYABLE"), ("D2", "A_DIFFERER"), ("D3", "PAYABLE")]
    assert res["dettes"][1]["manque"] == 300_000 and res["capacite_depart"] == 2_000_000 and res["capacite_restante"] == 100_000
    assert [f["reference"] for f in res["relances"]] == ["C2", "C1"]  # même retard : le plus gros montant d'abord ; annulée/payée exclues
    assert res["total_relances"] == 1_600_000 and [f["reference"] for f in res["a_venir"]] == ["C3"]
    texte = dec.rendre_priorites(res, "Source : test")
    assert "Relancer 2 créances" in texte and "à différer (il manque 300 000 Ar)" in texte and "hors encaissements attendus" in texte


def test_plan_priorites_sans_marge_ou_sans_donnees():
    d = [_facture("D1", "A", 100_000, False, 0, "2026-12-01")]
    res = dec.plan_priorites([], d, 500_000, 1_000_000, T)  # solde sous le seuil : marge 0, jamais négative
    assert res["capacite_depart"] == 0 and res["dettes"][0]["statut"] == "A_DIFFERER" and res["dettes"][0]["manque"] == 100_000
    texte = dec.rendre_priorites(dec.plan_priorites([], [], 0, 0, T), "S")
    assert "Aucune créance en retard" in texte and "Aucune dette fournisseur ouverte" in texte
