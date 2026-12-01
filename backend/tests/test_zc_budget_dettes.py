"""Une dette hors achat (sans bon de commande) entre dans l'engage du budget de sa categorie, sans double comptage."""
from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4


def D(v):
    return Decimal(str(v))


def ok(r, code=201):
    assert r.status_code == code, r.text
    return r.json()


def preparer(client, h):
    cat = ok(client.post("/api/categories", json={"libelle_categorie": f"Hors achat {uuid4().hex[:8]}", "nature": "DEPENSE"}, headers=h))
    fo = ok(client.post("/api/fournisseurs", json={"nom_fournisseur": f"Bailleur {uuid4().hex[:8]}"}, headers=h))
    debut = date.today().replace(day=1)
    ok(client.post("/api/budgets", json={"id_categorie": cat["id_categorie"], "montant_previsionnel": "1000000", "periode": "MENSUEL",
                                         "date_debut": debut.isoformat()}, headers=h))
    return cat, fo


def dette(client, h, cat, fo, montant, echeance=None, **plus):
    return ok(client.post("/api/factures", json={"type_facture": "DETTE", "date_facture": date.today().isoformat(),
                                                 "date_echeance": (echeance or date.today()).isoformat(), "montant": montant,
                                                 "id_fournisseur": fo["id_fournisseur"], "id_categorie": cat["id_categorie"], **plus}, headers=h))


def budget(client, h, cat):
    return next(b for b in client.get("/api/budgets", headers=h).json() if b["id_categorie"] == cat["id_categorie"])


def test_dette_directe_engagee_puis_payee_sans_double_comptage(client, h, ref):
    cat, fo = preparer(client, h)
    f = dette(client, h, cat, fo, "1200000")
    b = budget(client, h, cat)
    assert D(b["depenses_dettes"]) == D("1200000") and D(b["engage"]) == D("1200000")
    assert D(b["depenses_reelles"]) == 0 and b["risque_depassement"] and b["etat"] == "RESPECTE"

    caisse = ok(client.post("/api/comptes", json={"libelle_compte": f"Caisse budget {uuid4().hex[:6]}", "type_compte": "CAISSE", "devise": "MGA",
                                                  "solde_initial": "2000000", "date_ouverture": "2020-01-01"}, headers=h))
    mv = ok(client.post(f"/api/factures/{f['id_facture']}/paiements", json={
        "date_mouvement": date.today().isoformat(), "montant": "500000", "id_compte": caisse["id_compte"], "id_mode": ref["mode"],
        "id_categorie": cat["id_categorie"]}, headers=h))
    assert D(budget(client, h, cat)["engage"]) == D("1200000")  # paiement a valider : la dette compte encore en entier
    ok(client.post(f"/api/mouvements/{mv['id_mouvement']}/valider", headers=h), 200)
    b = budget(client, h, cat)
    assert (D(b["depenses_reelles"]), D(b["depenses_dettes"]), D(b["engage"])) == (D("500000"), D("700000"), D("1200000"))


def test_echeance_hors_periode_et_dette_annulee_ignorees(client, h):
    cat, fo = preparer(client, h)
    dette(client, h, cat, fo, "300000", date.today() + timedelta(days=70))
    f = dette(client, h, cat, fo, "200000")
    assert D(budget(client, h, cat)["depenses_dettes"]) == D("200000")
    ok(client.post(f"/api/factures/{f['id_facture']}/annuler", json={"motif": "erreur de saisie"}, headers=h), 200)
    b = budget(client, h, cat)
    assert D(b["depenses_dettes"]) == 0 and D(b["engage"]) == 0


def test_seules_les_mensualites_de_la_periode_comptent(client, h):
    cat, fo = preparer(client, h)
    dette(client, h, cat, fo, "900000", mode_reglement="PAR_MOIS", nb_mensualites=3, date_premiere_echeance=date.today().isoformat())
    assert D(budget(client, h, cat)["depenses_dettes"]) == D("300000")
