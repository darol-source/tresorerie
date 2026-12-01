"""Verifie, sur un VRAI serveur MySQL/MariaDB, que des requetes simultanees ne contournent pas les controles.

ATTENTION : la base indiquee est EFFACEE. Son nom doit se terminer par « _test ».
    MySQL      : CREATE DATABASE tresorerie_test CHARACTER SET utf8mb4;
    PowerShell : $env:MYSQL_TEST_URL="mysql+pymysql://utilisateur:motdepasse@localhost:3306/tresorerie_test?charset=utf8mb4"
    Puis       : python verif_concurrence_mysql.py
"""
import os
import sys
import threading
import time
import uuid
from datetime import date

from sqlalchemy.engine import make_url

URL = os.environ.get("MYSQL_TEST_URL", "")
if not URL:
    sys.exit(__doc__)
url = make_url(URL)
if url.get_backend_name() not in ("mysql", "mariadb") or not (url.database or "").endswith("_test"):
    sys.exit("Refus : MYSQL_TEST_URL doit designer une base MySQL/MariaDB dont le nom se termine par « _test ».")

# ces variables priment sur le fichier .env : base de test, aucun e-mail envoye
os.environ.update(DATABASE_URL=URL, ENVIRONNEMENT="test", RAPPELS_AUTO="false", SMTP_HOST="",
                  CREANCE_SUR_COMMANDE="false", DETTE_SUR_COMMANDE="false", SEUIL_VALIDATION_DIRECTEUR="500000")

from fastapi.testclient import TestClient  # noqa: E402

from app import seed  # noqa: E402
from app.database import Base, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.routers import factures, mouvements, transferts  # noqa: E402
from app.services import commandes  # noqa: E402

client = TestClient(app, raise_server_exceptions=False)
JOUR = date.today().isoformat()
H: dict = {}


def jeton(email, mot_de_passe):
    r = client.post("/api/auth/login", data={"username": email, "password": mot_de_passe})
    return {"Authorization": "Bearer " + r.json()["access_token"]}


def creer(chemin, corps=None):
    r = client.post(chemin, json=corps, headers=H)
    assert r.status_code in (200, 201), (chemin, r.status_code, r.text)
    return r.json()


def ralentir(module, nom):
    """Pause apres une lecture de controle : sans verrou, les deux requetes passent a coup sur."""
    original = getattr(module, nom)

    def lent(*a, **k):
        resultat = original(*a, **k)
        time.sleep(0.7)
        return resultat

    setattr(module, nom, lent)
    return lambda: setattr(module, nom, original)


def simultanement(appels, ralentis):
    retablir = [ralentir(m, n) for m, n in ralentis]
    codes = [None] * len(appels)
    depart = threading.Barrier(len(appels))

    def executer(i, appel):
        depart.wait()
        codes[i] = appel().status_code

    fils = [threading.Thread(target=executer, args=(i, a)) for i, a in enumerate(appels)]
    for f in fils:
        f.start()
    for f in fils:
        f.join()
    for r in retablir:
        r()
    return codes


def post(chemin, corps=None):
    return lambda: client.post(chemin, json=corps, headers=H)


def compte(solde):
    return creer("/api/comptes", {"libelle_compte": "C " + uuid.uuid4().hex[:6], "type_compte": "CAISSE",
                                  "solde_initial": solde, "date_ouverture": "2020-01-01"})["id_compte"]


def main():
    Base.metadata.drop_all(engine)
    seed.run()
    admin = jeton("admin@tresorerie.mg", os.getenv("ADMIN_PASSWORD", "Admin123!"))
    roles = {r["libelle_role"]: r["id_role"] for r in client.get("/api/roles", headers=admin).json()}
    mdp = uuid.uuid4().hex
    r = client.post("/api/utilisateurs", headers=admin, json={"nom": "Test", "prenom": "DG", "email": "dg@societe.mg",
                                                             "mot_de_passe": mdp, "id_role": roles["DIRECTEUR_GENERAL"]})
    assert r.status_code == 201, r.text
    H.update(jeton("dg@societe.mg", mdp))
    cats = {c["libelle_categorie"]: c["id_categorie"] for c in client.get("/api/categories", headers=H).json()}
    mode = next(m["id_mode"] for m in client.get("/api/modes-paiement", headers=H).json() if m["libelle_mode"] == "ESPECES")
    fournisseur = creer("/api/fournisseurs", {"nom_fournisseur": "F"})["id_fournisseur"]
    client_id = creer("/api/clients", {"nom_client": "C"})["id_client"]

    def operation(id_compte, montant, type_mouvement="DECAISSEMENT", categorie="Transport", **plus):
        return creer("/api/mouvements", {"date_mouvement": JOUR, "libelle": "t", "montant": montant, "id_compte": id_compte,
                                         "type_mouvement": type_mouvement, "id_categorie": cats[categorie], "id_mode": mode, **plus})["id_mouvement"]

    def valider(i):
        return post(f"/api/mouvements/{i}/valider")

    resultats = []

    def bilan(nom, codes):
        reussites = sum(c in (200, 201) for c in codes)
        ok = reussites == 1 and all(c in (200, 201, 400, 409) for c in codes)
        resultats.append(ok)
        print(f"{'OK   ' if ok else 'ECHEC'} {nom} : reponses {codes}")

    c = compte("1000000")
    a, b = operation(c, "800000"), operation(c, "800000")
    bilan("deux depenses sur le meme solde", simultanement([valider(a), valider(b)], [(mouvements, "solde_compte")]))

    f = creer("/api/factures", {"type_facture": "CREANCE", "date_facture": JOUR, "date_echeance": JOUR,
                                "montant": "500000", "id_client": client_id})["id_facture"]
    a, b = (operation(c, "500000", "ENCAISSEMENT", "Recouvrement clients", id_facture=f) for _ in range(2))
    bilan("deux paiements de la meme facture", simultanement([valider(a), valider(b)], [(mouvements, "reste_facture")]))

    a = operation(c, "1000", "ENCAISSEMENT", "Autres recettes")
    bilan("double validation d'une operation", simultanement([valider(a), valider(a)], [(mouvements, "verifier_periode_ouverte")]))

    achat = creer("/api/categories", {"libelle_categorie": "Achat test", "nature": "DEPENSE", "exige_bon_commande": True})["id_categorie"]
    bon = creer("/api/commandes", {"type_commande": "BON_COMMANDE", "sens": "FOURNISSEUR", "date_commande": JOUR, "date_paiement_prevue": JOUR,
                                   "montant": "100000", "id_fournisseur": fournisseur, "id_categorie": achat})["id_commande"]
    bilan("reglement direct et facture sur le meme bon", simultanement([
        post(f"/api/commandes/{bon}/decaisser", {"id_compte": c, "id_mode": mode}),
        post("/api/factures", {"type_facture": "DETTE", "date_facture": JOUR, "date_echeance": JOUR, "montant": "100000",
                               "id_fournisseur": fournisseur, "id_commande": bon})],
        [(commandes, "reste_commande"), (factures, "reste_commande")]))

    source, destination = compte("1000000"), compte("0")
    corps = {"date_transfert": JOUR, "montant": "800000", "id_compte_source": source, "id_compte_destination": destination}
    bilan("deux transferts depuis le meme compte", simultanement(
        [post("/api/transferts", corps), post("/api/transferts", corps)], [(transferts, "solde_compte")]))

    print(f"\n{sum(resultats)}/{len(resultats)} scenarios proteges")
    sys.exit(0 if all(resultats) else 1)


if __name__ == "__main__":
    main()
