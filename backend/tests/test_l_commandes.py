"""Devis et bons de commande : prevision automatique, devis exclus par defaut, pas de double comptage avec les factures."""
import uuid
from datetime import date, timedelta
from decimal import Decimal


def D(x):
    return Decimal(str(x))


def prevu(client, h, **params):
    r = client.get("/api/previsions/solde", params={"jusqua": (date.today() + timedelta(days=60)).isoformat(), **params}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def nouveau_tiers(client, h, chemin, cle):
    r = client.post(chemin, json={cle: "Tiers " + uuid.uuid4().hex[:6]}, headers=h)
    assert r.status_code in (200, 201), r.text
    return r.json()


def commande(client, h, tiers, sens="CLIENT", type_commande="BON_COMMANDE", montant="1000000", jours=10, id_categorie=None):
    cle = "id_client" if sens == "CLIENT" else "id_fournisseur"
    if id_categorie is None and sens == "CLIENT":
        id_categorie = categorie(client, h, "RECETTE", exige=True)["id_categorie"]   # un bon client porte une categorie de vente
    r = client.post("/api/commandes", json={
        "type_commande": type_commande, "sens": sens, "numero_document": "N" + uuid.uuid4().hex[:5],
        "date_commande": date.today().isoformat(), "date_paiement_prevue": (date.today() + timedelta(days=jours)).isoformat(),
        "montant": montant, cle: tiers[cle], **({"id_categorie": id_categorie} if id_categorie else {})}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def test_bon_de_commande_client_entre_dans_les_previsions(client, h):
    avant = prevu(client, h)
    c = nouveau_tiers(client, h, "/api/clients", "nom_client")
    commande(client, h, c)
    apres = prevu(client, h)
    assert D(apres["total_encaissements"]) - D(avant["total_encaissements"]) == D("1000000")
    assert D(apres["total_decaissements"]) == D(avant["total_decaissements"])


def test_bon_de_commande_fournisseur_est_un_decaissement(client, h):
    avant = prevu(client, h)
    f = nouveau_tiers(client, h, "/api/fournisseurs", "nom_fournisseur")
    commande(client, h, f, sens="FOURNISSEUR", montant="250000", id_categorie=categorie(client, h, "DEPENSE", exige=True)["id_categorie"])
    apres = prevu(client, h)
    assert D(apres["total_decaissements"]) - D(avant["total_decaissements"]) == D("250000")


def test_devis_exclu_par_defaut_puis_confirme(client, h):
    c = nouveau_tiers(client, h, "/api/clients", "nom_client")
    base = prevu(client, h)
    d = commande(client, h, c, type_commande="DEVIS", montant="400000")
    sans = prevu(client, h)
    assert D(sans["total_encaissements"]) == D(base["total_encaissements"])  # devis non compte
    assert D(sans["commandes"]["devis_exclus"]["encaissements"]) - D(base["commandes"]["devis_exclus"]["encaissements"]) == D("400000")
    avec = prevu(client, h, inclure_devis="true")
    assert D(avec["total_encaissements"]) - D(base["total_encaissements"]) == D("400000")
    r = client.post(f"/api/commandes/{d['id_commande']}/confirmer", headers=h)
    assert r.status_code == 200 and r.json()["type_commande"] == "BON_COMMANDE"
    assert D(prevu(client, h)["total_encaissements"]) - D(base["total_encaissements"]) == D("400000")


def test_facturation_partielle_sans_double_comptage(client, h):
    c = nouveau_tiers(client, h, "/api/clients", "nom_client")
    cmd = commande(client, h, c, montant="1000000", jours=10)
    total = D(prevu(client, h)["total_encaissements"])
    r = client.post("/api/factures", json={
        "type_facture": "CREANCE", "date_facture": date.today().isoformat(), "date_echeance": (date.today() + timedelta(days=12)).isoformat(),
        "montant": "400000", "id_client": c["id_client"], "id_commande": cmd["id_commande"]}, headers=h)
    assert r.status_code == 201, r.text
    # 400 000 passent de la commande a la facture : le total prevu ne change pas
    assert D(prevu(client, h)["total_encaissements"]) == total
    lue = [x for x in client.get("/api/commandes", params={"sens": "CLIENT"}, headers=h).json() if x["id_commande"] == cmd["id_commande"]][0]
    assert D(lue["montant_facture"]) == D("400000") and D(lue["reste_a_facturer"]) == D("600000") and lue["statut_facturation"] == "PARTIELLE"
    # annuler la facture rend la part a la commande
    client.post(f"/api/factures/{r.json()['id_facture']}/annuler", json={"motif": "erreur de saisie"}, headers=h)
    lue = [x for x in client.get("/api/commandes", params={"sens": "CLIENT"}, headers=h).json() if x["id_commande"] == cmd["id_commande"]][0]
    assert D(lue["reste_a_facturer"]) == D("1000000")


def test_facture_refusee_si_depasse_le_reste_ou_si_devis(client, h):
    c = nouveau_tiers(client, h, "/api/clients", "nom_client")
    corps = lambda cmd, montant: {"type_facture": "CREANCE", "date_facture": date.today().isoformat(), "date_echeance": date.today().isoformat(),
                                  "montant": montant, "id_client": c["id_client"], "id_commande": cmd["id_commande"]}
    devis = commande(client, h, c, type_commande="DEVIS", montant="100000")
    assert client.post("/api/factures", json=corps(devis, "100000"), headers=h).status_code == 400
    bon = commande(client, h, c, montant="100000")
    assert client.post("/api/factures", json=corps(bon, "100001"), headers=h).status_code == 400
    assert client.post("/api/factures", json=corps(bon, "100000"), headers=h).status_code == 201


def test_commande_annulee_sort_des_previsions(client, h):
    c = nouveau_tiers(client, h, "/api/clients", "nom_client")
    base = D(prevu(client, h)["total_encaissements"])
    cmd = commande(client, h, c, montant="300000")
    assert D(prevu(client, h)["total_encaissements"]) - base == D("300000")
    r = client.post(f"/api/commandes/{cmd['id_commande']}/annuler", json={"motif": "client desiste"}, headers=h)
    assert r.status_code == 200 and r.json()["statut_facturation"] == "ANNULEE"
    assert D(prevu(client, h)["total_encaissements"]) == base


def test_tiers_obligatoire_et_coherent(client, h):
    r = client.post("/api/commandes", json={"type_commande": "BON_COMMANDE", "sens": "CLIENT", "date_commande": date.today().isoformat(),
                                            "date_paiement_prevue": date.today().isoformat(), "montant": "1000"}, headers=h)
    assert r.status_code == 422


# ------------------------------------------------------------------ lien avec les budgets et les notifications
def categorie(client, h, nature, exige=False):
    r = client.post("/api/categories", json={"libelle_categorie": f"Test {nature} " + uuid.uuid4().hex[:6], "nature": nature, "exige_bon_commande": exige}, headers=h)
    assert r.status_code in (200, 201), r.text
    return r.json()


def budget_de(client, h, id_categorie):
    return [b for b in client.get("/api/budgets", headers=h).json() if b["id_categorie"] == id_categorie][0]


def test_commande_fournisseur_alimente_lengage_du_budget(client, h):
    cat = categorie(client, h, "DEPENSE", exige=True)
    debut = date.today().replace(day=1).isoformat()
    assert client.post("/api/budgets", json={"id_categorie": cat["id_categorie"], "montant_previsionnel": "1000000", "periode": "ANNUEL", "date_debut": debut}, headers=h).status_code == 201
    f = nouveau_tiers(client, h, "/api/fournisseurs", "nom_fournisseur")
    bon = commande(client, h, f, sens="FOURNISSEUR", montant="400000", id_categorie=cat["id_categorie"])
    b = budget_de(client, h, cat["id_categorie"])
    assert D(b["depenses_commandes"]) == D("400000") and D(b["engage"]) == D("400000")
    commande(client, h, f, sens="FOURNISSEUR", type_commande="DEVIS", montant="100000", id_categorie=cat["id_categorie"])
    assert D(budget_de(client, h, cat["id_categorie"])["engage"]) == D("400000")  # un devis ne compte pas
    # facturer 150 000 : 250 000 restent sur la commande, 150 000 passent a la facture -> toujours 400 000 engages
    r = client.post("/api/factures", json={"type_facture": "DETTE", "date_facture": date.today().isoformat(),
                                           "date_echeance": (date.today() + timedelta(days=5)).isoformat(), "montant": "150000",
                                           "id_fournisseur": f["id_fournisseur"], "id_commande": bon["id_commande"]}, headers=h)
    assert r.status_code == 201, r.text
    assert D(budget_de(client, h, cat["id_categorie"])["engage"]) == D("400000")


def test_categorie_de_commande_doit_correspondre_au_sens(client, h):
    recette = categorie(client, h, "RECETTE")
    f = nouveau_tiers(client, h, "/api/fournisseurs", "nom_fournisseur")
    r = client.post("/api/commandes", json={"type_commande": "BON_COMMANDE", "sens": "FOURNISSEUR", "date_commande": date.today().isoformat(),
                                            "date_paiement_prevue": date.today().isoformat(), "montant": "1000",
                                            "id_fournisseur": f["id_fournisseur"], "id_categorie": recette["id_categorie"]}, headers=h)
    assert r.status_code == 400


def test_notification_budget_a_surveiller(client, h):
    cat = categorie(client, h, "DEPENSE", exige=True)
    debut = date.today().replace(day=1).isoformat()
    client.post("/api/budgets", json={"id_categorie": cat["id_categorie"], "montant_previsionnel": "500000", "periode": "ANNUEL", "date_debut": debut}, headers=h)
    f = nouveau_tiers(client, h, "/api/fournisseurs", "nom_fournisseur")
    commande(client, h, f, sens="FOURNISSEUR", montant="800000", id_categorie=cat["id_categorie"])
    assert budget_de(client, h, cat["id_categorie"])["risque_depassement"] is True
    notifs = client.get("/api/notifications", headers=h).json()
    liste = notifs if isinstance(notifs, list) else notifs.get("notifications", notifs.get("items", []))
    assert any(n["type_notification"] == "BUDGET_A_SURVEILLER" and cat["libelle_categorie"] in n["message"] for n in liste)
