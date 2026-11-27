"""Echeancier : mode UNE_FOIS (paiements partiels permis) ou PAR_MOIS (plan de mensualites), accorde par DG ou RF."""
import uuid
from datetime import date, timedelta
from decimal import Decimal

from app.services.previsions_recurrentes import ajouter_mois


def D(x):
    return Decimal(str(x))


def client_neuf(client, h):
    r = client.post("/api/clients", json={"nom_client": "Client " + uuid.uuid4().hex[:6]}, headers=h)
    assert r.status_code in (200, 201), r.text
    return r.json()


def creance(client, headers, c, montant="300000", **plan):
    corps = {"type_facture": "CREANCE", "date_facture": date.today().isoformat(), "date_echeance": (date.today() + timedelta(days=30)).isoformat(),
             "montant": montant, "id_client": c["id_client"], **plan}
    return client.post("/api/factures", json=corps, headers=headers)


def par_mois(nb=3, premiere=None):
    return {"mode_reglement": "PAR_MOIS", "nb_mensualites": nb, "date_premiere_echeance": (premiere or date.today()).isoformat()}


def lire(client, h, f):
    return [x for x in client.get("/api/factures", params={"type_facture": "CREANCE"}, headers=h).json() if x["id_facture"] == f["id_facture"]][0]


def payer(client, h, ref, f, montant):
    modes = {m["libelle_mode"]: m["id_mode"] for m in client.get("/api/modes-paiement", headers=h).json()}
    p = client.post(f"/api/factures/{f['id_facture']}/paiements", json={
        "date_mouvement": date.today().isoformat(), "montant": str(montant), "id_compte": ref["caisse"]["id_compte"],
        "id_mode": modes["ESPECES"], "id_categorie": ref["cats"]["Ventes"]}, headers=h)
    assert p.status_code == 201, p.text
    return p.json()


def valider_dernier_paiement(client, h, f):
    mv = [m for m in client.get("/api/mouvements", headers=h).json() if m["id_facture"] == f["id_facture"] and m["statut"] == "BROUILLON"][0]
    assert client.post(f"/api/mouvements/{mv['id_mouvement']}/valider", headers=h).status_code == 200


def test_en_une_fois_les_paiements_partiels_restent_permis(client, h, ref):
    f = creance(client, h, client_neuf(client, h)).json()
    assert f["mode_reglement"] == "UNE_FOIS" and f["echeances"] == []
    payer(client, h, ref, f, "100000")                                  # paiement partiel accepte
    valider_dernier_paiement(client, h, f)
    lue = lire(client, h, f)
    assert D(lue["reste"]) == D("200000") and lue["statut_paiement"] == "PARTIELLE"


def test_plan_par_mois_mensualites_egales_et_derniere_ajustee(client, h):
    f = creance(client, h, client_neuf(client, h), montant="100", **par_mois(nb=3))
    assert f.status_code == 201, f.text
    plan = f.json()["echeances"]
    assert [D(e["montant"]) for e in plan] == [D("33.33"), D("33.33"), D("33.34")]                  # total exact
    assert [e["date_echeance"] for e in plan] == [ajouter_mois(date.today(), k).isoformat() for k in range(3)]
    assert f.json()["date_echeance"] == plan[-1]["date_echeance"]                                    # echeance de la facture = derniere mensualite


def test_paiements_imputes_a_la_mensualite_la_plus_ancienne(client, h, ref):
    f = creance(client, h, client_neuf(client, h), montant="300000", **par_mois(nb=3)).json()
    payer(client, h, ref, f, "150000")
    valider_dernier_paiement(client, h, f)
    lue = lire(client, h, f)
    e = lue["echeances"]
    assert D(e[0]["reste"]) == 0 and D(e[1]["paye"]) == D("50000") and D(e[1]["reste"]) == D("50000") and D(e[2]["paye"]) == 0
    assert lue["numero_echeance_courante"] == 2 and D(lue["montant_echeance_courante"]) == D("50000")


def test_les_previsions_comptent_chaque_mensualite_a_sa_date(client, h):
    jusqua = (date.today() + timedelta(days=40)).isoformat()
    avant = D(client.get("/api/previsions/solde", params={"jusqua": jusqua}, headers=h).json()["total_encaissements"])
    f = creance(client, h, client_neuf(client, h), montant="300000", **par_mois(nb=3)).json()
    apres = D(client.get("/api/previsions/solde", params={"jusqua": jusqua}, headers=h).json()["total_encaissements"])
    attendu = sum(D(e["montant"]) for e in f["echeances"] if e["date_echeance"] <= jusqua)
    assert attendu > 0 and attendu < D("300000")                       # pas la totalite d'un coup
    assert apres - avant == attendu


def test_retard_calcule_sur_la_mensualite_impayee(client, h):
    debut = date.today() - timedelta(days=70)
    f = client.post("/api/factures", json={"type_facture": "CREANCE", "date_facture": debut.isoformat(), "date_echeance": debut.isoformat(),
                                           "montant": "300000", "id_client": client_neuf(client, h)["id_client"], **par_mois(nb=3, premiere=debut)}, headers=h)
    assert f.status_code == 201, f.text
    lue = lire(client, h, f.json())
    assert lue["en_retard"] is True and lue["jours_retard"] >= 69                    # 1re mensualite impayee depuis 70 jours
    assert lue["date_echeance_courante"] == debut.isoformat()


def test_plan_incomplet_ou_non_autorise(client, h, ha):
    c = client_neuf(client, h)
    assert creance(client, h, c, mode_reglement="PAR_MOIS").status_code == 400                     # sans nombre ni date
    roles = {x["libelle_role"]: x["id_role"] for x in client.get("/api/roles", headers=ha).json()}
    email = f"caissier.{uuid.uuid4().hex[:6]}@societe.mg"
    client.post("/api/utilisateurs", json={"nom": "T", "prenom": "C", "email": email, "mot_de_passe": "Motdepasse1", "id_role": roles["CAISSIER"]}, headers=ha)
    tok = client.post("/api/auth/login", data={"username": email, "password": "Motdepasse1"}).json()["access_token"]
    caissier = {"Authorization": f"Bearer {tok}"}
    assert creance(client, caissier, c, **par_mois()).status_code == 403                           # facilite : DG ou RF seulement
    assert creance(client, caissier, c).status_code == 201                                         # en une fois : permis
