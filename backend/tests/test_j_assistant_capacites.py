"""Assistant integre - capacites de conseil et de saisie, de bout en bout (API).

Les donnees de ces tests sont datees de 2019 : les resultats restent identiques quelle que soit la date d'execution et ne
se melangent pas aux autres fichiers de test. Chaque chiffre repondu par l'assistant est recoupe avec l'API."""
from decimal import Decimal
from types import SimpleNamespace as NS

import pytest

from app.config import settings

MOINS = "\u2212"  # signe moins utilise dans les reponses


@pytest.fixture(autouse=True)
def assistant_integre(monkeypatch):
    monkeypatch.setattr(settings, "agent_provider", "integre")
    monkeypatch.setattr(settings, "agent_requetes_par_10min", 100_000)  # test_c/test_d consomment deja le quota par defaut


def parler(client, h, *messages):
    """Une conversation : les messages alternent utilisateur / assistant ; le dernier est celui de l'utilisateur."""
    historique = [{"role": "user" if i % 2 == 0 else "assistant", "content": m} for i, m in enumerate(messages)]
    r = client.post("/api/agent/chat", json={"messages": historique}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def executer(client, h, proposition):
    return client.post("/api/agent/executer", json={"token": proposition["token"]}, headers=h)


def D(v):
    return Decimal(str(v))


@pytest.fixture(scope="module")
def donnees(client, h, ref):
    """Compte, tiers et operations de mars/avril 2019 : mars = +1 000 000 / -400 000, avril = +1 500 000 / -700 000.
    Les factures sont de 1990 : plus anciennes que celles des autres tests, elles sont donc en tete des listes de retard."""
    compte = client.post("/api/comptes", json={"libelle_compte": "Compte J assistant", "type_compte": "BANQUE", "devise": "MGA",
                                               "solde_initial": "10000000", "date_ouverture": "2019-01-01"}, headers=h).json()
    virement = next(m["id_mode"] for m in client.get("/api/modes-paiement", headers=h).json() if m["libelle_mode"] == "VIREMENT")
    for date_mv, type_mv, cat, montant in (("2019-03-10", "ENCAISSEMENT", "Ventes", "1000000"), ("2019-03-12", "DECAISSEMENT", "Achats", "400000"),
                                           ("2019-04-05", "ENCAISSEMENT", "Ventes", "1500000"), ("2019-04-06", "DECAISSEMENT", "Achats", "700000")):
        r = client.post("/api/mouvements", json={"date_mouvement": date_mv, "libelle": "donnees assistant", "montant": montant, "type_mouvement": type_mv,
                                                 "id_compte": compte["id_compte"], "id_categorie": ref["cats"][cat], "id_mode": virement,
                                                 "reference_paiement": f"J-{date_mv}-{type_mv}"}, headers=h)
        assert r.status_code == 201, r.text
        assert client.post(f"/api/mouvements/{r.json()['id_mouvement']}/valider", headers=h).status_code == 200
    cl = client.post("/api/clients", json={"nom_client": "Client J retard"}, headers=h).json()
    fo = client.post("/api/fournisseurs", json={"nom_fournisseur": "Fournisseur J"}, headers=h).json()
    creance = client.post("/api/factures", json={"type_facture": "CREANCE", "date_facture": "1990-01-10", "date_echeance": "1990-02-10",
                                                 "montant": "700000", "id_client": cl["id_client"]}, headers=h).json()
    dette = client.post("/api/factures", json={"type_facture": "DETTE", "date_facture": "1990-01-12", "date_echeance": "1990-02-15",
                                               "montant": "300000", "id_fournisseur": fo["id_fournisseur"]}, headers=h).json()
    return {"compte": compte, "client": cl, "fournisseur": fo, "creance": creance, "dette": dette}


# ------------------------------------------------------------------ expliquer / comparer
def test_comparaison_chiffres_recoupes_avec_l_api(client, h, donnees):
    r = parler(client, h, "Compare mars 2019 et avril 2019")
    texte = r["reponse"]
    # recoupement : les nets annonces sont ceux du rapport officiel de chaque mois
    mars = client.get("/api/rapports/periode", params={"debut": "2019-03-01", "fin": "2019-03-31"}, headers=h).json()
    avril = client.get("/api/rapports/periode", params={"debut": "2019-04-01", "fin": "2019-04-30"}, headers=h).json()
    assert D(mars["total_recettes"]) - D(mars["total_depenses"]) == 600_000
    assert D(avril["total_recettes"]) - D(avril["total_depenses"]) == 800_000
    assert "résultat net progresse de 200 000 Ar" in texte  # avril (recent) par rapport a mars
    assert "Ventes (recettes) : 1 000 000 Ar → 1 500 000 Ar, +500 000 Ar" in texte
    assert f"Achats (dépenses) : 400 000 Ar → 700 000 Ar, {MOINS}300 000 Ar" in texte
    assert "pas d'un bénéfice comptable" in texte and "Source :" in texte
    assert r["liens"] == [{"page": "rapports", "libelle": "Ouvrir les rapports"}]


def test_explication_sans_periode_citee_compare_a_la_precedente(client, h, donnees):
    texte = parler(client, h, "Pourquoi ma trésorerie a baissé ce mois ?")["reponse"]
    assert "période précédente" in texte and "résultat net" in texte


# ------------------------------------------------------------------ puis-je payer ?
def test_verdict_de_paiement(client, h, donnees):
    non = parler(client, h, "Puis-je payer 999 999 999 Ar ?")["reponse"]
    assert non.startswith("Non") and "Solde insuffisant" in non and "Source :" in non
    petit = parler(client, h, "Puis-je payer 1 000 Ar depuis Compte J assistant ?")["reponse"]
    assert not petit.startswith("Non") and "sur Compte J assistant" in petit
    assert "direction" not in petit  # 1 000 Ar est sous le seuil de validation
    gros = parler(client, h, "Puis-je payer 2 000 000 Ar depuis Compte J assistant ?")["reponse"]
    assert "direction" in gros  # au-dessus du seuil de validation configure
    assert "ne remplace pas votre jugement" in gros


def test_quel_montant_est_demande(client, h):
    assert "Quel montant" in parler(client, h, "Puis-je payer le loyer ?")["reponse"]


# ------------------------------------------------------------------ priorites
def test_priorites_listent_les_retards(client, h, donnees):
    texte = parler(client, h, "Quelles sont mes priorités ?")["reponse"]
    assert donnees["creance"]["reference"] in texte and "Client J retard" in texte
    assert donnees["dette"]["reference"] in texte and "Fournisseur J" in texte
    assert "Relancer" in texte and "hors encaissements attendus" in texte


# ------------------------------------------------------------------ saisies par proposition
def test_creation_de_creance_par_chat_et_jeton_a_usage_unique(client, h, donnees):
    r = parler(client, h, "Crée une créance de 2 000 000 Ar pour le client Client J retard échéance 31/12/2030")
    assert len(r["propositions"]) == 1 and "2 000 000 Ar" in r["reponse"]
    avant = [f for f in client.get("/api/factures", headers=h).json() if f["date_echeance"] == "2030-12-31"]
    assert avant == []  # rien n'est cree avant confirmation
    assert executer(client, h, r["propositions"][0]).status_code == 200
    creees = [f for f in client.get("/api/factures", headers=h).json() if f["date_echeance"] == "2030-12-31"]
    assert len(creees) == 1 and D(creees[0]["montant"]) == 2_000_000 and creees[0]["type_facture"] == "CREANCE"
    # usage unique garanti PAR LA BASE (survit a un redemarrage)
    second = executer(client, h, r["propositions"][0])
    assert second.status_code == 400 and "deja executee" in second.json()["detail"]
    from sqlalchemy import text

    from app.database import engine
    with engine.connect() as conn:
        assert conn.execute(text("select count(*) from agent_jeton_utilise")).scalar() >= 1


def test_creation_de_dette_demande_ce_qui_manque_puis_aboutit(client, h, donnees):
    q1 = "Crée une dette pour le fournisseur Fournisseur J"
    manque = parler(client, h, q1)["reponse"]
    assert manque.startswith("Il me manque") and "montant" in manque and "échéance" in manque
    r = parler(client, h, q1, manque, "800 000 Ar dans 30 jours")  # reponse courte, rattachee a la demande d'origine
    assert len(r["propositions"]) == 1 and "800 000 Ar" in r["reponse"]


def test_reglement_de_facture_en_deux_tours(client, h, donnees):
    ref_facture = donnees["dette"]["reference"]
    q1 = f"Paye la facture {ref_facture}"
    manque = parler(client, h, q1)["reponse"]
    assert manque.startswith("Il me manque") and "compte" in manque and "catégorie" in manque
    r = parler(client, h, q1, manque, "sur Compte J assistant en Achats")
    assert len(r["propositions"]) == 1 and ref_facture in r["reponse"] and "300 000 Ar" in r["reponse"]  # reste a payer par defaut
    assert executer(client, h, r["propositions"][0]).status_code == 200
    brouillons = client.get("/api/mouvements", params={"statut": "BROUILLON", "limit": 200}, headers=h).json()
    paiement = [m for m in brouillons if m["libelle"] == f"Paiement facture {ref_facture}"]
    assert len(paiement) == 1 and D(paiement[0]["montant"]) == 300_000 and paiement[0]["type_mouvement"] == "DECAISSEMENT"


def test_reglement_depasse_le_reste_a_payer(client, h, donnees):
    texte = parler(client, h, f"Paye 9 000 000 Ar de la facture {donnees['dette']['reference']} sur Compte J assistant en Achats")["reponse"]
    assert "dépasse le reste à payer" in texte


def test_prevision_par_chat(client, h, donnees):
    r = parler(client, h, "Prévois un encaissement de 3 000 000 Ar le 15/12/2030 en Ventes pour contrat J")
    assert len(r["propositions"]) == 1 and "15/12/2030" in r["reponse"]
    assert executer(client, h, r["propositions"][0]).status_code == 200
    prevues = [p for p in client.get("/api/previsions", headers=h).json() if p["libelle"] == "contrat J"]
    assert len(prevues) == 1 and D(prevues[0]["montant"]) == 3_000_000 and prevues[0]["date_prevue"] == "2030-12-15"


def test_prevision_demande_la_date(client, h):
    assert "date prévue" in parler(client, h, "Prévois un décaissement de 500 000 Ar")["reponse"]


def test_une_depense_citant_une_facture_n_est_plus_bloquee(client, h, ref):
    """Avant : le mot « facture » faisait refuser toute saisie d'operation."""
    r = parler(client, h, "Enregistre une dépense de 20 000 Ar en Achats sur Compte J assistant pour facture électricité")
    assert len(r["propositions"]) == 1


# ------------------------------------------------------------------ droits
def _utilisateur(client, h, role, email):
    # la creation d'utilisateurs est un geste d'administrateur (h est le directeur general)
    ha = {"Authorization": "Bearer " + client.post("/api/auth/login", data={"username": "admin@tresorerie.mg", "password": "Admin123!"}).json()["access_token"]}
    roles = {x["libelle_role"]: x["id_role"] for x in client.get("/api/roles", headers=ha).json()}
    r = client.post("/api/utilisateurs", json={"nom": "Test", "prenom": role.title(), "email": email, "mot_de_passe": "Motdepasse1",
                                               "id_role": roles[role]}, headers=ha)
    assert r.status_code == 201, r.text
    token = client.post("/api/auth/login", data={"username": email, "password": "Motdepasse1"}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_le_conseil_est_reserve_aux_roles_d_audit(client, h, donnees):
    caissier = _utilisateur(client, h, "CAISSIER", "caissier.conseil@societe.mg")
    for question in ("Puis-je payer 1 000 Ar ?", "Quelles sont mes priorités ?", "Pourquoi ma trésorerie a baissé ?",
                     "Compare mars 2019 et avril 2019"):
        assert "réservée aux rôles" in parler(client, caissier, question)["reponse"], question
    # la lecture simple garde les acces actuels
    assert "Source" not in parler(client, caissier, "Quel est mon solde ?")["reponse"]

    comptable = _utilisateur(client, h, "COMPTABLE", "comptable.conseil@societe.mg")
    assert "Source :" in parler(client, comptable, "Quelles sont mes priorités ?")["reponse"]
    r = parler(client, comptable, "Prévois un encaissement de 1 000 Ar le 15/12/2030 en Ventes")  # le comptable ne saisit pas
    assert r["propositions"] == [] and "rôle" in r["reponse"]


# ------------------------------------------------------------------ outils des modeles d'IA (meme couche)
class FauxClient:
    def __init__(self, scenario):
        self.scenario, self.appels = list(scenario), []
        self.messages = self

    def create(self, **kw):
        self.appels.append({**kw, "messages": list(kw["messages"])})
        return self.scenario.pop(0)


def test_outils_ia_partagent_les_memes_calculs(client, h, donnees, monkeypatch):
    monkeypatch.setattr(settings, "agent_provider", "anthropic")
    outil = lambda nom, args: NS(stop_reason="tool_use", content=[NS(type="tool_use", id="tu_1", name=nom, input=args)])
    fin = NS(stop_reason="end_turn", content=[NS(type="text", text="ok")])
    faux = FauxClient([outil("analyser_variation", {"debut": "2019-04-01", "fin": "2019-04-30", "debut_comparaison": "2019-03-01", "fin_comparaison": "2019-03-31"}), fin,
                       outil("verifier_paiement", {"montant": 999999999}), fin, outil("plan_priorites", {}), fin])
    monkeypatch.setattr("app.services.agent.get_client", lambda: faux)
    resultats = []
    for q in ("variation", "paiement", "priorites"):
        client.post("/api/agent/chat", json={"messages": [{"role": "user", "content": q}]}, headers=h)
        resultats.append(faux.appels[-1]["messages"][-1]["content"][0]["content"])
    assert '"variation": "200000' in resultats[0] or '"variation": 200000' in resultats[0]
    assert '"residu_non_explique"' in resultats[0]
    assert '"verdict": "NON"' in resultats[1]
    assert '"capacite_depart"' in resultats[2] and donnees["creance"]["reference"] in resultats[2]
