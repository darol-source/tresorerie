"""Un fournisseur peut aussi etre un client : les deux fiches sont reliees, chacune garde ses factures."""
import uuid
from datetime import date, timedelta


def nom():
    return "Societe " + uuid.uuid4().hex[:6]


def client_neuf(client, h, n=None):
    r = client.post("/api/clients", json={"nom_client": n or nom(), "email": "contact@exemple.mg", "telephone": "0340000000"}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def fournisseur_neuf(client, h, n=None):
    r = client.post("/api/fournisseurs", json={"nom_fournisseur": n or nom()}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def test_un_client_devient_aussi_fournisseur(client, h):
    c = client_neuf(client, h)
    assert c["id_fournisseur_lie"] is None and c["fournisseur_lie_nom"] is None

    r = client.post(f"/api/clients/{c['id_client']}/creer-fournisseur", headers=h)
    assert r.status_code == 201, r.text
    lie = r.json()
    assert lie["id_fournisseur_lie"] and lie["fournisseur_lie_nom"] == c["nom_client"]

    # la fiche fournisseur existe, reprend les coordonnees et pointe vers le client
    f = next(x for x in client.get("/api/fournisseurs", headers=h).json() if x["id_fournisseur"] == lie["id_fournisseur_lie"])
    assert f["id_client_lie"] == c["id_client"] and f["client_lie_nom"] == c["nom_client"]
    assert f["email"] == "contact@exemple.mg" and f["telephone"] == "0340000000"

    # un client ne peut etre relie qu'a un seul fournisseur
    assert client.post(f"/api/clients/{c['id_client']}/creer-fournisseur", headers=h).status_code == 409


def test_un_fournisseur_devient_aussi_client(client, h):
    f = fournisseur_neuf(client, h)
    r = client.post(f"/api/fournisseurs/{f['id_fournisseur']}/creer-client", headers=h)
    assert r.status_code == 201, r.text
    assert r.json()["id_client_lie"] and r.json()["client_lie_nom"] == f["nom_fournisseur"]
    c = next(x for x in client.get("/api/clients", headers=h).json() if x["id_client"] == r.json()["id_client_lie"])
    assert c["id_fournisseur_lie"] == f["id_fournisseur"]
    assert client.post(f"/api/fournisseurs/{f['id_fournisseur']}/creer-client", headers=h).status_code == 409


def test_lier_deux_fiches_existantes_et_delier(client, h):
    c, f = client_neuf(client, h), fournisseur_neuf(client, h)
    r = client.put(f"/api/clients/{c['id_client']}/lier-fournisseur", json={"id_fournisseur": f["id_fournisseur"]}, headers=h)
    assert r.status_code == 200 and r.json()["id_fournisseur_lie"] == f["id_fournisseur"]

    # un fournisseur deja lie ne peut pas l'etre a un second client ; un fournisseur inconnu est refuse
    c2 = client_neuf(client, h)
    assert client.put(f"/api/clients/{c2['id_client']}/lier-fournisseur", json={"id_fournisseur": f["id_fournisseur"]}, headers=h).status_code == 409
    assert client.put(f"/api/clients/{c2['id_client']}/lier-fournisseur", json={"id_fournisseur": 99999999}, headers=h).status_code == 404

    # delier conserve les deux fiches
    r = client.put(f"/api/clients/{c['id_client']}/delier-fournisseur", headers=h)
    assert r.status_code == 200 and r.json()["id_fournisseur_lie"] is None
    assert any(x["id_fournisseur"] == f["id_fournisseur"] and x["id_client_lie"] is None for x in client.get("/api/fournisseurs", headers=h).json())
    assert client.put(f"/api/clients/{c2['id_client']}/lier-fournisseur", json={"id_fournisseur": f["id_fournisseur"]}, headers=h).status_code == 200


def test_modifier_une_fiche_ne_casse_pas_le_lien(client, h):
    c = client_neuf(client, h)
    lie = client.post(f"/api/clients/{c['id_client']}/creer-fournisseur", headers=h).json()
    r = client.put(f"/api/clients/{c['id_client']}", json={"nom_client": c["nom_client"], "email": "nouveau@exemple.mg"}, headers=h)
    assert r.status_code == 200 and r.json()["id_fournisseur_lie"] == lie["id_fournisseur_lie"]


def test_la_meme_entreprise_porte_une_creance_et_une_dette(client, h):
    """Les factures restent rattachees au bon role : creance cote client, dette cote fournisseur."""
    c = client_neuf(client, h)
    lie = client.post(f"/api/clients/{c['id_client']}/creer-fournisseur", headers=h).json()
    jour = date.today()
    cr = client.post("/api/factures", json={"type_facture": "CREANCE", "date_facture": str(jour), "date_echeance": str(jour + timedelta(days=30)),
                                            "montant": "500000", "id_client": c["id_client"]}, headers=h)
    assert cr.status_code == 201, cr.text
    cat = client.post("/api/categories", json={"libelle_categorie": "Achat " + uuid.uuid4().hex[:6], "nature": "DEPENSE"}, headers=h).json()
    dt = client.post("/api/factures", json={"type_facture": "DETTE", "date_facture": str(jour), "date_echeance": str(jour + timedelta(days=30)),
                                            "montant": "200000", "id_fournisseur": lie["id_fournisseur_lie"], "id_categorie": cat["id_categorie"]}, headers=h)
    assert dt.status_code == 201, dt.text
    assert cr.json()["id_fournisseur"] is None and dt.json()["id_client"] is None
