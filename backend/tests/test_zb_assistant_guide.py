"""L'assistant connait toutes les fonctionnalites : mode d'emploi, lecture de chaque module (selon le role) et saisies possibles."""
import json
import re
from datetime import date, timedelta
from pathlib import Path

import pytest

from app.config import settings
from app.services import agent
from app.services.assistant import guide
from app.services.assistant.langage import INTENTIONS

APPLICATION = Path(__file__).resolve().parents[2] / "frontend" / "src" / "App.jsx"
LECTURES = ["lister_transferts", "lister_commandes", "lister_previsions", "etat_clotures", "lister_rapprochements",
            "rappels_clients", "journal_activite", "lister_notifications"]


@pytest.fixture(autouse=True)
def assistant_integre(monkeypatch):
    monkeypatch.setattr(settings, "agent_provider", "integre")
    monkeypatch.setattr(settings, "agent_requetes_par_10min", 100_000)


def parler(client, h, texte):
    r = client.post("/api/agent/chat", json={"messages": [{"role": "user", "content": texte}]}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def entetes(client, ha, role):
    email, mdp = f"zb.{role.lower()}@test.mg", "Motdepasse1"
    r = client.post("/api/auth/login", data={"username": email, "password": mdp})
    if r.status_code != 200:
        roles = {x["libelle_role"]: x["id_role"] for x in client.get("/api/roles", headers=ha).json()}
        c = client.post("/api/utilisateurs", json={"nom": role, "prenom": "ZB", "email": email, "mot_de_passe": mdp,
                                                   "id_role": roles[role]}, headers=ha)
        assert c.status_code == 201, c.text
        r = client.post("/api/auth/login", data={"username": email, "password": mdp})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


# ------------------------------------------------------------------ mode d'emploi
def test_chaque_ecran_a_son_mode_d_emploi():
    if not APPLICATION.exists():
        pytest.skip("frontend absent")
    pages = set(re.findall(r'^  "?([\w-]+)"?: \{ titre:', APPLICATION.read_text(encoding="utf-8"), re.M))
    pages = {p for p in pages if not p.endswith("-achats")}  # meme mode d'emploi que l'ecran « ventes »
    couvertes = {s["page"] for s in guide.SUJETS.values() if s["page"]}
    assert len(pages) >= 19
    assert couvertes <= pages, couvertes - pages
    assert pages <= couvertes, pages - couvertes


@pytest.mark.parametrize("question, titre", [
    ("Comment faire un transfert ?", "Transfert entre comptes"),
    ("Comment saisir une dépense ?", "Saisir une recette ou une dépense"),
    ("Comment créer une créance ?", "Créances et dettes"),
    ("Qui peut valider ?", "Valider, refuser ou annuler"),
    ("Comment payer une facture ?", "Encaisser ou payer une facture"),
    ("Comment payer par mensualités ?", "Paiement par mois"),
    ("Comment créer un bon de commande ?", "Devis et bons de commande"),
    ("Comment réaliser une prévision ?", "Réaliser une prévision"),
    ("Comment programmer les salaires chaque mois ?", "Prévisions récurrentes"),
    ("À quoi sert la clôture ?", "Clôture de période"),
    ("Où ajouter une pièce justificative ?", "Pièce justificative"),
    ("Comment faire un rapprochement ?", "Rapprochement bancaire"),
    ("Comment envoyer un rappel à un client ?", "Rappels par e-mail"),
    ("Comment ouvrir un nouveau compte bancaire ?", "Comptes de trésorerie"),
    ("Quel mode de paiement pour un compte bancaire ?", "Mode de paiement"),
    ("Comment changer mon mot de passe ?", "Utilisateurs et mot de passe"),
    ("Quels sont les droits du caissier ?", "Rôles et droits"),
    ("Comment créer un budget ?", "Budgets"),
    ("Comment filtrer la liste ?", "Rechercher, filtrer et trier"),
    ("Les mensualités", "Paiement par mois"),
])
def test_question_d_usage(client, h, question, titre):
    r = parler(client, h, question)
    assert r["reponse"].startswith(titre), r["reponse"][:200]
    assert r["propositions"] == []


@pytest.mark.parametrize("demande, titre", [
    ("Fais un transfert de 100 000 Ar", "Transfert entre comptes"),
    ("Crée un bon de commande", "Devis et bons de commande"),
    ("Valide l'opération en attente", "Valider, refuser ou annuler"),
    ("Clôture le mois dernier", "Clôture de période"),
])
def test_action_non_geree_expliquee(client, h, demande, titre):
    r = parler(client, h, demande)
    assert r["reponse"].startswith("Je ne fais pas cette action moi-même") and titre in r["reponse"], r["reponse"][:200]
    assert r["propositions"] == []


@pytest.mark.parametrize("question", ["Quel est mon solde ?", "Puis-je payer le loyer ?", "Comment va ma trésorerie ?",
                                      "Comment se répartissent mes dépenses ?", "C'est quoi mes dettes ?", "Qui me doit de l'argent ?"])
def test_les_questions_sur_les_chiffres_ne_sont_pas_detournees(client, h, question):
    reponse = parler(client, h, question)["reponse"]
    assert not any(reponse.startswith(s["titre"] + "\n") for s in guide.SUJETS.values()), reponse[:200]


# ------------------------------------------------------------------ lecture de chaque module
@pytest.fixture(scope="module")
def donnees(client, h, ref):
    demain = (date.today() + timedelta(days=20)).isoformat()
    banque = client.post("/api/comptes", json={"libelle_compte": "Compte ZB source", "type_compte": "BANQUE", "devise": "MGA",
                                               "solde_initial": "900000", "date_ouverture": "2020-01-01"}, headers=h).json()
    r = client.post("/api/transferts", json={"date_transfert": date.today().isoformat(), "montant": "12345",
                                             "id_compte_source": banque["id_compte"], "id_compte_destination": ref["caisse"]["id_compte"]}, headers=h)
    assert r.status_code == 201, r.text
    fo = client.post("/api/fournisseurs", json={"nom_fournisseur": "Fournisseur ZB"}, headers=h).json()
    achat = client.post("/api/categories", json={"libelle_categorie": "Marchandises ZB", "nature": "DEPENSE", "exige_bon_commande": True}, headers=h)
    assert achat.status_code == 201, achat.text
    r = client.post("/api/commandes", json={"type_commande": "DEVIS", "sens": "FOURNISSEUR", "date_commande": date.today().isoformat(),
                                            "date_paiement_prevue": demain, "montant": "54321", "id_fournisseur": fo["id_fournisseur"],
                                            "id_categorie": achat.json()["id_categorie"], "numero_document": "DEV-ZB"}, headers=h)
    assert r.status_code == 201, r.text
    r = client.post("/api/previsions", json={"type_prevision": "DECAISSEMENT", "date_prevue": date.today().isoformat(), "montant": "777",
                                             "libelle": "prevision ZB"}, headers=h)
    assert r.status_code == 201, r.text
    return {"fournisseur": fo}


@pytest.mark.parametrize("question, attendu", [
    ("Mes derniers transferts", "Compte ZB source"),
    ("Devis fournisseurs", "DEV-ZB"),
    ("Quelles prévisions sont saisies ?", "Prochaines prévisions"),
    ("Mes prévisions récurrentes", "récurrente"),
    ("Jusqu'à quand est-ce clôturé ?", "clôtur"),
    ("Rappels envoyés", "rappel"),
    ("Journal d'activité", "Activité récente"),
    ("Mes notifications", "notification"),
    ("Liste des fournisseurs", "Fournisseur ZB"),
])
def test_question_sur_les_donnees(client, h, donnees, question, attendu):
    r = parler(client, h, question)
    assert attendu in r["reponse"] and "pas pu" not in r["reponse"], r["reponse"][:400]
    assert r["liens"], question


@pytest.mark.parametrize("role, interdits", [
    ("DIRECTEUR_GENERAL", set()), ("RESPONSABLE_FINANCIER", set()),
    ("CAISSIER", {"rappels_clients", "journal_activite"}), ("COMPTABLE", {"rappels_clients"}),
])
def test_les_outils_respectent_les_roles(client, ha, donnees, role, interdits):
    from app.database import SessionLocal
    from app.models import Utilisateur

    entetes(client, ha, role)
    with SessionLocal() as db:
        user = db.query(Utilisateur).filter_by(email=f"zb.{role.lower()}@test.mg").one()
        for nom in LECTURES:
            texte = agent.executer_outil(db, user, nom, {}, [])
            resultat = json.loads(texte)
            refuse = isinstance(resultat, dict) and "erreur" in resultat
            assert refuse == (nom in interdits), (role, nom, texte[:300])


def test_le_modele_ne_recoit_ni_adresse_ip_ni_e_mail(client, h, donnees):
    from app.database import SessionLocal
    from app.models import Utilisateur

    with SessionLocal() as db:
        user = db.query(Utilisateur).filter_by(email="dg.test@tresorerie.mg").one()
        for nom in ("journal_activite", "rappels_clients"):
            texte = agent.executer_outil(db, user, nom, {}, [])
            assert '"erreur": "' not in texte[:20] and "@" not in texte and "adresse_ip" not in texte, texte[:300]


def test_l_administrateur_reste_sans_assistant(client, ha):
    r = client.post("/api/agent/chat", json={"messages": [{"role": "user", "content": "Journal d'activité"}]}, headers=ha)
    assert r.status_code == 403


# ------------------------------------------------------------------ saisies : les memes regles que les ecrans
@pytest.fixture
def regles_actives(monkeypatch):
    monkeypatch.setattr(settings, "creance_sur_commande", True)
    monkeypatch.setattr(settings, "dette_sur_commande", True)


def test_creance_renvoyee_vers_le_bon_de_commande(client, h, regles_actives, donnees):
    r = parler(client, h, "Crée une créance de 2 000 000 Ar pour le client X, échéance dans 30 jours")
    assert "bon de commande" in r["reponse"] and r["propositions"] == []


def test_dette_hors_achat_proposee_puis_confirmee(client, h, ref, regles_actives, donnees):
    base = "Crée une dette de 25 000 Ar pour le fournisseur Fournisseur ZB, échéance dans 30 jours"
    r = parler(client, h, base)
    assert "catégorie" in r["reponse"] and r["propositions"] == []
    hors_achat = next(c for c in client.get("/api/categories", headers=h).json()
                      if c["nature"] == "DEPENSE" and c["actif"] and not c["exige_bon_commande"] and not c["reservee_reglement"])
    r = parler(client, h, f"{base} en {hors_achat['libelle_categorie']}")
    assert len(r["propositions"]) == 1, r["reponse"]
    x = client.post("/api/agent/executer", json={"token": r["propositions"][0]["token"]}, headers=h)
    assert x.status_code == 200, x.text


# ------------------------------------------------------------------ modele d'IA (Gemini, appels simules)
def test_gemini_recoit_les_outils_et_lit_le_mode_d_emploi(client, h, monkeypatch):
    monkeypatch.setattr(settings, "agent_provider", "gemini")
    monkeypatch.setattr(settings, "gemini_api_key", "cle-de-test")
    monkeypatch.setattr(settings, "agent_repli_integre", False)
    envois = []

    def faux_post(url, payload, **kw):
        envois.append(json.loads(json.dumps(payload)))
        if len(envois) == 1:
            partie = {"functionCall": {"name": "guide_application", "args": {"sujet": "transferts"}}}
        else:
            partie = {"text": "Ouvrez l'ecran Transferts."}
        return {"candidates": [{"content": {"role": "model", "parts": [partie]}, "finishReason": "STOP"}]}

    monkeypatch.setattr(agent, "_post", faux_post)
    r = parler(client, h, "Comment faire un transfert ?")
    assert r["reponse"] == "Ouvrez l'ecran Transferts."
    noms = {d["name"] for d in envois[0]["tools"][0]["functionDeclarations"]}
    assert {"guide_application", *LECTURES} <= noms
    consigne = json.dumps(envois[0]["systemInstruction"], ensure_ascii=False)
    assert "guide_application" in consigne and all(cle in consigne for cle in guide.SUJETS)
    assert "Nouveau transfert" not in consigne  # le detail n'est charge qu'a la demande
    assert "Menu Argent, onglet « Transferts »" in json.dumps(envois[1], ensure_ascii=False)


def test_toutes_les_intentions_ont_une_reponse():
    from app.services import assistant_integre

    assert set(INTENTIONS) <= set(assistant_integre.HANDLERS) | {"aide", "salut", "explication", "comparaison", "faisabilite", "priorites"}
