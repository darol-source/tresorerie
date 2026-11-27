from app.routers import auth


def login(client, email, mdp):
    return client.post("/api/auth/login", data={"username": email, "password": mdp})


def en_tete(client, email, mdp):
    return {"Authorization": f"Bearer {login(client, email, mdp).json()['access_token']}"}


def test_gestion_complete(client, ha):
    roles = {r["libelle_role"]: r["id_role"] for r in client.get("/api/roles", headers=ha).json()}
    me = client.get("/api/auth/me", headers=ha).json()

    r = client.post("/api/utilisateurs", json={"nom": "Rakoto", "prenom": "Jean", "email": "jean@societe.mg",
                    "mot_de_passe": "Motdepasse1", "id_role": roles["CAISSIER"]}, headers=ha)
    assert r.status_code == 201 and r.json()["role_libelle"] == "CAISSIER"
    uid = r.json()["id_utilisateur"]
    assert client.post("/api/utilisateurs", json={"nom": "X", "prenom": "Y", "email": "jean@societe.mg",
                       "mot_de_passe": "Motdepasse1", "id_role": roles["CAISSIER"]}, headers=ha).status_code == 400  # doublon
    assert client.post("/api/utilisateurs", json={"nom": "X", "prenom": "Y", "email": "court@societe.mg",
                       "mot_de_passe": "court", "id_role": roles["CAISSIER"]}, headers=ha).status_code == 422  # trop court

    # changement de role : le droit change vraiment
    hj = en_tete(client, "jean@societe.mg", "Motdepasse1")
    assert client.get("/api/utilisateurs", headers=hj).status_code == 403
    r = client.put(f"/api/utilisateurs/{uid}", json={"id_role": roles["COMPTABLE"], "prenom": "Jean-Luc"}, headers=ha)
    assert r.status_code == 200 and r.json()["role_libelle"] == "COMPTABLE" and r.json()["prenom"] == "Jean-Luc"
    assert client.put(f"/api/utilisateurs/{uid}", json={"email": "admin@tresorerie.mg"}, headers=ha).status_code == 400

    # protections de l'administrateur connecte
    assert client.put(f"/api/utilisateurs/{me['id_utilisateur']}", json={"id_role": roles["CAISSIER"]}, headers=ha).status_code == 400
    assert client.put(f"/api/utilisateurs/{me['id_utilisateur']}/desactiver", headers=ha).status_code == 400

    # desactivation : effet immediat, meme avec un jeton encore valide
    assert client.put(f"/api/utilisateurs/{uid}/desactiver", headers=ha).status_code == 200
    assert client.get("/api/auth/me", headers=hj).status_code == 401
    assert login(client, "jean@societe.mg", "Motdepasse1").status_code == 401
    assert client.put(f"/api/utilisateurs/{uid}/activer", headers=ha).status_code == 200
    assert login(client, "jean@societe.mg", "Motdepasse1").status_code == 200

    # reinitialisation par l'administrateur, puis changement par l'utilisateur
    assert client.put(f"/api/utilisateurs/{uid}/mot-de-passe", json={"mot_de_passe": "Nouveau1234"}, headers=ha).status_code == 200
    assert login(client, "jean@societe.mg", "Motdepasse1").status_code == 401
    hj = en_tete(client, "jean@societe.mg", "Nouveau1234")
    assert client.post("/api/auth/mot-de-passe", json={"ancien": "faux", "nouveau": "Autre12345"}, headers=hj).status_code == 400
    assert client.post("/api/auth/mot-de-passe", json={"ancien": "Nouveau1234", "nouveau": "Nouveau1234"}, headers=hj).status_code == 400
    assert client.post("/api/auth/mot-de-passe", json={"ancien": "Nouveau1234", "nouveau": "Autre12345"}, headers=hj).status_code == 200
    assert login(client, "jean@societe.mg", "Autre12345").status_code == 200


def test_verrouillage_apres_echecs(client, ha):
    roles = {r["libelle_role"]: r["id_role"] for r in client.get("/api/roles", headers=ha).json()}
    uid = client.post("/api/utilisateurs", json={"nom": "Lock", "prenom": "Test", "email": "lock@societe.mg",
                      "mot_de_passe": "Motdepasse1", "id_role": roles["COMPTABLE"]}, headers=ha).json()["id_utilisateur"]
    for _ in range(auth.MAX_ECHECS):
        assert login(client, "lock@societe.mg", "mauvais").status_code == 401
    assert login(client, "lock@societe.mg", "Motdepasse1").status_code == 429  # meme avec le bon mot de passe
    assert client.put(f"/api/utilisateurs/{uid}/mot-de-passe", json={"mot_de_passe": "Motdepasse2"}, headers=ha).status_code == 200
    assert login(client, "lock@societe.mg", "Motdepasse2").status_code == 200  # debloque par l'admin
    auth._ECHECS.clear()
