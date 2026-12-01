"""Lecture d'un bon de commande PDF (document fabrique pour le test, sur le modele « Commande n° »)."""
import io
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from app.services.lecture_bon import normaliser


def bon(numero="DEV-TST-26.09-0001", titre="Commande", total="276 000,00", condition="30 jours", client="ACME Test", vide=False):
    tampon = io.BytesIO()
    c = canvas.Canvas(tampon, pagesize=A4)
    c.setFont("Helvetica", 9)
    if not vide:
        gauche = ["IMPORTATEUR | GROSSISTE", "Module 12 Zone industrielle", "NIF : 1000000000", "Email : contact@vendeur.mg"]
        droite = [client, "BP 1 ROUTE DU TEST", "achat@acme.mg", "NIF : 3000000000"]
        for i, (g, d) in enumerate(zip(gauche, droite)):
            c.drawString(30, 760 - 14 * i, g)
            c.drawString(390, 760 - 14 * i, d)
        c.drawString(30, 640, f"{titre} n° {numero}")
        c.drawString(30, 620, "Date de commande :")
        c.drawString(340, 620, "Vendeur :")
        c.drawString(30, 606, "23/09/2026 11:29:02")
        c.drawString(32, 560, "[5515] MOQUETTE TEST")
        c.drawString(250, 560, "4,00 unité(s)")
        c.drawString(490, 560, "230 000,00 Ar")
        for i, (libelle, montant) in enumerate((("Montant HT", "230 000,00"), ("TVA (20%)", "46 000,00"), ("Total", total))):
            c.drawString(310, 520 - 18 * i, libelle)
            c.drawString(490, 520 - 18 * i, f"{montant} Ar")
        c.drawString(30, 430, f"Conditions de règlement : {condition}")
        c.drawString(30, 412, "SUIVANT BC: 6081")
    c.showPage()
    c.save()
    return tampon.getvalue()


def lire(client, h, contenu, sens="CLIENT"):
    return client.post(f"/api/commandes/lire-document?sens={sens}", headers=h, files={"fichier": ("bon.pdf", contenu, "application/pdf")})


def test_lecture_complete_puis_enregistrement_avec_document(client, h, ref):
    acme = client.post("/api/clients", headers=h, json={"nom_client": "SARL Acme-Test"}).json()
    r = lire(client, h, bon())
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["numero_document"] == "DEV-TST-26.09-0001" and d["type_commande"] == "BON_COMMANDE"
    assert d["date_commande"] == "2026-09-23" and d["date_paiement_prevue"] == "2026-10-23"
    assert float(d["montant"]) == 276000 and float(d["montant_ht"]) == 230000 and float(d["taxes"]) == 46000
    assert d["tiers_nom"] == "ACME Test" and d["id_tiers"] == acme["id_client"]
    assert d["reference_client"] == "6081" and d["description"] == "BC client n° 6081 · MOQUETTE TEST"
    assert any("DEV" in a for a in d["alertes"]) and d["deja_enregistree"] is None

    vente = next((c for c in client.get("/api/categories", headers=h).json() if c["nature"] == "RECETTE" and c["exige_bon_commande"] and c["actif"]), None)
    if not vente:
        vente = client.post("/api/categories", headers=h, json={"libelle_categorie": "Ventes lecture", "nature": "RECETTE", "exige_bon_commande": True}).json()
    corps = {"type_commande": "BON_COMMANDE", "sens": "CLIENT", "numero_document": d["numero_document"], "date_commande": d["date_commande"],
             "date_paiement_prevue": d["date_paiement_prevue"], "montant": d["montant"], "id_client": acme["id_client"], "id_categorie": vente["id_categorie"]}
    c = client.post("/api/commandes", headers=h, json=corps)
    assert c.status_code == 201, c.text
    idc = c.json()["id_commande"]
    assert c.json()["a_document"] is False
    fichiers = {"fichier": ("bon.pdf", bon(), "application/pdf")}
    assert client.post(f"/api/commandes/{idc}/document", headers=h, files=fichiers).json()["a_document"] is True
    assert client.post(f"/api/commandes/{idc}/document", headers=h, files=fichiers).status_code == 400
    assert client.get(f"/api/commandes/{idc}/document", headers=h).content.startswith(b"%PDF")
    # le meme document ne s'enregistre pas deux fois
    assert lire(client, h, bon()).json()["deja_enregistree"] == c.json()["reference"]
    assert client.post("/api/commandes", headers=h, json={**corps, "numero_document": d["numero_document"].lower()}).status_code == 400
    client.post(f"/api/commandes/{idc}/annuler", headers=h, json={"motif": "essai termine"})
    assert lire(client, h, bon()).json()["deja_enregistree"] is None


def test_alertes_et_valeurs_absentes(client, h):
    d = lire(client, h, bon(numero="BC-9", total="300 000,00", condition="50% à la commande", client="Inconnu SA")).json()
    assert d["date_paiement_prevue"] is None and d["id_tiers"] is None and d["tiers_nom"] == "Inconnu SA"
    assert any("total ne correspond pas" in a for a in d["alertes"]) and any("date de paiement" in a for a in d["alertes"])
    assert lire(client, h, bon(titre="Devis", numero="D-1")).json()["type_commande"] == "DEVIS"
    achat = lire(client, h, bon(numero="BC-10"), sens="FOURNISSEUR").json()
    assert achat["tiers_nom"] == "VENDEUR" and any("adresse e-mail" in a for a in achat["alertes"])


def test_documents_refuses(client, h):
    assert "pas de texte" in lire(client, h, bon(vide=True)).json()["detail"]
    assert "PDF" in lire(client, h, b"bonjour").json()["detail"]
    assert "illisible" in lire(client, h, b"%PDF-1.4 abime").json()["detail"]
    assert normaliser("Société É.M.I.P SARL") == "EMIP"
