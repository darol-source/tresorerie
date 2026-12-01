"""Numero et document de la facture reelle : facultatifs, modifiables, sans doublon par tiers."""
from datetime import date, timedelta

PDF = b"%PDF-1.4 facture"
PNG = b"\x89PNG\r\n\x1a\n image"


def dette(client, h, fournisseur, categorie, **extra):
    jour = str(date.today())
    return client.post("/api/factures", headers=h, json={"type_facture": "DETTE", "date_facture": jour, "date_echeance": str(date.today() + timedelta(days=30)),
                                                         "montant": "120000", "id_fournisseur": fournisseur, "id_categorie": categorie, **extra})


def test_numero_et_document(client, h):
    cat = client.post("/api/categories", headers=h, json={"libelle_categorie": "Charges facture reelle", "nature": "DEPENSE"}).json()["id_categorie"]
    a = client.post("/api/fournisseurs", headers=h, json={"nom_fournisseur": "Reel A"}).json()["id_fournisseur"]
    b = client.post("/api/fournisseurs", headers=h, json={"nom_fournisseur": "Reel B"}).json()["id_fournisseur"]
    sans = dette(client, h, a, cat)
    assert sans.status_code == 201, sans.text
    assert sans.json()["numero_reel"] is None and sans.json()["a_document"] is False
    avec = dette(client, h, a, cat, numero_reel="  FA/2026/001 ").json()
    assert avec["numero_reel"] == "FA/2026/001"
    # meme numero refuse pour le meme tiers, accepte pour un autre
    assert dette(client, h, a, cat, numero_reel="fa/2026/001").status_code == 400
    assert dette(client, h, b, cat, numero_reel="FA/2026/001").status_code == 201
    i = sans.json()["id_facture"]
    url = f"/api/factures/{i}/numero-reel"
    assert client.put(url, headers=h, json={"numero_reel": "FA/2026/001"}).status_code == 400
    assert client.put(url, headers=h, json={"numero_reel": "x" * 61}).status_code == 422
    assert client.put(url, headers=h, json={"numero_reel": "FA/2026/002"}).json()["numero_reel"] == "FA/2026/002"
    assert client.put(url, headers=h, json={"numero_reel": "FA/2026/002"}).status_code == 200  # inchange
    journal = client.get("/api/journal?limit=20", headers=h).json()
    assert "(vide) → FA/2026/002" in str(journal)
    trouve = client.get("/api/recherche?q=FA/2026/002", headers=h).json()
    assert any(x["type"] == "Dette" and x["detail"].startswith("FA/2026/002") for x in trouve)
    assert client.get("/api/rapports/factures/export?format=xlsx", headers=h).status_code == 200
    # document : PDF ou image, reconnu au contenu, non remplacable
    doc = f"/api/factures/{i}/document"
    assert client.get(doc, headers=h).status_code == 404
    assert client.post(doc, headers=h, files={"fichier": ("f.pdf", b"texte", "application/pdf")}).status_code == 400
    r = client.post(doc, headers=h, files={"fichier": ("f.png", PNG, "image/png")})
    assert r.status_code == 200 and r.json()["a_document"] is True and r.json()["numero_reel"] == "FA/2026/002"
    assert client.post(doc, headers=h, files={"fichier": ("f.pdf", PDF, "application/pdf")}).status_code == 400
    recu = client.get(doc, headers=h)
    assert recu.content == PNG and recu.headers["content-type"] == "image/png"
    # effacer le numero ; il redevient disponible
    assert client.put(url, headers=h, json={"numero_reel": " "}).json()["numero_reel"] is None
    assert dette(client, h, a, cat, numero_reel="FA/2026/002").status_code == 201
    # une facture annulee libere son numero et ne se modifie plus
    client.post(f"/api/factures/{avec['id_facture']}/annuler", headers=h, json={"motif": "essai termine"})
    assert dette(client, h, a, cat, numero_reel="FA/2026/001").status_code == 201
    assert client.put(f"/api/factures/{avec['id_facture']}/numero-reel", headers=h, json={"numero_reel": "Z"}).status_code == 400
    liste = client.get("/api/factures?type_facture=DETTE", headers=h).json()
    assert next(f for f in liste if f["id_facture"] == i)["a_document"] is True
