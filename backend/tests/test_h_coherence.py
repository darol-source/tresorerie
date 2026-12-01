"""Phase 0 - fiabilite des calculs : un seul perimetre, des chiffres qui concordent entre toutes les pages.

Invariants verifies (apres chaque scenario) :
  somme des soldes des comptes du perimetre == dashboard.solde_total == dernier point de l'evolution
  == rapport.solde_final == previsions.solde_actuel
  dashboard.total_recettes/depenses == rapport (toutes dates) ;  solde_final == SI + RE - DE + transferts externes
"""
import uuid
from decimal import Decimal

import pytest
from pydantic import ValidationError

FIN = "2100-01-01"


def D(v) -> Decimal:
    return Decimal(str(v))


def creer_compte(client, h, nom, devise="MGA", initial="1000000"):
    r = client.post("/api/comptes", json={"libelle_compte": nom, "type_compte": "BANQUE", "devise": devise,
                                          "solde_initial": initial, "date_ouverture": "2026-01-01"}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def mouvement_valide(client, h, ref, type_mv, categorie, montant, compte):
    banque = compte["type_compte"] == "BANQUE"  # le mode de paiement suit le type du compte
    mode = next(m["id_mode"] for m in client.get("/api/modes-paiement", headers=h).json() if m["libelle_mode"] == ("VIREMENT" if banque else "ESPECES"))
    r = client.post("/api/mouvements", json={
        "date_mouvement": "2026-11-09", "libelle": "test coherence", "montant": montant, "type_mouvement": type_mv,
        "id_compte": compte["id_compte"], "id_categorie": ref["cats"][categorie], "id_mode": mode,
        "reference_paiement": f"H-{uuid.uuid4().hex[:10]}" if banque else None}, headers=h)
    assert r.status_code == 201, r.text
    v = client.post(f"/api/mouvements/{r.json()['id_mouvement']}/valider", headers=h)
    assert v.status_code == 200, v.text


def transfert(client, h, source, destination, montant):
    r = client.post("/api/transferts", json={"date_transfert": "2026-11-09", "montant": montant,
                                             "id_compte_source": source["id_compte"],
                                             "id_compte_destination": destination["id_compte"]}, headers=h)
    assert r.status_code == 201, r.text


def comptes_du_perimetre(client, h):
    return [c for c in client.get("/api/comptes?actifs_seulement=true", headers=h).json() if c["devise"] == "MGA"]


def verifier_invariants(client, h) -> dict:
    d = client.get("/api/dashboard", headers=h).json()
    perimetre = comptes_du_perimetre(client, h)
    somme = sum((D(c["solde_actuel"]) for c in perimetre), Decimal("0"))

    assert D(d["solde_total"]) == somme
    if d["evolution"]:
        assert D(d["evolution"][-1]["solde"]) == somme
    else:  # aucune operation validee : le solde est le solde initial
        assert somme == sum((D(c["solde_initial"]) for c in perimetre), Decimal("0"))
    assert sorted(s["id_compte"] for s in d["soldes_comptes"]) == sorted(c["id_compte"] for c in perimetre)

    r = client.get("/api/rapports/periode", params={"debut": "2000-01-01", "fin": FIN}, headers=h).json()
    assert D(r["solde_final"]) == somme
    assert D(r["solde_initial"]) == sum((D(c["solde_initial"]) for c in perimetre), Decimal("0"))
    assert D(r["solde_final"]) == (D(r["solde_initial"]) + D(r["total_recettes"]) - D(r["total_depenses"])
                                   + D(r["transferts_externes_nets"]))
    assert D(d["total_recettes"]) == D(r["total_recettes"])
    assert D(d["total_depenses"]) == D(r["total_depenses"])

    assert D(client.get("/api/previsions/solde", headers=h).json()["solde_actuel"]) == somme
    return d


def test_invariants_sur_les_donnees_existantes(client, h):
    verifier_invariants(client, h)


def test_solde_recalcule_independamment_a_partir_des_operations(client, h):
    """Controle croise : on refait le calcul SC = SI + RE - DE + TE - TS a partir des listes brutes de l'API."""
    mouvements = client.get("/api/mouvements?limit=500", headers=h).json()
    transferts = client.get("/api/transferts", headers=h).json()
    assert len(mouvements) < 500  # sinon la liste est tronquee et ce controle n'est plus valable
    for c in client.get("/api/comptes", headers=h).json():
        attendu = D(c["solde_initial"])
        for m in mouvements:
            if m["id_compte"] == c["id_compte"] and m["statut"] == "VALIDE":
                attendu += D(m["montant"]) if m["type_mouvement"] == "ENCAISSEMENT" else -D(m["montant"])
        for t in transferts:
            if t["statut"] == "VALIDE":
                attendu += D(t["montant"]) if t["id_compte_destination"] == c["id_compte"] else Decimal("0")
                attendu -= D(t["montant"]) if t["id_compte_source"] == c["id_compte"] else Decimal("0")
        assert D(c["solde_actuel"]) == attendu, c["libelle_compte"]


def test_compte_desactive_reste_coherent_partout(client, h, ref):
    """Avant : les totaux incluaient les mouvements d'un compte desactive alors que le solde l'excluait."""
    x = creer_compte(client, h, "Compte H coherence", initial="1000000")
    mouvement_valide(client, h, ref, "ENCAISSEMENT", "Ventes", "300000", x)
    transfert(client, h, ref["caisse"], x, "100000")  # sort du perimetre apres desactivation
    avant = verifier_invariants(client, h)

    assert client.put(f"/api/comptes/{x['id_compte']}", json={"actif": False}, headers=h).status_code == 200
    apres = verifier_invariants(client, h)

    # le compte (SI 1 000 000 + 300 000 d'encaissement + 100 000 recus) quitte le perimetre
    assert D(apres["solde_total"]) == D(avant["solde_total"]) - Decimal("1400000")
    assert D(apres["total_recettes"]) == D(avant["total_recettes"]) - Decimal("300000")
    # le transfert vers un compte hors perimetre est visible, pas perdu
    mois = next(e for e in apres["evolution"] if e["mois"] == "2026-11")
    assert D(mois["transferts_externes"]) == Decimal("-100000")
    r = client.get("/api/rapports/periode", params={"debut": "2000-01-01", "fin": FIN}, headers=h).json()
    assert D(r["transferts_externes_nets"]) == Decimal("-100000")


def test_compte_en_devise_etrangere_jamais_additionne(client, h):
    avant = D(client.get("/api/dashboard", headers=h).json()["solde_total"])
    usd = creer_compte(client, h, "Compte H USD", devise="USD", initial="5000")
    d = verifier_invariants(client, h)

    assert D(d["solde_total"]) == avant
    assert usd["id_compte"] not in [s["id_compte"] for s in d["soldes_comptes"]]
    assert [c["id_compte"] for c in d["comptes_exclus_devise"]] == [usd["id_compte"]]
    assert d["devise"] == "MGA"
    visibles = {c["id_compte"]: c for c in client.get("/api/comptes", headers=h).json()}
    assert D(visibles[usd["id_compte"]]["solde_actuel"]) == Decimal("5000")  # le compte reste gerable


def test_nature_d_une_categorie_utilisee_est_figee(client, h, ref):
    libre = client.post("/api/categories", json={"libelle_categorie": "Categorie H libre", "nature": "RECETTE"}, headers=h).json()
    r = client.put(f"/api/categories/{libre['id_categorie']}",
                   json={"libelle_categorie": "Categorie H libre", "nature": "DEPENSE"}, headers=h)
    assert r.status_code == 200 and r.json()["nature"] == "DEPENSE"  # jamais utilisee : modifiable

    # une categorie referencee par une operation (meme en brouillon) : sa nature est figee
    utilisee = client.post("/api/categories", json={"libelle_categorie": "Categorie H utilisee", "nature": "RECETTE"}, headers=h).json()
    rm = client.post("/api/mouvements", json={
        "date_mouvement": "2026-11-09", "libelle": "test nature", "montant": "1000", "type_mouvement": "ENCAISSEMENT",
        "id_compte": ref["caisse"]["id_compte"], "id_categorie": utilisee["id_categorie"], "id_mode": ref["mode"]}, headers=h)
    assert rm.status_code == 201, rm.text
    r = client.put(f"/api/categories/{utilisee['id_categorie']}",
                   json={"libelle_categorie": "Categorie H utilisee", "nature": "DEPENSE"}, headers=h)
    assert r.status_code == 400 and "nature" in r.json()["detail"]
    nature = {c["id_categorie"]: c["nature"] for c in client.get("/api/categories", headers=h).json()}[utilisee["id_categorie"]]
    assert nature == "RECETTE"

    r = client.put(f"/api/categories/{utilisee['id_categorie']}",  # autre modification : toujours permise
                   json={"libelle_categorie": "Categorie H utilisee", "nature": "RECETTE", "description": "maj"}, headers=h)
    assert r.status_code == 200 and r.json()["description"] == "maj"


def test_cle_secrete_faible_refusee_en_production():
    from app.config import Settings

    for cle in ("change-me", "remplacer-par-une-longue-valeur-aleatoire", "", "trop-courte"):
        with pytest.raises(ValidationError):
            Settings(_env_file=None, environnement="production", secret_key=cle)
    assert Settings(_env_file=None, environnement="production", secret_key="x" * 40).secret_key == "x" * 40
    assert Settings(_env_file=None, environnement="test", secret_key="change-me")  # les tests restent possibles


def test_migration_v3_ajoute_les_index_sans_rien_casser(client, h):
    from sqlalchemy import inspect, text

    from app import migrate_v3
    from app.database import engine

    def index(table):
        return {i["name"] for i in inspect(engine).get_indexes(table)}

    assert {"ix_mouvement_compte_agr", "ix_mouvement_agr"} <= index("mouvement_tresorerie")
    assert {"ix_transfert_source_agr", "ix_transfert_dest_agr"} <= index("transfert")
    assert migrate_v3.run() == []  # deja a jour : aucun effet

    avant = client.get("/api/dashboard", headers=h).json()["solde_total"]
    with engine.begin() as conn:  # simule une base anterieure a la v3
        conn.execute(text("DROP INDEX ix_mouvement_agr"))
    assert migrate_v3.run() == ["ix_mouvement_agr"]
    assert "ix_mouvement_agr" in index("mouvement_tresorerie")
    assert migrate_v3.run() == []  # idempotent
    assert client.get("/api/dashboard", headers=h).json()["solde_total"] == avant  # donnees intactes
