"""Saisie d'une vente depuis le formulaire des recettes : le bon de commande enregistre se choisit dans la liste."""
from datetime import date, timedelta


def test_vente_saisie_avec_son_bon(client, h, ref):
    cat = client.post("/api/categories", headers=h, json={"libelle_categorie": "Ventes formulaire", "nature": "RECETTE", "exige_bon_commande": True}).json()["id_categorie"]
    autre = client.post("/api/categories", headers=h, json={"libelle_categorie": "Ventes formulaire bis", "nature": "RECETTE", "exige_bon_commande": True}).json()["id_categorie"]
    cli = client.post("/api/clients", headers=h, json={"nom_client": "Client formulaire"}).json()["id_client"]
    jour, prevu = str(date.today()), str(date.today() + timedelta(days=15))

    def bon(montant, type_commande="BON_COMMANDE"):
        r = client.post("/api/commandes", headers=h, json={"type_commande": type_commande, "sens": "CLIENT", "date_commande": jour, "date_paiement_prevue": prevu,
                                                           "montant": montant, "id_client": cli, "id_categorie": cat})
        assert r.status_code == 201, r.text
        return r.json()

    direct, facture = bon("60000"), bon("90000")
    bon("1000", "DEVIS")
    f = client.post("/api/factures", headers=h, json={"type_facture": "CREANCE", "date_facture": jour, "date_echeance": prevu, "montant": "90000",
                                                       "id_client": cli, "id_commande": facture["id_commande"]}).json()
    url = f"/api/mouvements/reglements?type_mouvement=ENCAISSEMENT&id_categorie={cat}"
    liste = client.get(url, headers=h).json()
    assert [(x["genre"], float(x["reste"])) for x in liste] == [("BON", 60000), ("FACTURE", 90000)]

    corps = {"date_mouvement": jour, "libelle": "Vente", "montant": "60000", "type_mouvement": "ENCAISSEMENT", "id_compte": ref["caisse"]["id_compte"],
             "id_categorie": cat, "id_mode": ref["mode"]}
    saisir = lambda **x: client.post("/api/mouvements", headers=h, json={**corps, **x})
    assert saisir().status_code == 400                                                   # vente sans bon
    assert saisir(id_commande=direct["id_commande"], montant="100").status_code == 400  # le bon se regle en entier
    assert saisir(id_commande=direct["id_commande"], id_categorie=autre).status_code == 400
    m = saisir(id_commande=direct["id_commande"])
    assert m.status_code == 201, m.text
    m = m.json()
    assert m["id_commande"] == direct["id_commande"] and m["id_client"] == cli
    assert saisir(id_commande=direct["id_commande"]).status_code == 400                  # pas deux fois
    assert [x["genre"] for x in client.get(url, headers=h).json()] == ["FACTURE"]
    assert len(client.get(f"{url}&id_mouvement={m['id_mouvement']}", headers=h).json()) == 2  # en modification, son bon reste propose

    # paiement partiel d'une creance : le montant saisi en attente est deduit
    assert saisir(id_facture=f["id_facture"], montant="50000").status_code == 201
    assert float(client.get(url, headers=h).json()[0]["reste"]) == 40000

    # modification : sans transmettre le bon, le lien est conserve ; une valeur vide le retire (refuse pour une vente)
    i = m["id_mouvement"]
    r = client.put(f"/api/mouvements/{i}", headers=h, json={**corps, "libelle": "Vente corrigee"})
    assert r.status_code == 200 and r.json()["id_commande"] == direct["id_commande"], r.text
    assert client.put(f"/api/mouvements/{i}", headers=h, json={**corps, "id_commande": None}).status_code == 400
    libre = ref["cats"]["Autres recettes"]
    r = client.put(f"/api/mouvements/{i}", headers=h, json={**corps, "id_commande": None, "id_categorie": libre})
    assert r.status_code == 200 and r.json()["id_commande"] is None, r.text
    assert [x["genre"] for x in client.get(url, headers=h).json()] == ["BON", "FACTURE"]
