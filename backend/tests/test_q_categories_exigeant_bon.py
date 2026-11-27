"""Les categories qui exigent un bon de commande (achats ET ventes) sont refusees dans les operations libres."""
import uuid
from datetime import date, timedelta


def categorie(client, h, nature, exige):
    r = client.post("/api/categories", json={"libelle_categorie": f"{nature} {exige} " + uuid.uuid4().hex[:6], "nature": nature, "exige_bon_commande": exige}, headers=h)
    assert r.status_code in (200, 201), r.text
    return r.json()


def modes(client, h):
    return {m["libelle_mode"]: m["id_mode"] for m in client.get("/api/modes-paiement", headers=h).json()}


def libre(client, h, ref, cat, type_mouvement):
    return client.post("/api/mouvements", json={"date_mouvement": date.today().isoformat(), "libelle": "x", "montant": "1000", "type_mouvement": type_mouvement,
                                                "id_compte": ref["caisse"]["id_compte"], "id_categorie": cat["id_categorie"], "id_mode": modes(client, h)["ESPECES"]}, headers=h)


def test_recette_libre_refusee_dans_une_categorie_de_vente(client, h, ref):
    vente = categorie(client, h, "RECETTE", True)
    r = libre(client, h, ref, vente, "ENCAISSEMENT")
    assert r.status_code == 400 and "bon de commande client" in r.json()["detail"]
    assert libre(client, h, ref, categorie(client, h, "RECETTE", False), "ENCAISSEMENT").status_code == 201      # autres categories : libres


def test_depense_libre_refusee_dans_une_categorie_dachat(client, h, ref):
    achat = categorie(client, h, "DEPENSE", True)
    r = libre(client, h, ref, achat, "DECAISSEMENT")
    assert r.status_code == 400 and "bon de commande fournisseur" in r.json()["detail"]


def test_bon_client_exige_une_categorie_de_vente(client, h):
    c = client.post("/api/clients", json={"nom_client": "Client " + uuid.uuid4().hex[:6]}, headers=h).json()
    base = {"type_commande": "BON_COMMANDE", "sens": "CLIENT", "date_commande": date.today().isoformat(), "date_paiement_prevue": date.today().isoformat(),
            "montant": "1000", "id_client": c["id_client"]}
    assert client.post("/api/commandes", json=base, headers=h).status_code == 400                                    # sans categorie
    ordinaire = categorie(client, h, "RECETTE", False)
    assert client.post("/api/commandes", json={**base, "id_categorie": ordinaire["id_categorie"]}, headers=h).status_code == 400
    vente = categorie(client, h, "RECETTE", True)
    ok = client.post("/api/commandes", json={**base, "id_categorie": vente["id_categorie"]}, headers=h)
    assert ok.status_code == 201, ok.text


def test_encaisser_un_bon_dans_la_categorie_de_vente(client, h, ref):
    vente = categorie(client, h, "RECETTE", True)
    c = client.post("/api/clients", json={"nom_client": "Client " + uuid.uuid4().hex[:6]}, headers=h).json()
    cmd = client.post("/api/commandes", json={"type_commande": "BON_COMMANDE", "sens": "CLIENT", "date_commande": date.today().isoformat(),
                                              "date_paiement_prevue": (date.today() + timedelta(days=5)).isoformat(), "montant": "5000",
                                              "id_client": c["id_client"], "id_categorie": vente["id_categorie"]}, headers=h).json()
    r = client.post(f"/api/commandes/{cmd['id_commande']}/encaisser", json={"id_compte": ref["caisse"]["id_compte"], "id_mode": modes(client, h)["ESPECES"]}, headers=h)
    assert r.status_code == 201, r.text                                                                              # via le bon : la categorie de vente est permise
