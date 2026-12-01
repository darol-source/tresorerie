"""Justificatif obligatoire pour valider ; ventes verifiees sur le bon de commande a la saisie et a la validation."""
from datetime import date, timedelta

import pytest

from app.config import settings

PDF = b"%PDF-1.4 piece"


@pytest.fixture(autouse=True)
def regle(monkeypatch):
    monkeypatch.setattr(settings, "justificatif_obligatoire", True)


def categorie(client, h, nom, nature="RECETTE", bon=False):
    return client.post("/api/categories", headers=h, json={"libelle_categorie": nom, "nature": nature, "exige_bon_commande": bon}).json()


def saisir(client, h, ref, id_categorie, montant="5000"):
    r = client.post("/api/mouvements", headers=h, json={"date_mouvement": str(date.today()), "libelle": "Apport test", "montant": montant,
                    "type_mouvement": "ENCAISSEMENT", "id_compte": ref["caisse"]["id_compte"], "id_categorie": id_categorie, "id_mode": ref["mode"]})
    assert r.status_code == 201, r.text
    return r.json()


def joindre(client, h, url, contenu=PDF):
    return client.post(url, headers=h, files={"fichier": ("p.pdf", contenu, "application/pdf")})


def test_piece_obligatoire_et_figee(client, h, ref):
    cat = categorie(client, h, "Apports justificatif")["id_categorie"]
    m = saisir(client, h, ref, cat)
    i = m["id_mouvement"]
    assert m["justificatif"] is None
    manquants = lambda: {x["id_mouvement"] for x in client.get("/api/mouvements?sans_justificatif=true&limit=500", headers=h).json()}
    assert i in manquants()
    assert any(g["cle"] == "justificatifs" for g in client.get("/api/a-traiter", headers=h).json()["groupes"])
    r = client.post(f"/api/mouvements/{i}/valider", headers=h)
    assert r.status_code == 400 and "Justificatif manquant" in r.json()["detail"]
    assert joindre(client, h, f"/api/mouvements/{i}/piece", b"faux").status_code == 400
    assert joindre(client, h, f"/api/mouvements/{i}/piece").json()["justificatif"] == "PIECE"
    assert joindre(client, h, f"/api/mouvements/{i}/piece").status_code == 200  # en attente : remplacable
    assert i not in manquants()
    assert client.post(f"/api/mouvements/{i}/valider", headers=h).status_code == 200
    r = joindre(client, h, f"/api/mouvements/{i}/piece")
    assert r.status_code == 400 and "ne peut plus" in r.json()["detail"]
    assert client.get("/api/rapports/mouvements/export?format=csv&sans_justificatif=true", headers=h).status_code == 200


def test_operation_annulee_sans_piece(client, h, ref):
    i = saisir(client, h, ref, categorie(client, h, "Apports annules")["id_categorie"])["id_mouvement"]
    client.post(f"/api/mouvements/{i}/annuler", headers=h, json={"motif": "essai termine"})
    assert joindre(client, h, f"/api/mouvements/{i}/piece").status_code == 400
    assert all(x["id_mouvement"] != i for x in client.get("/api/mouvements?sans_justificatif=true&limit=500", headers=h).json())


def vente_sur_bon(client, h, ref, nom):
    cat = categorie(client, h, nom, bon=True)["id_categorie"]
    cli = client.post("/api/clients", headers=h, json={"nom_client": f"Client {nom}"}).json()["id_client"]
    c = client.post("/api/commandes", headers=h, json={"type_commande": "BON_COMMANDE", "sens": "CLIENT", "date_commande": str(date.today()),
                    "date_paiement_prevue": str(date.today() + timedelta(days=9)), "montant": "40000", "id_client": cli, "id_categorie": cat})
    assert c.status_code == 201, c.text
    return cat, c.json()


def encaisser(client, h, ref, commande):
    r = client.post(f"/api/commandes/{commande['id_commande']}/encaisser", headers=h,
                    json={"id_compte": ref["caisse"]["id_compte"], "id_mode": ref["mode"], "date_mouvement": str(date.today())})
    assert r.status_code == 201, r.text
    liste = client.get("/api/mouvements?statut=BROUILLON&limit=500", headers=h).json()
    return next(x for x in liste if x["id_commande"] == commande["id_commande"])


def test_document_du_bon_suffit(client, h, ref):
    cat, c = vente_sur_bon(client, h, ref, "Ventes document")
    direct = client.post("/api/mouvements", headers=h, json={"date_mouvement": str(date.today()), "libelle": "Vente directe", "montant": "1000",
                         "type_mouvement": "ENCAISSEMENT", "id_compte": ref["caisse"]["id_compte"], "id_categorie": cat, "id_mode": ref["mode"]})
    assert direct.status_code == 400 and "bon de commande client" in direct.json()["detail"]
    joindre(client, h, f"/api/commandes/{c['id_commande']}/document")
    m = encaisser(client, h, ref, c)
    assert m["justificatif"] == "COMMANDE"
    assert client.post(f"/api/mouvements/{m['id_mouvement']}/valider", headers=h).status_code == 200


def test_document_de_la_facture_suffit_et_bon_protege(client, h, ref):
    cat, c = vente_sur_bon(client, h, ref, "Ventes facture")
    f = client.post("/api/factures", headers=h, json={"type_facture": "CREANCE", "date_facture": str(date.today()), "date_echeance": c["date_paiement_prevue"],
                    "montant": "40000", "id_client": c["id_client"], "id_commande": c["id_commande"]}).json()
    refus = client.post(f"/api/commandes/{c['id_commande']}/annuler", headers=h, json={"motif": "essai termine"})
    assert refus.status_code == 400 and "facture" in refus.json()["detail"]
    m = client.post(f"/api/factures/{f['id_facture']}/paiements", headers=h, json={"date_mouvement": str(date.today()), "montant": "40000",
                    "id_compte": ref["caisse"]["id_compte"], "id_mode": ref["mode"], "id_categorie": cat}).json()
    assert m["justificatif"] is None
    joindre(client, h, f"/api/factures/{f['id_facture']}/document")
    assert client.post(f"/api/mouvements/{m['id_mouvement']}/valider", headers=h).json()["justificatif"] == "FACTURE"


def test_categorie_devenue_vente_apres_la_saisie(client, h, ref):
    c = categorie(client, h, "Prestations a surveiller")
    m = saisir(client, h, ref, c["id_categorie"])
    joindre(client, h, f"/api/mouvements/{m['id_mouvement']}/piece")
    r = client.put(f"/api/categories/{c['id_categorie']}", headers=h, json={"libelle_categorie": c["libelle_categorie"], "nature": "RECETTE", "exige_bon_commande": True})
    assert r.status_code == 200, r.text
    r = client.post(f"/api/mouvements/{m['id_mouvement']}/valider", headers=h)
    assert r.status_code == 400 and "bon de commande client" in r.json()["detail"]
