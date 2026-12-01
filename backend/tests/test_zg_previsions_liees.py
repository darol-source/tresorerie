"""Une depense payee ne doit pas rester dans le solde previsionnel : question a la saisie, realisation a la validation, doublons."""
from datetime import date, timedelta

JOUR = date.today()


def categorie(client, h, nom):
    r = client.post("/api/categories", headers=h, json={"libelle_categorie": nom, "nature": "DEPENSE"})
    assert r.status_code == 201, r.text
    return r.json()["id_categorie"]


def prevoir(client, h, cat, montant="2000", dans=3, libelle="Loyer lie", type_="DECAISSEMENT"):
    r = client.post("/api/previsions", headers=h, json={"type_prevision": type_, "date_prevue": str(JOUR + timedelta(days=dans)),
                                                        "montant": montant, "libelle": libelle, "id_categorie": cat})
    assert r.status_code == 201, r.text
    return r.json()["id_prevision"]


def alimenter(client, h, ref):
    r = client.post("/api/mouvements", headers=h, json={"date_mouvement": str(JOUR), "libelle": "Apport liens", "montant": "10000000", "type_mouvement": "ENCAISSEMENT",
                                                        "id_compte": ref["caisse"]["id_compte"], "id_categorie": ref["cats"]["Autres recettes"], "id_mode": ref["mode"]})
    assert client.post(f"/api/mouvements/{r.json()['id_mouvement']}/valider", headers=h).status_code == 200


def corps(ref, cat, montant="2000", **plus):
    return {"date_mouvement": str(JOUR), "libelle": "Paiement lie", "montant": montant, "type_mouvement": "DECAISSEMENT",
            "id_compte": ref["caisse"]["id_compte"], "id_categorie": cat, "id_mode": ref["mode"], **plus}


def saisir(client, h, ref, cat, montant="2000", **plus):
    r = client.post("/api/mouvements", headers=h, json=corps(ref, cat, montant, **plus))
    assert r.status_code == 201, r.text
    return r.json()


def lire(client, h, id_prevision):
    return next(p for p in client.get("/api/previsions", headers=h).json() if p["id_prevision"] == id_prevision)


def proposees(client, h, cat, montant="2000", **plus):
    r = client.get("/api/previsions/correspondances", headers=h, params={"type_mouvement": "DECAISSEMENT", "id_categorie": cat,
                                                                         "date_mouvement": str(JOUR), "montant": montant, **plus})
    assert r.status_code == 200, r.text
    return r.json()


def attendu(client, h):
    return float(client.get("/api/previsions/solde", headers=h).json()["solde_previsionnel"])


def test_reservation_puis_realisation_a_la_validation(client, h, ref):
    alimenter(client, h, ref)
    cat = categorie(client, h, "Lien loyer")
    p = prevoir(client, h, cat)
    assert [x["id_prevision"] for x in proposees(client, h, cat)["previsions"]] == [p]
    avant = attendu(client, h)
    mv = saisir(client, h, ref, cat, reponse_prevision=p)
    assert mv["prevision_liee"]["id_prevision"] == p
    assert attendu(client, h) == avant  # en attente : rien ne change
    assert lire(client, h, p)["reservee_par"] == mv["reference"]
    # reservee : ni proposee a une autre saisie, ni prise, ni annulee
    assert proposees(client, h, cat)["previsions"] == []
    assert proposees(client, h, cat, id_mouvement=mv["id_mouvement"])["reponse"] == p
    assert client.post("/api/mouvements", headers=h, json=corps(ref, cat, reponse_prevision=p)).status_code == 400
    assert client.put(f"/api/previsions/{p}/annuler", headers=h).status_code == 400
    v = client.post(f"/api/mouvements/{mv['id_mouvement']}/valider", headers=h)
    assert v.status_code == 200 and v.json()["prevision_liee"] is None
    assert lire(client, h, p)["statut"] == "REALISE" and lire(client, h, p)["id_mouvement"] == mv["id_mouvement"]
    assert attendu(client, h) == avant  # le solde actuel a baisse d'autant que la prevision : pas de double comptage
    client.post(f"/api/mouvements/{mv['id_mouvement']}/annuler", headers=h, json={"motif": "erreur"})
    assert lire(client, h, p)["statut"] == "PREVU" and lire(client, h, p)["reservee_par"] is None
    client.put(f"/api/previsions/{p}/annuler", headers=h)


def test_refus_modification_et_reponse_aucune(client, h, ref):
    cat = categorie(client, h, "Lien refus")
    p = prevoir(client, h, cat)
    mv = saisir(client, h, ref, cat, reponse_prevision=p)
    client.post(f"/api/mouvements/{mv['id_mouvement']}/annuler", headers=h, json={"motif": "refus"})
    assert lire(client, h, p)["statut"] == "PREVU" and lire(client, h, p)["reservee_par"] is None
    mv = saisir(client, h, ref, cat, reponse_prevision=p)
    autre = categorie(client, h, "Lien autre")
    r = client.put(f"/api/mouvements/{mv['id_mouvement']}", headers=h, json=corps(ref, autre))  # la categorie change : lien oublie
    assert r.status_code == 200 and r.json()["prevision_liee"] is None
    assert lire(client, h, p)["reservee_par"] is None
    r = client.put(f"/api/mouvements/{mv['id_mouvement']}", headers=h, json=corps(ref, cat, reponse_prevision=p))
    assert r.json()["prevision_liee"]["id_prevision"] == p
    r = client.put(f"/api/mouvements/{mv['id_mouvement']}", headers=h, json=corps(ref, cat))  # sans nouvelle reponse : conservee
    assert r.json()["prevision_liee"]["id_prevision"] == p
    r = client.put(f"/api/mouvements/{mv['id_mouvement']}", headers=h, json=corps(ref, cat, reponse_prevision=0))
    assert r.json()["prevision_liee"] is None
    client.post(f"/api/mouvements/{mv['id_mouvement']}/valider", headers=h)
    assert lire(client, h, p)["statut"] == "PREVU"
    assert mv["id_mouvement"] not in [d["mouvement"]["id_mouvement"] for d in client.get("/api/previsions/doublons", headers=h).json()]
    client.put(f"/api/previsions/{p}/annuler", headers=h)


def test_paiement_partiel(client, h, ref):
    cat = categorie(client, h, "Lien salaires")
    p = prevoir(client, h, cat, "5000", libelle="Salaires lies")
    mv = saisir(client, h, ref, cat, "1500", reponse_prevision=p)
    client.post(f"/api/mouvements/{mv['id_mouvement']}/valider", headers=h)
    restes = [x for x in client.get("/api/previsions?statut=PREVU", headers=h).json() if x["id_categorie"] == cat]
    assert [float(x["montant"]) for x in restes] == [3500] and float(lire(client, h, p)["montant"]) == 1500
    q = restes[0]["id_prevision"]
    mv = saisir(client, h, ref, cat, "3000", reponse_prevision=q, solder_prevision=True)
    client.post(f"/api/mouvements/{mv['id_mouvement']}/valider", headers=h)
    assert not [x for x in client.get("/api/previsions?statut=PREVU", headers=h).json() if x["id_categorie"] == cat]


def test_doublons_a_confirmer(client, h, ref):
    cat = categorie(client, h, "Lien doublon")
    p = prevoir(client, h, cat, "900", libelle="Eau liee")
    mv = saisir(client, h, ref, cat, "900")  # saisie sans reponse (assistant, ancienne saisie)
    client.post(f"/api/mouvements/{mv['id_mouvement']}/valider", headers=h)
    trouve = {d["mouvement"]["id_mouvement"]: [x["id_prevision"] for x in d["previsions"]] for d in client.get("/api/previsions/doublons", headers=h).json()}
    assert trouve[mv["id_mouvement"]] == [p]
    groupe = next(g for g in client.get("/api/a-traiter", headers=h).json()["groupes"] if g["cle"] == "doublons")
    assert groupe["nombre"] >= 1
    avant = attendu(client, h)
    r = client.post(f"/api/previsions/doublons/{mv['id_mouvement']}", headers=h, json={"id_prevision": p})
    assert r.status_code == 204, r.text
    assert attendu(client, h) == avant + 900 and lire(client, h, p)["statut"] == "REALISE"
    assert client.post(f"/api/previsions/doublons/{mv['id_mouvement']}", headers=h, json={}).status_code == 400
    p2 = prevoir(client, h, cat, "900", libelle="Eau liee 2")
    mv2 = saisir(client, h, ref, cat, "900")
    client.post(f"/api/mouvements/{mv2['id_mouvement']}/valider", headers=h)
    assert client.post(f"/api/previsions/doublons/{mv2['id_mouvement']}", headers=h, json={"id_prevision": None}).status_code == 204
    assert mv2["id_mouvement"] not in [d["mouvement"]["id_mouvement"] for d in client.get("/api/previsions/doublons", headers=h).json()]
    assert lire(client, h, p2)["statut"] == "PREVU"
    client.put(f"/api/previsions/{p2}/annuler", headers=h)


def test_recurrence_modifiee_ou_arretee_garde_l_echeance_en_paiement(client, h, ref):
    cat = categorie(client, h, "Lien recurrence")
    jour = min((JOUR + timedelta(days=2)).day, 28)
    regle = {"libelle": "Gardiennage lie", "type_prevision": "DECAISSEMENT", "montant": "700", "id_categorie": cat, "jour_du_mois": jour, "date_debut": str(JOUR)}
    rec = client.post("/api/previsions-recurrentes", headers=h, json=regle)
    assert rec.status_code == 201, rec.text
    idr = rec.json()["id_recurrence"]

    def lignes():
        return [x for x in client.get("/api/previsions", headers=h).json() if x["id_recurrence"] == idr]

    premiere = proposees(client, h, cat, "700")["previsions"][0]["id_prevision"]
    mv = saisir(client, h, ref, cat, "700", reponse_prevision=premiere)
    r = client.put(f"/api/previsions-recurrentes/{idr}", headers=h, json={**regle, "jour_du_mois": 1 if jour != 1 else 2})
    assert r.status_code == 200, r.text
    assert lire(client, h, premiere)["reservee_par"] == mv["reference"]
    mois = [x["date_prevue"][:7] for x in lignes()]
    assert len(mois) == len(set(mois))
    assert client.post(f"/api/previsions-recurrentes/{idr}/arreter", headers=h).status_code == 200
    assert lire(client, h, premiere)["statut"] == "PREVU"
    client.post(f"/api/mouvements/{mv['id_mouvement']}/annuler", headers=h, json={"motif": "refus"})
    assert lire(client, h, premiere)["statut"] == "ANNULE"
