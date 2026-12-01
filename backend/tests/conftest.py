import os

os.environ.setdefault("ENVIRONNEMENT", "test")
os.environ["DATABASE_URL"] = "sqlite:///./test_tresorerie.db"
os.environ.setdefault("DETTE_SUR_COMMANDE", "false")
os.environ.setdefault("CREANCE_SUR_COMMANDE", "false")  # les anciens tests creent des creances libres ; test_n active la regle
os.environ.setdefault("JUSTIFICATIF_OBLIGATOIRE", "false")  # les anciens tests valident sans piece ; test_zj active la regle
if os.path.exists("test_tresorerie.db"):
    os.remove("test_tresorerie.db")

import pytest  # noqa: E402


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from app import seed
    from app.main import app

    seed.CATEGORIES_SUR_BON = set()  # les anciens tests saisissent « Ventes » et « Achats » librement ; test_zj verifie la regle
    seed.run()
    with TestClient(app) as c:
        yield c


def _entetes(client, email, mdp):
    r = client.post("/api/auth/login", data={"username": email, "password": mdp})
    return r, {"Authorization": f"Bearer {r.json().get('access_token')}"}


@pytest.fixture(scope="session")
def ha(client):
    """Administrateur : gere les utilisateurs et le journal, aucun droit financier."""
    r, entetes = _entetes(client, "admin@tresorerie.mg", "Admin123!")
    assert r.status_code == 200
    return entetes


@pytest.fixture(scope="session")
def h(client, ha):
    """Directeur general, seul valideur. Il porte le nom « Super Admin » pour que les anciens tests (journal) restent valables."""
    email, mdp = "dg.test@tresorerie.mg", "Motdepasse1"
    r, entetes = _entetes(client, email, mdp)
    if r.status_code != 200:
        roles = {x["libelle_role"]: x["id_role"] for x in client.get("/api/roles", headers=ha).json()}
        c = client.post("/api/utilisateurs", json={"nom": "Admin", "prenom": "Super", "email": email, "mot_de_passe": mdp,
                                                   "id_role": roles["DIRECTEUR_GENERAL"]}, headers=ha)
        assert c.status_code == 201, c.text
        r, entetes = _entetes(client, email, mdp)
    assert r.status_code == 200
    return entetes


@pytest.fixture(scope="session")
def ref(client, h):
    comptes = client.get("/api/comptes", headers=h).json()
    return {
        "caisse": comptes[0], "banque": comptes[1],
        "cats": {x["libelle_categorie"]: x["id_categorie"] for x in client.get("/api/categories", headers=h).json()},
        "mode": next(m["id_mode"] for m in client.get("/api/modes-paiement", headers=h).json() if m["libelle_mode"] == "ESPECES"),
    }
