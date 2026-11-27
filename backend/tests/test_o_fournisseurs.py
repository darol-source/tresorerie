"""Achats : une dette naît d'un bon de commande fournisseur ; categories exigeant un bon ; reglement en une fois ; avertissement budget."""
import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest


def D(x):
    return Decimal(str(x))


@pytest.fixture
def regle(monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "dette_sur_commande", True)


def fournisseur_neuf(client, h):
    r = client.post("/api/fournisseurs", json={"nom_fournisseur": "Fournisseur " + uuid.uuid4().hex[:6]}, headers=h)
    assert r.status_code in (200, 201), r.text
    return r.json()


def categorie(client, h, exige=False):
    r = client.post("/api/categories", json={"libelle_categorie": "Achat test " + uuid.uuid4().hex[:6], "nature": "DEPENSE", "exige_bon_commande": exige}, headers=h)
    assert r.status_code in (200, 201), r.text
    return r.json()


def bon(client, h, f, montant, id_categorie=None, type_commande="BON_COMMANDE", jours=30):
    id_categorie = id_categorie or categorie(client, h, exige=True)["id_categorie"]   # un bon fournisseur porte toujours une categorie d'achat
    corps = {"type_commande": type_commande, "sens": "FOURNISSEUR", "numero_document": "BCF" + uuid.uuid4().hex[:6],
             "date_commande": date.today().isoformat(), "date_paiement_prevue": (date.today() + timedelta(days=jours)).isoformat(),
             "montant": str(montant), "id_fournisseur": f["id_fournisseur"]}
    corps["id_categorie"] = id_categorie
    r = client.post("/api/commandes", json=corps, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def dette(client, h, f, cmd, montant, echeance=None):
    return client.post("/api/factures", json={
        "type_facture": "DETTE", "date_facture": date.today().isoformat(), "id_fournisseur": f["id_fournisseur"], "id_commande": cmd["id_commande"],
        "date_echeance": echeance or cmd["date_paiement_prevue"], "montant": str(montant)}, headers=h)


def modes(client, h):
    return {m["libelle_mode"]: m["id_mode"] for m in client.get("/api/modes-paiement", headers=h).json()}


def depense_libre(client, h, ref, id_categorie, montant="1000"):
    return client.post("/api/mouvements", json={
        "date_mouvement": date.today().isoformat(), "libelle": "achat", "montant": montant, "type_mouvement": "DECAISSEMENT",
        "id_compte": ref["caisse"]["id_compte"], "id_categorie": id_categorie, "id_mode": modes(client, h)["ESPECES"]}, headers=h)


def test_dette_sans_bon_refusee(client, h, regle):
    f = fournisseur_neuf(client, h)
    r = client.post("/api/factures", json={"type_facture": "DETTE", "date_facture": date.today().isoformat(), "date_echeance": date.today().isoformat(),
                                           "montant": "1000", "id_fournisseur": f["id_fournisseur"]}, headers=h)
    assert r.status_code == 400 and "bon de commande" in r.json()["detail"]


def test_une_seule_dette_par_bon_sur_la_totalite(client, h, regle):
    f = fournisseur_neuf(client, h)
    cmd = bon(client, h, f, 3_000_000)
    assert dette(client, h, f, cmd, 1_000_000).status_code == 400                                         # pas de dette partielle
    assert dette(client, h, f, cmd, 3_000_000, echeance=(date.today() + timedelta(days=90)).isoformat()).status_code == 400   # apres la date prevue
    assert dette(client, h, f, cmd, 3_000_000).status_code == 201
    assert dette(client, h, f, cmd, 3_000_000).status_code == 400                                         # une seule dette par bon


def test_un_devis_fournisseur_ne_donne_pas_de_dette(client, h, regle):
    f = fournisseur_neuf(client, h)
    devis = bon(client, h, f, 500_000, type_commande="DEVIS")
    r = dette(client, h, f, devis, 500_000)
    assert r.status_code == 400 and "devis" in r.json()["detail"].lower()


def test_categorie_exigeant_un_bon(client, h, ref, regle):
    cat = categorie(client, h, exige=True)
    assert cat["exige_bon_commande"] is True
    refus = depense_libre(client, h, ref, cat["id_categorie"])
    assert refus.status_code == 400 and "bon de commande" in refus.json()["detail"]
    libre = categorie(client, h, exige=False)
    assert depense_libre(client, h, ref, libre["id_categorie"]).status_code == 201                         # autres categories : inchangees
    # via une dette issue d'un bon
    f = fournisseur_neuf(client, h)
    cmd = bon(client, h, f, 800_000, id_categorie=cat["id_categorie"])
    d = dette(client, h, f, cmd, 800_000)
    assert d.status_code == 201, d.text
    p = client.post(f"/api/factures/{d.json()['id_facture']}/paiements", json={
        "date_mouvement": date.today().isoformat(), "montant": "800000", "id_compte": ref["caisse"]["id_compte"],
        "id_mode": modes(client, h)["ESPECES"], "id_categorie": cat["id_categorie"]}, headers=h)
    assert p.status_code == 201, p.text


def test_decaisser_regle_le_bon_en_une_fois(client, h, ref, regle):
    cat = categorie(client, h, exige=True)
    f = fournisseur_neuf(client, h)
    cmd = bon(client, h, f, 600_000, id_categorie=cat["id_categorie"])
    corps = {"id_compte": ref["caisse"]["id_compte"], "id_mode": modes(client, h)["ESPECES"]}
    r = client.post(f"/api/commandes/{cmd['id_commande']}/decaisser", json=corps, headers=h)
    assert r.status_code == 201, r.text
    assert r.json()["recette_enregistree"] is True
    assert client.post(f"/api/commandes/{cmd['id_commande']}/decaisser", json=corps, headers=h).status_code == 400   # un seul reglement
    mv = client.get("/api/mouvements", params={"q": cmd["numero_document"]}, headers=h).json()[0]
    assert mv["type_mouvement"] == "DECAISSEMENT" and D(mv["montant"]) == D("600000") and mv["id_fournisseur"] == f["id_fournisseur"]
    assert client.post(f"/api/commandes/{cmd['id_commande']}/encaisser", json=corps, headers=h).status_code == 400   # sens client seulement


def test_decaisser_refuse_si_une_dette_existe(client, h, ref, regle):
    cat = categorie(client, h, exige=True)
    f = fournisseur_neuf(client, h)
    cmd = bon(client, h, f, 400_000, id_categorie=cat["id_categorie"])
    assert dette(client, h, f, cmd, 400_000).status_code == 201
    corps = {"id_compte": ref["caisse"]["id_compte"], "id_mode": modes(client, h)["ESPECES"]}
    assert client.post(f"/api/commandes/{cmd['id_commande']}/decaisser", json=corps, headers=h).status_code == 400


def test_avertissement_quand_le_bon_depasse_le_budget(client, h):
    cat = categorie(client, h, exige=True)
    debut = date.today().replace(day=1).isoformat()
    assert client.post("/api/budgets", json={"id_categorie": cat["id_categorie"], "montant_previsionnel": "1000000", "periode": "ANNUEL", "date_debut": debut}, headers=h).status_code == 201
    f = fournisseur_neuf(client, h)
    sous = bon(client, h, f, 400_000, id_categorie=cat["id_categorie"])
    assert sous["avertissement"] is None
    trop = bon(client, h, f, 900_000, id_categorie=cat["id_categorie"])
    assert trop["avertissement"] and "depasse" in trop["avertissement"]


def dette_directe(client, h, f, id_categorie, montant="250000"):
    corps = {"type_facture": "DETTE", "date_facture": date.today().isoformat(), "date_echeance": date.today().isoformat(),
             "montant": montant, "id_fournisseur": f["id_fournisseur"]}
    if id_categorie:
        corps["id_categorie"] = id_categorie
    return client.post("/api/factures", json=corps, headers=h)


def test_dette_directe_seulement_hors_achat(client, h, regle):
    f = fournisseur_neuf(client, h)
    ordinaire, achat = categorie(client, h, exige=False), categorie(client, h, exige=True)
    ok = dette_directe(client, h, f, ordinaire["id_categorie"])
    assert ok.status_code == 201, ok.text
    assert ok.json()["id_categorie"] == ordinaire["id_categorie"]
    refus = dette_directe(client, h, f, achat["id_categorie"])
    assert refus.status_code == 400 and "bon de commande" in refus.json()["detail"]
    assert dette_directe(client, h, f, None).status_code == 400                      # categorie obligatoire pour une dette directe


def test_dette_issue_dun_bon_porte_la_categorie_dachat(client, h, regle):
    f = fournisseur_neuf(client, h)
    achat = categorie(client, h, exige=True)
    cmd = bon(client, h, f, 700_000, id_categorie=achat["id_categorie"])
    d = dette(client, h, f, cmd, 700_000)
    assert d.status_code == 201 and d.json()["id_categorie"] == achat["id_categorie"]


def test_bon_fournisseur_exige_une_categorie_dachat(client, h, regle):
    f = fournisseur_neuf(client, h)
    base = {"type_commande": "BON_COMMANDE", "sens": "FOURNISSEUR", "date_commande": date.today().isoformat(),
            "date_paiement_prevue": date.today().isoformat(), "montant": "1000", "id_fournisseur": f["id_fournisseur"]}
    assert client.post("/api/commandes", json=base, headers=h).status_code == 400                                    # sans categorie
    ordinaire = categorie(client, h, exige=False)
    r = client.post("/api/commandes", json={**base, "id_categorie": ordinaire["id_categorie"]}, headers=h)
    assert r.status_code == 400 and "achat" in r.json()["detail"]                                                   # categorie ordinaire refusee
