"""Regularisation d'un ecart de rapprochement : operation d'ajustement (excedent = recette, manquant = depense)."""
from datetime import date
from decimal import Decimal


def D(x):
    return Decimal(str(x))


def rapprochement(client, h, ref, delta):
    """Cree un rapprochement dont l'ecart vaut `delta` (solde reel = solde comptable + delta)."""
    base = client.post("/api/rapprochements", json={"id_compte": ref["caisse"]["id_compte"], "date_rapprochement": date.today().isoformat(), "solde_reference": "0"}, headers=h).json()
    comptable = D(base["solde_comptable"])
    r = client.post("/api/rapprochements", json={"id_compte": ref["caisse"]["id_compte"], "date_rapprochement": date.today().isoformat(),
                                                 "solde_reference": str(comptable + D(delta))}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def operation(client, h, ref_op):
    return [m for m in client.get("/api/mouvements", params={"q": ref_op}, headers=h).json() if m["reference_paiement"] == ref_op][0]


def test_excedent_devient_une_recette_a_valider(client, h, ref):
    r = rapprochement(client, h, ref, "5000")
    assert r["anomalie"] is True and D(r["ecart"]) == D("5000")
    out = client.post(f"/api/rapprochements/{r['id_rapprochement']}/regulariser", json={}, headers=h)
    assert out.status_code == 201, out.text
    assert out.json()["ajustement_statut"] == "BROUILLON" and out.json()["id_mouvement_ajustement"]
    mv = operation(client, h, f"AJUST-R{r['id_rapprochement']}")
    assert mv["type_mouvement"] == "ENCAISSEMENT" and D(mv["montant"]) == D("5000") and mv["date_mouvement"] == date.today().isoformat()
    assert client.post(f"/api/rapprochements/{r['id_rapprochement']}/regulariser", json={}, headers=h).status_code == 400      # une seule regularisation
    # une fois validee, le solde comptable rejoint le solde reel : un nouveau rapprochement ne montre plus d'ecart
    assert client.post(f"/api/mouvements/{mv['id_mouvement']}/valider", headers=h).status_code == 200
    comptable = D(r["solde_comptable"]) + D("5000")
    nouveau = client.post("/api/rapprochements", json={"id_compte": ref["caisse"]["id_compte"], "date_rapprochement": date.today().isoformat(),
                                                       "solde_reference": str(comptable)}, headers=h).json()
    assert D(nouveau["ecart"]) == 0
    # l'ecart etant regularise, la validation du rapprochement n'exige plus de justification
    assert client.post(f"/api/rapprochements/{r['id_rapprochement']}/valider", json={}, headers=h).status_code == 200


def test_manquant_devient_une_depense_et_peut_etre_refaite_apres_annulation(client, h, ref):
    r = rapprochement(client, h, ref, "-3000")
    out = client.post(f"/api/rapprochements/{r['id_rapprochement']}/regulariser", json={"commentaire": "billet manquant"}, headers=h)
    assert out.status_code == 201, out.text
    assert out.json()["commentaire"] == "billet manquant"
    mv = operation(client, h, f"AJUST-R{r['id_rapprochement']}")
    assert mv["type_mouvement"] == "DECAISSEMENT" and D(mv["montant"]) == D("3000")
    assert client.post(f"/api/mouvements/{mv['id_mouvement']}/annuler", json={"motif": "ajustement erron\u00e9"}, headers=h).status_code == 200
    assert client.post(f"/api/rapprochements/{r['id_rapprochement']}/regulariser", json={}, headers=h).status_code == 201   # nouvel ajustement possible


def test_rien_a_regulariser_sans_ecart(client, h, ref):
    r = rapprochement(client, h, ref, "0")
    assert r["anomalie"] is False
    assert client.post(f"/api/rapprochements/{r['id_rapprochement']}/regulariser", json={}, headers=h).status_code == 400
