"""Regle metier : une creance naît toujours d'un bon de commande confirme ; le bon se regle en une fois (Encaisser) ou par creance."""
import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest


def D(x):
    return Decimal(str(x))


@pytest.fixture
def regle(monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "creance_sur_commande", True)


def client_neuf(client, h):
    r = client.post("/api/clients", json={"nom_client": "Client " + uuid.uuid4().hex[:6]}, headers=h)
    assert r.status_code in (200, 201), r.text
    return r.json()


def vente(client, h):
    r = client.post("/api/categories", json={"libelle_categorie": "Vente test " + uuid.uuid4().hex[:6], "nature": "RECETTE", "exige_bon_commande": True}, headers=h)
    assert r.status_code in (200, 201), r.text
    return r.json()["id_categorie"]


def bon(client, h, c, montant, type_commande="BON_COMMANDE", jours=30):
    r = client.post("/api/commandes", json={"id_categorie": vente(client, h), 
        "type_commande": type_commande, "sens": "CLIENT", "numero_document": "BC" + uuid.uuid4().hex[:6],
        "date_commande": date.today().isoformat(), "date_paiement_prevue": (date.today() + timedelta(days=jours)).isoformat(),
        "montant": str(montant), "id_client": c["id_client"]}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def creance(client, h, c, cmd, montant, echeance=None):
    return client.post("/api/factures", json={
        "type_facture": "CREANCE", "date_facture": date.today().isoformat(), "id_client": c["id_client"], "id_commande": cmd["id_commande"],
        "date_echeance": echeance or cmd["date_paiement_prevue"], "montant": str(montant)}, headers=h)


def lire(client, h, cmd):
    return [x for x in client.get("/api/commandes", params={"sens": "CLIENT"}, headers=h).json() if x["id_commande"] == cmd["id_commande"]][0]


def modes(client, h):
    return {m["libelle_mode"]: m["id_mode"] for m in client.get("/api/modes-paiement", headers=h).json()}


def test_creance_sans_bon_de_commande_refusee(client, h, regle):
    c = client_neuf(client, h)
    r = client.post("/api/factures", json={"type_facture": "CREANCE", "date_facture": date.today().isoformat(), "date_echeance": date.today().isoformat(),
                                           "montant": "1000", "id_client": c["id_client"]}, headers=h)
    assert r.status_code == 400 and "bon de commande" in r.json()["detail"]


def test_creance_depuis_un_bon_sur_la_totalite_et_dans_lecheance(client, h, regle):
    c = client_neuf(client, h)
    cmd = bon(client, h, c, 5_000_000)                                                       # aucun seuil : tout bon peut donner une creance
    assert creance(client, h, c, cmd, 2_000_000).status_code == 400                          # pas de creance partielle
    apres = (date.today() + timedelta(days=60)).isoformat()
    assert creance(client, h, c, cmd, 5_000_000, echeance=apres).status_code == 400          # echeance au-dela du bon
    ok = creance(client, h, c, cmd, 5_000_000)
    assert ok.status_code == 201, ok.text
    assert lire(client, h, cmd)["statut_facturation"] == "FACTUREE"


def test_un_devis_ne_donne_pas_de_creance(client, h, regle):
    c = client_neuf(client, h)
    devis = bon(client, h, c, 1_000_000, type_commande="DEVIS")
    r = creance(client, h, c, devis, 1_000_000)
    assert r.status_code == 400 and "devis" in r.json()["detail"].lower()


def test_reglement_en_une_fois_par_encaissement(client, h, ref, regle):
    c = client_neuf(client, h)
    cmd = bon(client, h, c, 1_500_000)
    prevu = lambda: D(client.get("/api/previsions/solde", params={"jusqua": (date.today() + timedelta(days=90)).isoformat()}, headers=h).json()["total_encaissements"])
    avant = prevu()
    corps = {"id_compte": ref["caisse"]["id_compte"], "id_mode": modes(client, h)["ESPECES"], "id_categorie": ref["cats"]["Ventes"]}
    r = client.post(f"/api/commandes/{cmd['id_commande']}/encaisser", json=corps, headers=h)
    assert r.status_code == 201, r.text
    assert r.json()["recette_enregistree"] is True
    assert client.post(f"/api/commandes/{cmd['id_commande']}/encaisser", json=corps, headers=h).status_code == 400   # une seule recette
    assert prevu() == avant                                           # recette a valider : le bon est encore prevu
    mv = [m for m in client.get("/api/mouvements", params={"q": cmd["numero_document"]}, headers=h).json()][0]
    assert D(mv["montant"]) == D("1500000") and mv["statut"] == "BROUILLON"
    assert client.post(f"/api/mouvements/{mv['id_mouvement']}/valider", headers=h).status_code == 200
    lue = lire(client, h, cmd)
    assert lue["statut_facturation"] == "ENCAISSEE" and D(lue["reste_a_facturer"]) == 0 and D(lue["montant_encaisse"]) == D("1500000")
    assert avant - prevu() == D("1500000")                            # sorti des previsions : maintenant dans le solde


def test_encaisser_refuse_si_une_creance_existe(client, h, ref, regle):
    c = client_neuf(client, h)
    cmd = bon(client, h, c, 2_000_000)
    assert creance(client, h, c, cmd, 2_000_000).status_code == 201
    corps = {"id_compte": ref["caisse"]["id_compte"], "id_mode": modes(client, h)["ESPECES"], "id_categorie": ref["cats"]["Ventes"]}
    assert client.post(f"/api/commandes/{cmd['id_commande']}/encaisser", json=corps, headers=h).status_code == 400
