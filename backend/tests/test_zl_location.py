"""Location : contrat signe obligatoire avant tout encaissement, paiement en une fois ou loyers mensuels, previsions."""
from datetime import date, timedelta

from app.services.previsions_recurrentes import ajouter_mois

PDF = b"%PDF-1.4 contrat"
PNG = b"\x89PNG\r\n\x1a\n contrat photographie"


def test_location(client, h, ref):
    cat = next(c for c in client.get("/api/categories", headers=h).json() if c["locative"])
    assert (cat["libelle_categorie"], cat["nature"], cat["exige_bon_commande"]) == ("Locatif", "RECETTE", True)
    assert client.put(f"/api/categories/{cat['id_categorie']}", headers=h, json={**cat, "exige_bon_commande": False}).status_code == 400
    cli = client.post("/api/clients", headers=h, json={"nom_client": "Locataire"}).json()["id_client"]
    jour = date.today()
    base = {"type_commande": "BON_COMMANDE", "id_client": cli, "description": "Groupe electrogene", "date_commande": str(jour),
            "date_debut": str(jour), "date_fin": str(jour + timedelta(days=365))}
    prevu = lambda: float(client.get(f"/api/previsions/solde?granularite=mois&jusqua={jour + timedelta(days=400)}", headers=h).json()["total_encaissements"])
    avant = prevu()

    # une location ne se saisit pas comme une commande de vente
    r = client.post("/api/commandes", headers=h, json={"type_commande": "BON_COMMANDE", "sens": "CLIENT", "date_commande": str(jour),
                    "date_paiement_prevue": str(jour), "montant": "100", "id_client": cli, "id_categorie": cat["id_categorie"]})
    assert r.status_code == 400, r.text

    r = client.post("/api/locations", headers=h, json={**base, "numero_document": "CTR-1", "montant": "300000",
                    "date_paiement_prevue": str(jour + timedelta(days=5))})
    assert r.status_code == 201, r.text
    c = r.json()
    assert c["location"]["mode"] == "UNE_FOIS" and prevu() == avant + 300000
    assert client.post("/api/locations", headers=h, json={**base, "numero_document": "ctr-1", "montant": "1",
                       "date_paiement_prevue": str(jour)}).status_code == 400
    i = c["id_commande"]
    assert i not in [x["id_commande"] for x in client.get("/api/commandes?sens=CLIENT", headers=h).json()]
    assert i in [x["id_commande"] for x in client.get("/api/commandes?sens=CLIENT&location=true", headers=h).json()]

    paie = {"id_compte": ref["caisse"]["id_compte"], "id_mode": ref["mode"], "date_mouvement": str(jour)}
    r = client.post(f"/api/commandes/{i}/encaisser", headers=h, json=paie)
    assert r.status_code == 400 and "contrat" in r.json()["detail"], r.text
    url = f"/api/mouvements/reglements?type_mouvement=ENCAISSEMENT&id_categorie={cat['id_categorie']}"
    assert [x["sans_contrat"] for x in client.get(url, headers=h).json() if x["id_commande"] == i] == [True]
    r = client.post(f"/api/commandes/{i}/document", headers=h, files={"fichier": ("c.png", PNG, "image/png")})
    assert r.status_code == 200 and r.json()["a_document"], r.text
    corps = {"date_mouvement": str(jour), "libelle": "Location", "montant": "300000", "type_mouvement": "ENCAISSEMENT",
             "id_compte": ref["caisse"]["id_compte"], "id_categorie": ref["cats"]["Autres recettes"], "id_mode": ref["mode"], "id_commande": i}
    assert client.post("/api/mouvements", headers=h, json=corps).status_code == 400          # autre categorie
    assert client.post("/api/mouvements", headers=h, json={**corps, "id_categorie": cat["id_categorie"], "id_commande": None}).status_code == 400
    r = client.post("/api/mouvements", headers=h, json={**corps, "id_categorie": cat["id_categorie"]})
    assert r.status_code == 201, r.text
    assert r.json()["justificatif"] == "COMMANDE"
    assert client.post(f"/api/mouvements/{r.json()['id_mouvement']}/valider", headers=h).status_code == 200
    assert prevu() == avant

    # loyers mensuels : un projet est hors previsions ; confirme, sa creance porte un plan
    premier = jour + timedelta(days=3)
    mensuel = {**base, "numero_document": "CTR-2", "type_commande": "DEVIS", "mode": "PAR_MOIS", "loyer": "100000", "nb_mensualites": 6,
               "date_premiere_echeance": str(premier)}
    proche = lambda: float(client.get(f"/api/previsions/solde?jusqua={jour + timedelta(days=10)}&inclure_devis=true", headers=h).json()["total_encaissements"])
    avant_proche = proche()
    r = client.post("/api/locations", headers=h, json=mensuel)
    assert r.status_code == 201, r.text
    m = r.json()
    assert float(m["montant"]) == 600000 and m["date_paiement_prevue"] == str(ajouter_mois(premier, 5)) and prevu() == avant
    assert proche() == avant_proche + 100000                                               # le premier loyer seulement a sa date
    r = client.post(f"/api/commandes/{m['id_commande']}/confirmer", headers=h)
    assert r.status_code == 200, r.text
    f = next(x for x in client.get("/api/factures?type_facture=CREANCE", headers=h).json() if x["id_commande"] == m["id_commande"])
    assert f["location"] and len(f["echeances"]) == 6 and prevu() == avant + 600000

    payer = {"date_mouvement": str(jour), "montant": "100000", "id_compte": ref["caisse"]["id_compte"], "id_mode": ref["mode"],
             "id_categorie": cat["id_categorie"]}
    r = client.post(f"/api/factures/{f['id_facture']}/paiements", headers=h, json=payer)
    assert r.status_code == 400 and "contrat" in r.json()["detail"], r.text
    assert client.post(f"/api/commandes/{m['id_commande']}/document", headers=h, files={"fichier": ("c.pdf", PDF, "application/pdf")}).status_code == 200
    r = client.post(f"/api/factures/{f['id_facture']}/paiements", headers=h, json={**payer, "id_categorie": ref["cats"]["Autres recettes"]})
    assert r.status_code == 400, r.text
    r = client.post(f"/api/factures/{f['id_facture']}/paiements", headers=h, json=payer)
    assert r.status_code == 201, r.text
    r2 = client.post(f"/api/commandes/{m['id_commande']}/annuler", headers=h, json={"motif": "essai"})
    assert r2.status_code == 400 and "loyers" in r2.json()["detail"], r2.text
    assert client.post(f"/api/mouvements/{r.json()['id_mouvement']}/annuler", headers=h, json={"motif": "erreur"}).status_code == 200
    r = client.post(f"/api/commandes/{m['id_commande']}/annuler", headers=h, json={"motif": "client parti"})
    assert r.status_code == 200, r.text
    assert prevu() == avant

    # contrat signe sans document : signale dans « A traiter »
    client.post("/api/locations", headers=h, json={**base, "numero_document": "CTR-3", "montant": "50000", "date_paiement_prevue": str(jour)})
    groupes = {g["cle"]: g for g in client.get("/api/a-traiter", headers=h).json()["groupes"]}
    assert "CTR-3" in str(groupes["contrats"]) and "CTR-3" in str(groupes["locations"]) and "CTR-3" not in str(groupes["commandes-clients"])
    trouve = client.get("/api/recherche?q=CTR-3", headers=h).json()
    assert "locations" in str(trouve)


def test_locations_dans_les_previsions(client, h, ref):
    cat = next(c for c in client.get("/api/categories", headers=h).json() if c["locative"])["id_categorie"]
    cli = client.post("/api/clients", headers=h, json={"nom_client": "Locataire previsions"}).json()["id_client"]
    jour = date.today()
    fin = jour + timedelta(days=400)
    lire = lambda extra="": client.get(f"/api/previsions/solde?jusqua={fin}{extra}", headers=h).json()
    avant = lire()
    base = {"type_commande": "BON_COMMANDE", "id_client": cli, "description": "Salle", "date_commande": str(jour), "date_debut": str(jour),
            "date_fin": str(jour + timedelta(days=200)), "mode": "PAR_MOIS", "loyer": "1000", "nb_mensualites": 3,
            "date_premiere_echeance": str(jour + timedelta(days=2))}
    assert client.post("/api/locations", headers=h, json={**base, "numero_document": "PREV-L"}).status_code == 201
    assert client.post("/api/locations", headers=h, json={**base, "numero_document": "PREV-P", "type_commande": "DEVIS", "loyer": "500"}).status_code == 201
    assert client.post("/api/previsions", headers=h, json={"type_prevision": "ENCAISSEMENT", "date_prevue": str(jour + timedelta(days=9)),
                       "montant": "77", "libelle": "Location estimee", "id_categorie": cat}).status_code == 201
    for devis, ajout in (("", 3077), ("&inclure_devis=true", 4577)):
        s = lire(devis)
        miennes = [x for x in s["locations"]["lignes"] if x["numero"] in ("PREV-L", "PREV-P") or x["objet"] == "Location estimee"]
        assert len(miennes) == 7
        assert sum(float(x["montant"]) for x in miennes if x["comptee"]) == ajout
    s = lire()
    # le detail correspond exactement a ce que les totaux ont gagne
    assert float(s["total_encaissements"]) - float(avant["total_encaissements"]) == float(s["locations"]["total"]) - float(avant["locations"]["total"]) == 3077
    assert {x["nature"] for x in s["locations"]["lignes"] if x["numero"] == "PREV-L"} == {"LOYER"}
    assert all(x["sans_contrat"] for x in s["locations"]["lignes"] if x["numero"] == "PREV-L")
