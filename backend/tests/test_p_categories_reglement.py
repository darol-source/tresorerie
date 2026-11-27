"""Categories reservees au reglement d'une facture : interdites dans les previsions et les operations libres, permises au reglement."""
import uuid
from datetime import date, timedelta


def categorie(client, h, nature, **drapeaux):
    r = client.post("/api/categories", json={"libelle_categorie": f"Reglement {nature} " + uuid.uuid4().hex[:6], "nature": nature, **drapeaux}, headers=h)
    assert r.status_code in (200, 201), r.text
    return r.json()


def modes(client, h):
    return {m["libelle_mode"]: m["id_mode"] for m in client.get("/api/modes-paiement", headers=h).json()}


def test_categorie_reglement_refusee_dans_les_previsions(client, h):
    cat = categorie(client, h, "RECETTE", reservee_reglement=True)
    assert cat["reservee_reglement"] is True
    r = client.post("/api/previsions", json={"type_prevision": "ENCAISSEMENT", "date_prevue": (date.today() + timedelta(days=5)).isoformat(),
                                             "montant": "1000", "libelle": "x", "id_categorie": cat["id_categorie"]}, headers=h)
    assert r.status_code == 400 and "regler une facture" in r.json()["detail"]
    rec = client.post("/api/previsions-recurrentes", json={"libelle": "x", "type_prevision": "ENCAISSEMENT", "montant": "1000", "frequence": "MENSUEL",
                                                           "jour_du_mois": 5, "date_debut": date.today().isoformat(), "id_categorie": cat["id_categorie"]}, headers=h)
    assert rec.status_code == 400


def test_categorie_reglement_refusee_dans_une_operation_libre(client, h, ref):
    cat = categorie(client, h, "RECETTE", reservee_reglement=True)
    r = client.post("/api/mouvements", json={"date_mouvement": date.today().isoformat(), "libelle": "x", "montant": "1000", "type_mouvement": "ENCAISSEMENT",
                                             "id_compte": ref["caisse"]["id_compte"], "id_categorie": cat["id_categorie"], "id_mode": modes(client, h)["ESPECES"]}, headers=h)
    assert r.status_code == 400 and "Encaisser" in r.json()["detail"]


def test_categorie_reglement_permise_pour_encaisser_une_creance(client, h, ref):
    cat = categorie(client, h, "RECETTE", reservee_reglement=True)
    c = client.post("/api/clients", json={"nom_client": "Client " + uuid.uuid4().hex[:6]}, headers=h).json()
    f = client.post("/api/factures", json={"type_facture": "CREANCE", "date_facture": date.today().isoformat(), "date_echeance": date.today().isoformat(),
                                           "montant": "5000", "id_client": c["id_client"]}, headers=h)
    assert f.status_code == 201, f.text
    p = client.post(f"/api/factures/{f.json()['id_facture']}/paiements", json={
        "date_mouvement": date.today().isoformat(), "montant": "5000", "id_compte": ref["caisse"]["id_compte"],
        "id_mode": modes(client, h)["ESPECES"], "id_categorie": cat["id_categorie"]}, headers=h)
    assert p.status_code == 201, p.text


def test_une_categorie_ne_peut_pas_etre_achat_et_reglement(client, h):
    r = client.post("/api/categories", json={"libelle_categorie": "Double " + uuid.uuid4().hex[:6], "nature": "DEPENSE",
                                             "exige_bon_commande": True, "reservee_reglement": True}, headers=h)
    assert r.status_code == 422
