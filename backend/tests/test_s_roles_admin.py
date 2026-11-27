"""L'administrateur gere l'application, pas l'argent ; seul le directeur general valide, y compris ses propres operations."""
import uuid
from datetime import date


def utilisateur(client, ha, role):
    roles = {x["libelle_role"]: x["id_role"] for x in client.get("/api/roles", headers=ha).json()}
    email = f"{role.lower()}.{uuid.uuid4().hex[:6]}@societe.mg"
    r = client.post("/api/utilisateurs", json={"nom": "Test", "prenom": role, "email": email, "mot_de_passe": "Motdepasse1", "id_role": roles[role]}, headers=ha)
    assert r.status_code == 201, r.text
    tok = client.post("/api/auth/login", data={"username": email, "password": "Motdepasse1"}).json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}


def recette(ref):
    return {"date_mouvement": date.today().isoformat(), "libelle": "vente", "montant": "1000", "type_mouvement": "ENCAISSEMENT",
            "id_compte": ref["caisse"]["id_compte"], "id_categorie": ref["cats"]["Ventes"], "id_mode": ref["mode"]}


def test_l_administrateur_n_a_pas_acces_a_la_tresorerie(client, ha, ref):
    for chemin in ("/api/comptes", "/api/mouvements", "/api/factures", "/api/budgets", "/api/previsions", "/api/categories",
                   "/api/commandes", "/api/rapprochements", "/api/agent/statut"):
        assert client.get(chemin, headers=ha).status_code == 403, chemin
    assert client.post("/api/mouvements", json=recette(ref), headers=ha).status_code == 403
    # ses propres fonctions restent ouvertes
    assert client.get("/api/utilisateurs", headers=ha).status_code == 200
    assert client.get("/api/journal", headers=ha).status_code == 200
    assert client.get("/api/notifications/compteur", headers=ha).status_code == 200


def test_le_dg_valide_meme_ses_propres_operations(client, h, ref):
    mv = client.post("/api/mouvements", json=recette(ref), headers=h)
    assert mv.status_code == 201, mv.text
    ok = client.post(f"/api/mouvements/{mv.json()['id_mouvement']}/valider", headers=h)
    assert ok.status_code == 200 and ok.json()["statut"] == "VALIDE"


def test_le_responsable_financier_ne_valide_plus(client, h, ha, ref):
    rf = utilisateur(client, ha, "RESPONSABLE_FINANCIER")
    mv = client.post("/api/mouvements", json=recette(ref), headers=rf)
    assert mv.status_code == 201, mv.text                                  # il peut toujours saisir
    assert client.post(f"/api/mouvements/{mv.json()['id_mouvement']}/valider", headers=rf).status_code == 403
    assert client.post(f"/api/mouvements/{mv.json()['id_mouvement']}/valider", headers=h).status_code == 200    # le DG, oui
