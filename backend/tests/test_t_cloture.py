"""Cloture de periode : verrou sur les operations et transferts, photo des soldes, reouverture de la derniere cloture seulement.
Les dates utilisees sont anciennes (annee 2000) pour ne pas gener les autres tests ; une fixture rouvre tout apres chaque test."""
import uuid

import pytest


@pytest.fixture(autouse=True)
def propre(client, h):
    yield
    while True:
        actives = [c for c in client.get("/api/clotures", headers=h).json() if c["actif"]]
        if not actives:
            break
        derniere = max(actives, key=lambda c: c["date_fin"])
        assert client.post(f"/api/clotures/{derniere['id_cloture']}/rouvrir", json={"motif": "nettoyage de test"}, headers=h).status_code == 200


def operation(ref, jour, montant="1000"):
    return {"date_mouvement": jour, "libelle": "cloture test", "montant": montant, "type_mouvement": "ENCAISSEMENT",
            "id_compte": ref["caisse"]["id_compte"], "id_categorie": ref["cats"]["Ventes"], "id_mode": ref["mode"]}


def cloturer(client, h, jour, **kw):
    return client.post("/api/clotures", json={"date_fin": jour, **kw}, headers=h)


def test_une_operation_ne_peut_plus_etre_creee_dans_une_periode_close(client, h, ref):
    ok = cloturer(client, h, "2000-01-31", commentaire="janvier")
    assert ok.status_code == 201, ok.text
    assert ok.json()["actif"] is True and ok.json()["soldes"]                      # photo des soldes conservee
    refus = client.post("/api/mouvements", json=operation(ref, "2000-01-15"), headers=h)
    assert refus.status_code == 400 and "cloturee" in refus.json()["detail"]
    assert client.post("/api/mouvements", json=operation(ref, "2000-01-31"), headers=h).status_code == 400   # la date de cloture est incluse
    libre = client.post("/api/mouvements", json=operation(ref, "2000-02-01"), headers=h)
    assert libre.status_code == 201                                                                         # le lendemain est libre
    client.post(f"/api/mouvements/{libre.json()['id_mouvement']}/annuler", json={"motif": "nettoyage"}, headers=h)   # ne pas bloquer les autres tests
    assert client.get("/api/clotures/etat", headers=h).json()["verrou"] == "2000-01-31"


def test_une_operation_validee_ne_peut_plus_etre_annulee_apres_cloture(client, h, ref):
    mv = client.post("/api/mouvements", json=operation(ref, "2000-03-05"), headers=h).json()
    assert client.post(f"/api/mouvements/{mv['id_mouvement']}/valider", headers=h).status_code == 200
    assert cloturer(client, h, "2000-03-31").status_code == 201
    refus = client.post(f"/api/mouvements/{mv['id_mouvement']}/annuler", json={"motif": "erreur"}, headers=h)
    assert refus.status_code == 400 and "cloturee" in refus.json()["detail"]


def test_une_operation_a_valider_bloque_la_cloture(client, h, ref):
    mv = client.post("/api/mouvements", json=operation(ref, "2000-04-10"), headers=h).json()
    apercu = client.get("/api/clotures/apercu", params={"date_fin": "2000-04-30"}, headers=h).json()
    assert apercu["nb_brouillons"] >= 1
    refus = cloturer(client, h, "2000-04-30")
    assert refus.status_code == 400 and "a valider" in refus.json()["detail"]
    client.post(f"/api/mouvements/{mv['id_mouvement']}/annuler", json={"motif": "doublon"}, headers=h)   # periode encore ouverte
    assert cloturer(client, h, "2000-04-30").status_code == 201


def test_cloture_posterieure_et_pas_dans_le_futur(client, h):
    assert cloturer(client, h, "2000-05-31").status_code == 201
    assert cloturer(client, h, "2000-05-15").status_code == 400                    # anterieure a la cloture existante
    assert cloturer(client, h, "2999-12-31").status_code == 400                    # periode non terminee


def test_seule_la_derniere_cloture_peut_etre_rouverte_avec_un_motif(client, h, ref):
    premiere = cloturer(client, h, "2000-06-30").json()
    seconde = cloturer(client, h, "2000-07-31").json()
    assert client.post(f"/api/clotures/{premiere['id_cloture']}/rouvrir", json={"motif": "erreur de juin"}, headers=h).status_code == 400   # pas la derniere
    assert client.post(f"/api/clotures/{seconde['id_cloture']}/rouvrir", json={"motif": "x"}, headers=h).status_code == 422                  # motif trop court
    ok = client.post(f"/api/clotures/{seconde['id_cloture']}/rouvrir", json={"motif": "erreur de juillet"}, headers=h)
    assert ok.status_code == 200 and ok.json()["actif"] is False and ok.json()["motif_reouverture"] == "erreur de juillet"
    assert client.get("/api/clotures/etat", headers=h).json()["verrou"] == "2000-06-30"                     # le verrou recule a la cloture precedente
    juillet = client.post("/api/mouvements", json=operation(ref, "2000-07-15"), headers=h)
    assert juillet.status_code == 201                                                                         # juillet est de nouveau ouvert
    client.post(f"/api/mouvements/{juillet.json()['id_mouvement']}/annuler", json={"motif": "nettoyage"}, headers=h)


def test_les_transferts_sont_verrouilles(client, h, ref):
    assert cloturer(client, h, "2000-08-31").status_code == 201
    r = client.post("/api/transferts", json={"date_transfert": "2000-08-10", "montant": "1000", "id_compte_source": ref["caisse"]["id_compte"],
                                             "id_compte_destination": ref["banque"]["id_compte"], "motif": "test"}, headers=h)
    assert r.status_code == 400 and "cloturee" in r.json()["detail"]


def test_seul_le_dg_cloture(client, h, ha, ref):
    roles = {x["libelle_role"]: x["id_role"] for x in client.get("/api/roles", headers=ha).json()}
    email = f"rf.{uuid.uuid4().hex[:6]}@societe.mg"
    client.post("/api/utilisateurs", json={"nom": "Test", "prenom": "RF", "email": email, "mot_de_passe": "Motdepasse1", "id_role": roles["RESPONSABLE_FINANCIER"]}, headers=ha)
    tok = client.post("/api/auth/login", data={"username": email, "password": "Motdepasse1"}).json()["access_token"]
    assert cloturer(client, {"Authorization": f"Bearer {tok}"}, "2000-09-30").status_code == 403
    assert client.get("/api/clotures", headers=ha).status_code == 403              # l'administrateur n'a pas acces non plus
