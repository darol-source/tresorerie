"""Ecran « A traiter » (selon le role) et recherche globale."""
from datetime import date, timedelta

from test_r_regularisation import rapprochement


def utilisateur(client, ha, role, email):
    roles = {x["libelle_role"]: x["id_role"] for x in client.get("/api/roles", headers=ha).json()}
    client.post("/api/utilisateurs", json={"nom": "File", "prenom": role, "email": email, "mot_de_passe": "Motdepasse1", "id_role": roles[role]}, headers=ha)
    tok = client.post("/api/auth/login", data={"username": email, "password": "Motdepasse1"}).json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}


def groupes(client, entetes):
    r = client.get("/api/a-traiter", headers=entetes)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["total"] == sum(g["nombre"] for g in d["groupes"] if g["compte"])
    return {g["cle"]: g for g in d["groupes"]}


def test_chaque_role_voit_ce_qui_le_concerne(client, h, ha, ref):
    caisse = utilisateur(client, ha, "CAISSIER", "file.caisse@tresorerie.mg")
    compta = utilisateur(client, ha, "COMPTABLE", "file.compta@tresorerie.mg")
    fournisseur = client.post("/api/fournisseurs", json={"nom_fournisseur": "Zeta Fournitures"}, headers=h).json()
    categorie = next(c["id_categorie"] for c in client.get("/api/categories", headers=h).json()
                     if c["nature"] == "DEPENSE" and c["actif"] and not c["exige_bon_commande"] and not c["reservee_reglement"]
                     and not c["libelle_categorie"].startswith("Écart"))
    dette = client.post("/api/factures", headers=h, json={
        "type_facture": "DETTE", "date_facture": date.today().isoformat(), "date_echeance": (date.today() + timedelta(days=3)).isoformat(),
        "montant": "123456", "id_fournisseur": fournisseur["id_fournisseur"], "id_categorie": categorie})
    assert dette.status_code == 201, dette.text
    mv = client.post("/api/mouvements", headers=caisse, json={
        "date_mouvement": date.today().isoformat(), "libelle": "Achat timbres file", "montant": "1000", "type_mouvement": "DECAISSEMENT",
        "id_compte": ref["caisse"]["id_compte"], "id_categorie": categorie, "id_mode": ref["mode"]})
    assert mv.status_code == 201, mv.text
    rapprochement(client, h, ref, "250")

    dg, c, k = groupes(client, h), groupes(client, caisse), groupes(client, compta)
    assert {"validations", "ecarts", "dettes"} <= set(dg) and "mes-saisies" not in dg
    assert "validations" not in c and "ecarts" not in c and c["mes-saisies"]["compte"] is False and "dettes" in c
    assert "ecarts" in k and set(k) <= {"ecarts"}
    assert client.get("/api/a-traiter", headers=ha).status_code == 403
    # une dette dont le paiement saisi attend la validation n'est plus « a payer »
    avant = dg["dettes"]["nombre"]
    p = client.post(f"/api/factures/{dette.json()['id_facture']}/paiements", headers=caisse, json={
        "date_mouvement": date.today().isoformat(), "montant": "123456", "id_compte": ref["caisse"]["id_compte"], "id_mode": ref["mode"],
        "id_categorie": categorie})
    assert p.status_code == 201, p.text
    assert groupes(client, h).get("dettes", {"nombre": 0})["nombre"] == avant - 1


def test_recherche_par_nom_reference_et_montant(client, h, ha):
    def chercher(q):
        r = client.get("/api/recherche", params={"q": q}, headers=h)
        assert r.status_code == 200, r.text
        return r.json()

    par_nom = chercher("zeta fourn")
    assert {"Fournisseur", "Dette"} <= {x["type"] for x in par_nom}
    dette = next(x for x in par_nom if x["type"] == "Dette")
    assert dette["page"] == "factures-achats" and any(x["cherche"] == dette["cherche"] for x in chercher(dette["cherche"]))
    assert any(x["type"] == "Dette" for x in chercher("123 456"))
    assert any(x["type"] == "Dépense" and x["titre"] == "Achat timbres file" for x in chercher("timbres file"))
    assert chercher("%_") == []                                                         # les jokers sont pris au pied de la lettre
    assert client.get("/api/recherche", params={"q": "a"}, headers=h).status_code == 422
    assert client.get("/api/recherche", params={"q": "zeta"}, headers=ha).status_code == 403
