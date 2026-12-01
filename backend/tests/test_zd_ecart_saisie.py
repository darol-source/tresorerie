"""Saisie d'un ecart de rapprochement depuis le formulaire des recettes et depenses."""
from datetime import date, timedelta

from test_r_regularisation import D, rapprochement


def proposition(client, h, r, **params):
    liste = client.get("/api/rapprochements/ecarts", params=params, headers=h).json()
    return next((p for p in liste if p["id_rapprochement"] == r["id_rapprochement"]), None)


def corps(p, **changes):
    base = {k: p[k] for k in ("date_mouvement", "libelle", "montant", "type_mouvement", "id_compte", "id_categorie", "id_mode",
                              "reference_paiement", "id_rapprochement")}
    return {**base, **changes}


def test_la_liste_propose_les_ecarts_du_bon_sens(client, h, ref):
    r = rapprochement(client, h, ref, "7000")
    p = proposition(client, h, r, type_mouvement="ENCAISSEMENT")
    assert D(p["montant"]) == 7000 and p["id_compte"] == ref["caisse"]["id_compte"] and p["reference_paiement"] == f"AJUST-R{r['id_rapprochement']}"
    assert proposition(client, h, r, type_mouvement="DECAISSEMENT") is None


def test_les_valeurs_doivent_correspondre_a_l_ecart(client, h, ref):
    r = rapprochement(client, h, ref, "-2500")
    p = proposition(client, h, r)
    faux = [{"id_rapprochement": None}, {"montant": "2000"}, {"id_compte": ref["banque"]["id_compte"], "id_mode": None},
            {"date_mouvement": (date.today() - timedelta(days=1)).isoformat()}, {"id_categorie": next(c["id_categorie"] for c in client.get("/api/categories", headers=h).json()
                                  if c["libelle_categorie"].startswith("Écart") and c["nature"] == "RECETTE")}]
    for changes in faux:
        c = corps(p, **changes)
        if c["id_mode"] is None:
            c["id_mode"] = next(m["id_mode"] for m in client.get("/api/modes-paiement", headers=h).json() if m["libelle_mode"] == "VIREMENT")
        assert client.post("/api/mouvements", json=c, headers=h).status_code == 400, changes


def test_saisie_liee_puis_modification_et_annulation(client, h, ref):
    r = rapprochement(client, h, ref, "4000")
    p = proposition(client, h, r)
    mv = client.post("/api/mouvements", json=corps(p), headers=h)
    assert mv.status_code == 201, mv.text
    mv = mv.json()
    assert mv["id_rapprochement"] == r["id_rapprochement"]
    detail = client.get(f"/api/rapprochements/{r['id_rapprochement']}", headers=h).json()["rapprochement"]
    assert detail["ajustement_reference"] == mv["reference"] and detail["ajustement_statut"] == "BROUILLON"
    assert proposition(client, h, r) is None                                                     # il n'est plus propose...
    assert proposition(client, h, r, id_mouvement=mv["id_mouvement"])                            # ... sauf a l'operation qui le porte
    assert client.post("/api/mouvements", json=corps(p, reference_paiement="AUTRE-1"), headers=h).status_code == 400
    m = client.put(f"/api/mouvements/{mv['id_mouvement']}", json=corps(p, libelle="Billet retrouvé"), headers=h)
    assert m.status_code == 200 and m.json()["id_rapprochement"] == r["id_rapprochement"], m.text
    # changer de categorie detache l'ecart, qui est de nouveau propose
    autre = client.put(f"/api/mouvements/{mv['id_mouvement']}", headers=h, json=corps(
        p, id_categorie=next(c["id_categorie"] for c in client.get("/api/categories", headers=h).json()
                             if c["nature"] == "RECETTE" and c["actif"] and not c["exige_bon_commande"] and not c["reservee_reglement"]
                             and not c["libelle_categorie"].startswith("Écart")), id_rapprochement=None))
    assert autre.status_code == 200 and autre.json()["id_rapprochement"] is None, autre.text
    assert proposition(client, h, r)
    retour = client.put(f"/api/mouvements/{mv['id_mouvement']}", json=corps(p), headers=h)
    assert retour.status_code == 200 and retour.json()["id_rapprochement"] == r["id_rapprochement"]
    assert client.post(f"/api/mouvements/{mv['id_mouvement']}/annuler", json={"motif": "erreur de saisie"}, headers=h).status_code == 200
    assert proposition(client, h, r)


def test_le_caissier_ne_regularise_pas(client, h, ha, ref):
    roles = {x["libelle_role"]: x["id_role"] for x in client.get("/api/roles", headers=ha).json()}
    client.post("/api/utilisateurs", json={"nom": "Ecart", "prenom": "Caisse", "email": "caisse.ecart@tresorerie.mg",
                                           "mot_de_passe": "Motdepasse1", "id_role": roles["CAISSIER"]}, headers=ha)
    tok = client.post("/api/auth/login", data={"username": "caisse.ecart@tresorerie.mg", "password": "Motdepasse1"}).json()["access_token"]
    r = rapprochement(client, h, ref, "1500")
    p = proposition(client, h, r)
    rep = client.post("/api/mouvements", json=corps(p), headers={"Authorization": f"Bearer {tok}"})
    assert rep.status_code == 403
