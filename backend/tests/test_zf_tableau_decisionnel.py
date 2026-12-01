"""Tableau de bord decisionnel : les chiffres se recoupent avec les autres ecrans."""
from datetime import date, timedelta
from decimal import Decimal

from app.services.decisionnel import bornes, mois_precedent


def D(x):
    return Decimal(str(x))


def tableau(client, h, **params):
    r = client.get("/api/dashboard/decisionnel", params=params, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def test_periodes_de_comparaison():
    assert mois_precedent(date(2026, 3, 31)) == (date(2026, 2, 1), date(2026, 2, 28))
    assert bornes("mois", date(2026, 1, 15))["debut_prec"] == date(2025, 12, 1)
    t = bornes("trimestre", date(2026, 6, 30))
    assert (t["fin"] - t["debut"]).days == (t["fin_prec"] - t["debut_prec"]).days == 89 and t["fin_prec"] == t["debut"] - timedelta(days=1)
    assert bornes("annee", date(2028, 2, 29))["fin_prec"] == date(2027, 2, 28)


def test_les_chiffres_se_recoupent(client, h):
    d = tableau(client, h)
    ancien = client.get("/api/dashboard", headers=h).json()
    i = d["indicateurs"]
    assert D(i["solde_total"]) == D(ancien["solde_total"]) == sum(D(c["solde"]) for c in d["comptes"])
    assert D(i["marge"]) == D(i["solde_total"]) - D(i["seuil_total"])
    assert D(i["recettes_mois"]) == D(ancien["recettes_mois"]) and D(i["depenses_mois"]) == D(ancien["depenses_mois"])
    assert len(d["tendance"]) == 31 and D(d["tendance"][-1]["solde"]) == D(i["solde_total"])
    assert D(d["creances"]["reste"]) == D(ancien["total_creances"]) and D(d["dettes"]["reste"]) == D(ancien["total_dettes"])
    assert sum(D(x["montant"]) for x in d["creances"]["anciennete"]) == D(d["creances"]["reste"])
    assert D(d["rythme"][date.today().day - 1]["depenses"]) == D(i["depenses_mois"])
    assert sum(D(x["montant"]) for x in d["categories"]["depenses"]) == D(i["depenses_mois"])
    assert d["mois"][-1]["mois"] >= date.today().strftime("%Y-%m") and len(d["mois"]) <= 12
    # la projection attendue finit au meme solde que l'ecran « Previsions » sur le meme horizon
    jusqua = (date.today() + timedelta(days=90)).isoformat()
    previsions = client.get("/api/previsions/solde", params={"jusqua": jusqua, "granularite": "semaine"}, headers=h).json()
    p = d["projection"]
    assert D(p["points"][-1]["attendu"]) == D(previsions["solde_previsionnel"])
    assert all(D(x["prudent"]) <= D(x["attendu"]) for x in p["points"])
    assert sum(D(x["decaissements"]) for x in p["points"]) == D(previsions["total_decaissements"])
    assert all(x["niveau"] in ("critique", "attention", "info") and x["page"] and x["titre"] for x in d["decisions"])


def test_une_creance_en_retard_baisse_le_scenario_prudent_et_demande_une_relance(client, h):
    avant = tableau(client, h, horizon=30)
    client_ = client.post("/api/clients", json={"nom_client": "Retardataire Omega"}, headers=h).json()
    r = client.post("/api/factures", headers=h, json={"type_facture": "CREANCE", "date_facture": (date.today() - timedelta(days=80)).isoformat(),
                    "date_echeance": (date.today() - timedelta(days=70)).isoformat(), "montant": "987000000", "id_client": client_["id_client"]})
    assert r.status_code == 201, r.text
    d = tableau(client, h, horizon=30)
    gain = D(d["projection"]["points"][-1]["attendu"]) - D(avant["projection"]["points"][-1]["attendu"])
    assert gain == 987000000 and D(d["projection"]["points"][-1]["prudent"]) == D(avant["projection"]["points"][-1]["prudent"])
    assert D(d["creances"]["anciennete"][3]["montant"]) - D(avant["creances"]["anciennete"][3]["montant"]) == 987000000
    assert d["creances"]["retards"][0]["tiers"] == "Retardataire Omega" and d["creances"]["retards"][0]["jours"] == 70
    assert any("Relancer" in x["titre"] and "Retardataire Omega" in x["detail"] for x in d["decisions"])
    assert client.post(f"/api/factures/{r.json()['id_facture']}/annuler", json={"motif": "fin du test"}, headers=h).status_code == 200


def test_un_compte_sous_son_seuil_propose_un_transfert(client, h):
    riche = client.post("/api/comptes", headers=h, json={"libelle_compte": "Reserve test", "type_compte": "CAISSE", "date_ouverture": date.today().isoformat(), "solde_initial": "900000000000"})
    pauvre = client.post("/api/comptes", headers=h, json={"libelle_compte": "Petite caisse test", "type_compte": "CAISSE", "date_ouverture": date.today().isoformat(), "solde_initial": "1000", "seuil_minimum": "5000"})
    assert riche.status_code == pauvre.status_code == 201, riche.text + pauvre.text
    try:
        d = tableau(client, h)
        assert any(x["titre"] == "Transférer 4 000 Ar de « Reserve test » vers « Petite caisse test »" and x["page"] == "transferts" for x in d["decisions"])
    finally:
        for c in (riche, pauvre):
            client.put(f"/api/comptes/{c.json()['id_compte']}", headers=h, json={"libelle_compte": c.json()["libelle_compte"], "actif": False})


def test_parametres_et_droits(client, h, ha):
    assert tableau(client, h, periode="annee", horizon=180)["projection"]["horizon"] == 180
    assert client.get("/api/dashboard/decisionnel", params={"periode": "siecle"}, headers=h).status_code == 422
    assert client.get("/api/dashboard/decisionnel", headers=ha).status_code == 403
