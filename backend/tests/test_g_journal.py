import json
from datetime import date
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select

from app.database import SessionLocal
from app.models import JournalAudit
from app.services import agent


def journal(client, h, **params):
    r = client.get("/api/journal", params={"limit": 200, **params}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def total():
    with SessionLocal() as s:
        return s.scalar(select(func.count()).select_from(JournalAudit))


def test_creation_et_modification_avec_anciennes_valeurs(client, h):
    c = client.post("/api/clients", json={"nom_client": "Société Journal", "telephone": "034"}, headers=h).json()
    ligne = journal(client, h, entite="CLIENT", id_entite=c["id_client"])[0]
    assert ligne["action"] == "CLIENT_CREE" and ligne["utilisateur_nom"] == "Super Admin"
    assert ligne["description"] == "Création du client Société Journal" and ligne["adresse_ip"]
    assert ligne["details"]["valeurs"]["nom_client"] == "Société Journal"

    client.put(f"/api/clients/{c['id_client']}", json={"nom_client": "Société Journal SA", "telephone": "034", "email": "j@x.mg"}, headers=h)
    maj = journal(client, h, entite="CLIENT", id_entite=c["id_client"])[0]
    assert maj["action"] == "CLIENT_MODIFIE"
    assert maj["details"]["modifications"]["nom_client"] == {"avant": "Société Journal", "apres": "Société Journal SA"}
    assert "telephone" not in maj["details"]["modifications"]          # seul ce qui a changé est enregistré

    client.put(f"/api/clients/{c['id_client']}/desactiver", headers=h)
    assert journal(client, h, entite="CLIENT", id_entite=c["id_client"])[0]["action"] == "CLIENT_DESACTIVE"


def test_cycle_de_vie_d_une_operation(client, h, ref):
    mv = client.post("/api/mouvements", json={"date_mouvement": str(date.today()), "libelle": "Vente journal", "montant": "12000",
                     "type_mouvement": "ENCAISSEMENT", "id_compte": ref["caisse"]["id_compte"], "id_categorie": ref["cats"]["Ventes"], "id_mode": ref["mode"]}, headers=h).json()
    client.post(f"/api/mouvements/{mv['id_mouvement']}/valider", headers=h)
    client.post(f"/api/mouvements/{mv['id_mouvement']}/annuler", json={"motif": "Erreur de saisie"}, headers=h)
    lignes = journal(client, h, entite="MOUVEMENT", id_entite=mv["id_mouvement"])
    assert [l["action"] for l in lignes] == ["MOUVEMENT_ANNULE", "MOUVEMENT_VALIDE", "MOUVEMENT_CREE"]   # le plus récent d'abord
    assert "Erreur de saisie" in lignes[0]["description"]
    assert lignes[1]["details"]["modifications"]["statut"] == {"avant": "BROUILLON", "apres": "VALIDE"}
    assert "12 000 Ar" in lignes[2]["description"] and mv["reference"] in lignes[2]["description"]


def test_une_action_refusee_ne_laisse_aucune_trace(client, h, ref):
    mv = client.post("/api/mouvements", json={"date_mouvement": str(date.today()), "libelle": "Trop gros", "montant": "99000000",
                     "type_mouvement": "DECAISSEMENT", "id_compte": ref["caisse"]["id_compte"], "id_categorie": ref["cats"]["Achats"], "id_mode": ref["mode"]}, headers=h).json()
    avant = total()
    assert client.post(f"/api/mouvements/{mv['id_mouvement']}/valider", headers=h).status_code == 400   # solde insuffisant
    assert total() == avant


def test_mot_de_passe_jamais_journalise(client, ha):
    roles = {r["libelle_role"]: r["id_role"] for r in client.get("/api/roles", headers=ha).json()}
    u = client.post("/api/utilisateurs", json={"nom": "Audit", "prenom": "Test", "email": "audit@societe.mg", "mot_de_passe": "Secret12345", "id_role": roles["CAISSIER"]}, headers=ha).json()
    client.put(f"/api/utilisateurs/{u['id_utilisateur']}/mot-de-passe", json={"mot_de_passe": "AutreSecret999"}, headers=ha)
    client.put(f"/api/utilisateurs/{u['id_utilisateur']}", json={"id_role": roles["COMPTABLE"]}, headers=ha)
    client.put(f"/api/utilisateurs/{u['id_utilisateur']}/desactiver", headers=ha)
    lignes = journal(client, ha, entite="UTILISATEUR", id_entite=u["id_utilisateur"])
    assert [l["action"] for l in lignes] == ["UTILISATEUR_DESACTIVE", "ROLE_MODIFIE", "MOT_DE_PASSE_MODIFIE", "UTILISATEUR_CREE"]
    assert "CAISSIER → COMPTABLE" in lignes[1]["description"]
    brut = json.dumps(lignes)
    assert "$2b$" not in brut and "Secret12345" not in brut and "AutreSecret999" not in brut   # ni hachage ni mot de passe


def test_connexions_exports_et_assistant(client, h):
    client.post("/api/auth/login", data={"username": "inconnu@societe.mg", "password": "mauvais"})
    echec = journal(client, h, action="CONNEXION_ECHEC")[0]
    assert echec["utilisateur_nom"] == "inconnu@societe.mg" and echec["id_utilisateur"] is None
    assert journal(client, h, action="CONNEXION")                       # la connexion de la session de test

    client.get("/api/rapports/mouvements/export?format=csv", headers=h)
    assert journal(client, h, action="EXPORT")[0]["description"].startswith("Export CSV du journal des mouvements")

    me = client.get("/api/auth/me", headers=h).json()
    token = agent._signer(SimpleNamespace(id_utilisateur=me["id_utilisateur"]), "fournisseur", {"nom_fournisseur": "Via IA", "telephone": None, "email": None, "adresse": None})
    assert client.post("/api/agent/executer", json={"token": token}, headers=h).status_code == 200
    ligne = journal(client, h, entite="FOURNISSEUR")[0]
    assert ligne["description"].endswith("via l'assistant") and ligne["utilisateur_nom"] == "Super Admin"


def test_filtres_recherche_droits_et_export(client, h, ha):
    roles = {r["libelle_role"]: r["id_role"] for r in client.get("/api/roles", headers=ha).json()}
    for nom, role in (("caissier.j@societe.mg", "CAISSIER"), ("comptable.j@societe.mg", "COMPTABLE")):
        client.post("/api/utilisateurs", json={"nom": "J", "prenom": role, "email": nom, "mot_de_passe": "Motdepasse1", "id_role": roles[role]}, headers=ha)
    tok = lambda e: {"Authorization": "Bearer " + client.post("/api/auth/login", data={"username": e, "password": "Motdepasse1"}).json()["access_token"]}
    assert client.get("/api/journal", headers=tok("caissier.j@societe.mg")).status_code == 403          # le caissier ne lit pas le journal
    assert client.get("/api/journal", headers=tok("comptable.j@societe.mg")).status_code == 200         # le comptable, si

    f = client.get("/api/journal/filtres", headers=h).json()
    assert "CLIENT_CREE" in f["actions"] and any(u["nom"] == "Super Admin" for u in f["utilisateurs"])
    uid = [u["id"] for u in f["utilisateurs"] if u["nom"] == "Super Admin"][0]
    assert all(l["id_utilisateur"] == uid for l in journal(client, h, id_utilisateur=uid, action="CLIENT_CREE"))
    assert any("Société Journal" in l["description"] for l in journal(client, h, q="Société Journal"))
    assert journal(client, h, date_debut="2000-01-01", date_fin="2000-01-02") == []
    assert len(client.get("/api/journal", params={"limit": 2}, headers=h).json()) == 2

    r = client.get("/api/journal/export?format=xlsx", headers=h)
    assert r.status_code == 200 and r.content.startswith(b"PK")
    assert client.get("/api/journal/export?format=pdf", headers=h).content.startswith(b"%PDF")


def test_le_journal_est_en_ecriture_seule(client, h):
    with SessionLocal() as s:
        ligne = s.scalars(select(JournalAudit)).first()
        ligne.description = "falsifié"
        with pytest.raises(RuntimeError):
            s.commit()
        s.rollback()
        s.delete(s.scalars(select(JournalAudit)).first())
        with pytest.raises(RuntimeError):
            s.commit()
