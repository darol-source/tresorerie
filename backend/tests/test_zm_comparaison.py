"""Rapports : comparaison du solde reel et des previsions, mois par mois."""
from datetime import date, timedelta

from app.services.comparaison import decaler


def test_decaler():
    assert decaler((2026, 1), -1) == (2025, 12) and decaler((2026, 11), 3) == (2027, 2)


def test_comparaison(client, h, ref):
    lire = lambda n=6: client.get(f"/api/rapports/comparaison?mois={n}", headers=h).json()
    jour = date.today()
    avant_mois = jour.replace(day=1) - timedelta(days=1)          # dernier jour du mois precedent
    cle = f"{avant_mois:%Y-%m}"
    # une operation le mois precedent fait exister ce mois dans la comparaison
    corps = {"date_mouvement": str(avant_mois.replace(day=10)), "libelle": "Recette comparee", "montant": "70000", "type_mouvement": "ENCAISSEMENT",
             "id_compte": ref["caisse"]["id_compte"], "id_categorie": ref["cats"]["Autres recettes"], "id_mode": ref["mode"]}
    r = client.post("/api/mouvements", headers=h, json=corps)
    assert r.status_code == 201, r.text
    assert client.post(f"/api/mouvements/{r.json()['id_mouvement']}/valider", headers=h).status_code == 200

    ligne = lambda d: next(x for x in d["lignes"] if x["mois"] == cle)
    base = lire()
    a = ligne(base)
    prevu = float(a["prevu_recettes"] or 0)
    r = client.post("/api/previsions", headers=h, json={"type_prevision": "ENCAISSEMENT", "date_prevue": str(avant_mois.replace(day=20)),
                    "montant": "100000", "libelle": "Attendu le mois dernier", "id_categorie": ref["cats"]["Autres recettes"]})
    assert r.status_code == 201, r.text
    d = lire()
    b = ligne(d)
    assert b["etat"] == "CLOS" and float(b["prevu_recettes"]) == prevu + 100000
    assert float(b["reel_recettes"]) == float(a["reel_recettes"]) and float(b["solde_reel"]) == float(a["solde_reel"])
    # solde prevu = solde reel de debut de mois + prevu (les ecarts ne s'additionnent pas d'un mois a l'autre)
    n = d["lignes"].index(b)
    ouverture = (float(d["lignes"][n - 1]["solde_reel"]) if n else
                 sum(float(c["solde_initial"]) for c in client.get("/api/comptes", headers=h).json() if c["actif"] and c["devise"] == "MGA"))
    assert abs(float(b["solde_prevu"]) - (ouverture + float(b["prevu_recettes"]) - float(b["prevu_depenses"]))) < 0.01

    etats = [x["etat"] for x in d["lignes"]]
    assert etats[-4:] == ["EN_COURS", "A_VENIR", "A_VENIR", "A_VENIR"] and len(lire(1)["lignes"]) == 5
    assert all(x["reel_recettes"] is None and x["solde_reel"] is None for x in d["lignes"] if x["etat"] == "A_VENIR")
    # le solde a venir de fin de periode rejoint l'ecran Previsions
    fin = date(*decaler((jour.year, jour.month), 4), 1) - timedelta(days=1)
    p = client.get(f"/api/previsions/solde?jusqua={fin}", headers=h).json()
    assert float(d["lignes"][-1]["solde_avenir"]) == float(p["solde_previsionnel"])
    assert float(d["solde_actuel"]) == float(p["solde_actuel"])
    assert float(d["recettes"]["prevu"]) >= 100000 and d["recettes"]["taux"] is not None
    assert client.get("/api/rapports/comparaison?mois=0", headers=h).status_code == 422
