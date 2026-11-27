"""Reference du paiement (Mvola, Orange Money, Airtel Money, banque) : obligatoire pour une recette hors especes, unique, recherchable."""
import uuid


def modes(client, h):
    return {m["libelle_mode"]: m["id_mode"] for m in client.get("/api/modes-paiement", headers=h).json()}


def recette(ref, id_mode, reference=None, montant="10000"):
    corps = {"date_mouvement": "2026-11-09", "libelle": "vente", "montant": montant, "type_mouvement": "ENCAISSEMENT",
             "id_compte": ref["caisse"]["id_compte"], "id_categorie": ref["cats"]["Ventes"], "id_mode": id_mode}
    if reference is not None:
        corps["reference_paiement"] = reference
    return corps


def test_especes_sans_reference_reste_possible(client, h, ref):
    m = modes(client, h)
    r = client.post("/api/mouvements", json=recette(ref, m["ESPECES"]), headers=h)
    assert r.status_code == 201, r.text
    assert r.json()["reference_paiement"] is None


def test_mobile_money_exige_une_reference(client, h, ref):
    m = modes(client, h)
    r = client.post("/api/mouvements", json=recette(ref, m["MOBILE_MONEY"]), headers=h)
    assert r.status_code == 400 and "reference" in r.json()["detail"].lower()
    r = client.post("/api/mouvements", json=recette(ref, m["MOBILE_MONEY"], "   "), headers=h)
    assert r.status_code == 400  # une reference faite d'espaces equivaut a une reference absente


def test_reference_enregistree_nettoyee_et_recherchable(client, h, ref):
    m = modes(client, h)
    code = "MV" + uuid.uuid4().hex[:8].upper()
    r = client.post("/api/mouvements", json=recette(ref, m["MOBILE_MONEY"], f"  {code}  "), headers=h)
    assert r.status_code == 201, r.text
    assert r.json()["reference_paiement"] == code
    trouves = client.get("/api/mouvements", params={"q": code[:6]}, headers=h).json()
    assert [x["reference_paiement"] for x in trouves] == [code]


def test_reference_deja_utilisee_refusee_sauf_si_annulee(client, h, ref):
    m = modes(client, h)
    code = "BNI" + uuid.uuid4().hex[:8].upper()
    premiere = client.post("/api/mouvements", json=recette(ref, m["VIREMENT"], code), headers=h).json()
    r = client.post("/api/mouvements", json=recette(ref, m["VIREMENT"], code.lower()), headers=h)
    assert r.status_code == 400 and premiere["reference"] in r.json()["detail"]
    client.post(f"/api/mouvements/{premiere['id_mouvement']}/annuler", json={"motif": "doublon de saisie"}, headers=h)
    assert client.post("/api/mouvements", json=recette(ref, m["VIREMENT"], code), headers=h).status_code == 201


def test_modification_conserve_sa_propre_reference(client, h, ref):
    m = modes(client, h)
    code = "OM" + uuid.uuid4().hex[:8].upper()
    mv = client.post("/api/mouvements", json=recette(ref, m["MOBILE_MONEY"], code), headers=h).json()
    r = client.put(f"/api/mouvements/{mv['id_mouvement']}", json=recette(ref, m["MOBILE_MONEY"], code, montant="25000"), headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["reference_paiement"] == code and float(r.json()["montant"]) == 25000
