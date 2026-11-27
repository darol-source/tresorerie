"""Previsions recurrentes : generation sur 12 mois, sans doublon, modification, arret."""
import uuid
from datetime import date, timedelta
from decimal import Decimal


def D(x):
    return Decimal(str(x))


def occurrences(client, h, id_rec, statut="PREVU"):
    liste = client.get("/api/previsions", params={"statut": statut}, headers=h).json()
    return [p for p in liste if p["id_recurrence"] == id_rec]


def creer(client, h, **kw):
    corps = {"libelle": "Salaires " + uuid.uuid4().hex[:5], "type_prevision": "DECAISSEMENT", "montant": "2500000", "frequence": "MENSUEL",
             "jour_du_mois": 28, "date_debut": date.today().isoformat(), **kw}
    r = client.post("/api/previsions-recurrentes", json=corps, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def test_cree_une_prevision_par_mois_sur_12_mois(client, h):
    rec = creer(client, h)
    prev = occurrences(client, h, rec["id_recurrence"])
    assert 12 <= len(prev) <= 13
    assert all(p["date_prevue"] >= date.today().isoformat() and D(p["montant"]) == D("2500000") for p in prev)
    assert len({p["date_prevue"][:7] for p in prev}) == len(prev)  # une seule par mois
    assert rec["nb_a_venir"] == len(prev)


def test_pas_de_doublon_quand_on_recharge(client, h):
    rec = creer(client, h)
    n = len(occurrences(client, h, rec["id_recurrence"]))
    client.get("/api/previsions-recurrentes", headers=h)
    client.get("/api/previsions/solde", headers=h)
    assert len(occurrences(client, h, rec["id_recurrence"])) == n


def test_alimente_le_solde_previsionnel(client, h):
    avant = client.get("/api/previsions/solde", params={"jusqua": (date.today() + timedelta(days=100)).isoformat()}, headers=h).json()
    rec = creer(client, h, montant="1000000")
    apres = client.get("/api/previsions/solde", params={"jusqua": (date.today() + timedelta(days=100)).isoformat()}, headers=h).json()
    limite = (date.today() + timedelta(days=100)).isoformat()
    attendu = sum(D(p["montant"]) for p in occurrences(client, h, rec["id_recurrence"]) if p["date_prevue"] <= limite)
    assert attendu > 0
    assert D(apres["total_decaissements"]) - D(avant["total_decaissements"]) == attendu


def test_modifier_le_montant_met_a_jour_les_mois_futurs(client, h):
    rec = creer(client, h)
    corps = {k: rec[k] for k in ("libelle", "type_prevision", "frequence", "jour_du_mois", "date_debut", "date_fin")}
    r = client.put(f"/api/previsions-recurrentes/{rec['id_recurrence']}", json={**corps, "montant": "3000000"}, headers=h)
    assert r.status_code == 200, r.text
    assert {D(p["montant"]) for p in occurrences(client, h, rec["id_recurrence"])} == {D("3000000")}


def test_changer_le_jour_recalcule_les_dates(client, h):
    rec = creer(client, h)
    corps = {k: rec[k] for k in ("libelle", "type_prevision", "montant", "frequence", "date_debut", "date_fin")}
    r = client.put(f"/api/previsions-recurrentes/{rec['id_recurrence']}", json={**corps, "jour_du_mois": 5}, headers=h)
    assert r.status_code == 200, r.text
    jours = {int(p["date_prevue"][8:]) for p in occurrences(client, h, rec["id_recurrence"])}
    assert jours == {5}


def test_mois_annule_a_la_main_nest_pas_regenere(client, h):
    rec = creer(client, h)
    prev = occurrences(client, h, rec["id_recurrence"])
    client.put(f"/api/previsions/{prev[2]['id_prevision']}/annuler", headers=h)
    client.get("/api/previsions-recurrentes", headers=h)
    assert len(occurrences(client, h, rec["id_recurrence"])) == len(prev) - 1


def test_arreter_annule_les_previsions_futures(client, h):
    rec = creer(client, h)
    r = client.post(f"/api/previsions-recurrentes/{rec['id_recurrence']}/arreter", headers=h)
    assert r.status_code == 200 and r.json()["actif"] is False
    client.get("/api/previsions-recurrentes", headers=h)
    assert occurrences(client, h, rec["id_recurrence"]) == []


def test_jour_31_devient_le_dernier_jour_des_mois_courts(client, h):
    rec = creer(client, h, jour_du_mois=31)
    for p in occurrences(client, h, rec["id_recurrence"]):
        annee, mois = int(p["date_prevue"][:4]), int(p["date_prevue"][5:7])
        suivant = date(annee + (mois == 12), mois % 12 + 1, 1)
        assert date.fromisoformat(p["date_prevue"]) <= suivant - timedelta(days=1)
        assert (suivant - date.fromisoformat(p["date_prevue"])).days >= 1


# ------------------------------------------------------------------ lien avec les budgets
def categorie_depense(client, h):
    r = client.post("/api/categories", json={"libelle_categorie": "Test engage " + uuid.uuid4().hex[:6], "nature": "DEPENSE"}, headers=h)
    assert r.status_code in (200, 201), r.text
    return r.json()["id_categorie"]


def budget_de(client, h, id_categorie):
    return [b for b in client.get("/api/budgets", headers=h).json() if b["id_categorie"] == id_categorie][0]


def prevision(client, h, id_categorie, montant, type_prevision="DECAISSEMENT"):
    return client.post("/api/previsions", json={"type_prevision": type_prevision, "date_prevue": (date.today() + timedelta(days=1)).isoformat(),
                                                "montant": montant, "libelle": "test budget", "id_categorie": id_categorie}, headers=h)


def test_recurrence_transmet_sa_categorie_aux_mois(client, h):
    cat = categorie_depense(client, h)
    rec = creer(client, h, id_categorie=cat)
    assert rec["id_categorie"] == cat
    assert {p["id_categorie"] for p in occurrences(client, h, rec["id_recurrence"])} == {cat}


def test_categorie_de_nature_incoherente_refusee(client, h):
    cat = categorie_depense(client, h)
    assert prevision(client, h, cat, "1000", "ENCAISSEMENT").status_code == 400


def test_budget_engage_compte_les_previsions_et_alerte_avant_depassement(client, h):
    cat = categorie_depense(client, h)
    debut = date.today().replace(day=1).isoformat()
    r = client.post("/api/budgets", json={"id_categorie": cat, "montant_previsionnel": "1000000", "periode": "ANNUEL", "date_debut": debut}, headers=h)
    assert r.status_code == 201, r.text
    assert prevision(client, h, cat, "300000").status_code == 201
    b = budget_de(client, h, cat)
    assert D(b["depenses_reelles"]) == 0 and D(b["depenses_prevues"]) == D("300000") and D(b["engage"]) == D("300000")
    assert D(b["engage_restant"]) == D("700000") and b["risque_depassement"] is False and b["etat"] == "RESPECTE"
    gros = prevision(client, h, cat, "800000").json()
    b = budget_de(client, h, cat)
    assert D(b["engage"]) == D("1100000") and b["risque_depassement"] is True and b["etat"] == "RESPECTE"
    client.put(f"/api/previsions/{gros['id_prevision']}/annuler", headers=h)
    assert budget_de(client, h, cat)["risque_depassement"] is False
