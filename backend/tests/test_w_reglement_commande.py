"""Un bon de commande ne peut etre regle qu'une fois, et pour son montant exact."""
import uuid
from datetime import date

import pytest

CHAMPS = ("date_mouvement libelle montant type_mouvement id_compte id_categorie id_mode "
          "id_client id_fournisseur id_facture reference_paiement").split()
SENS = ["FOURNISSEUR", "CLIENT"]


def _post(client, h, chemin, corps=None):
    return client.post(chemin, json=corps, headers=h)


def _creer(client, h, chemin, corps):
    r = _post(client, h, chemin, corps)
    assert r.status_code == 201, r.text
    return r.json()


def _scenario(client, h, sens):
    """Bon de commande de 100 000 avec son reglement direct en brouillon."""
    suffixe = uuid.uuid4().hex[:6]
    fourn = sens == "FOURNISSEUR"
    cle, nom, chemin = (("id_fournisseur", "nom_fournisseur", "/api/fournisseurs") if fourn
                        else ("id_client", "nom_client", "/api/clients"))
    tiers = _creer(client, h, chemin, {nom: "Tiers W " + suffixe})
    cat = _creer(client, h, "/api/categories", {"libelle_categorie": "Cat W " + suffixe,
                                                "nature": "DEPENSE" if fourn else "RECETTE", "exige_bon_commande": True})
    compte = _creer(client, h, "/api/comptes", {"libelle_compte": "Compte W " + suffixe, "type_compte": "CAISSE",
                                                "solde_initial": "1000000", "date_ouverture": "2020-01-01"})
    mode = next(m["id_mode"] for m in client.get("/api/modes-paiement", headers=h).json() if m["libelle_mode"] == "ESPECES")
    jour = date.today().isoformat()
    bon = _creer(client, h, "/api/commandes", {"type_commande": "BON_COMMANDE", "sens": sens, "date_commande": jour,
                                               "date_paiement_prevue": jour, "montant": "100000", cle: tiers[cle],
                                               "id_categorie": cat["id_categorie"]})
    action = "decaisser" if fourn else "encaisser"
    reglement = {"id_compte": compte["id_compte"], "id_mode": mode}
    _creer(client, h, f"/api/commandes/{bon['id_commande']}/{action}", reglement)
    mv = next(m for m in client.get("/api/mouvements", params={"id_compte": compte["id_compte"]}, headers=h).json()
              if m["id_commande"] == bon["id_commande"])
    facture = {"type_facture": "DETTE" if fourn else "CREANCE", "date_facture": jour, "date_echeance": jour,
               "montant": "100000", cle: tiers[cle], "id_commande": bon["id_commande"]}
    return {"bon": bon, "mv": mv, "facture": facture, "cle": cle, "chemin": chemin, "nom": nom}


def _modifier(client, h, mv, **champs):
    return client.put(f"/api/mouvements/{mv['id_mouvement']}", json={**{k: mv[k] for k in CHAMPS}, **champs}, headers=h)


def _valider(client, h, mv):
    return _post(client, h, f"/api/mouvements/{mv['id_mouvement']}/valider")


@pytest.mark.parametrize("sens", SENS)
def test_pas_de_facture_tant_qu_un_reglement_direct_existe(client, h, sens):
    s = _scenario(client, h, sens)
    r = _post(client, h, "/api/factures", s["facture"])
    assert r.status_code == 400 and s["mv"]["reference"] in r.json()["detail"], r.text
    assert _valider(client, h, s["mv"]).status_code == 200
    assert _post(client, h, "/api/factures", s["facture"]).status_code == 400


@pytest.mark.parametrize("sens", SENS)
def test_facture_possible_apres_annulation_du_reglement(client, h, sens):
    s = _scenario(client, h, sens)
    assert _post(client, h, f"/api/mouvements/{s['mv']['id_mouvement']}/annuler", {"motif": "paiement a terme"}).status_code == 200
    assert _post(client, h, "/api/factures", s["facture"]).status_code == 201


@pytest.mark.parametrize("sens", SENS)
@pytest.mark.parametrize("montant", ["450000", "50000"])
def test_montant_du_reglement_non_modifiable(client, h, sens, montant):
    s = _scenario(client, h, sens)
    assert _modifier(client, h, s["mv"], montant=montant).status_code == 400


@pytest.mark.parametrize("sens", SENS)
def test_tiers_et_type_non_modifiables(client, h, ref, sens):
    s = _scenario(client, h, sens)
    autre = _creer(client, h, s["chemin"], {s["nom"]: "Autre " + uuid.uuid4().hex[:6]})
    assert _modifier(client, h, s["mv"], **{s["cle"]: autre[s["cle"]]}).status_code == 400
    inverse, cat = (("ENCAISSEMENT", "Autres recettes") if sens == "FOURNISSEUR" else ("DECAISSEMENT", "Transport"))
    r = _modifier(client, h, s["mv"], type_mouvement=inverse, id_categorie=ref["cats"][cat], id_client=None, id_fournisseur=None)
    assert r.status_code == 400, r.text


@pytest.mark.parametrize("sens", SENS)
def test_modification_legitime_et_tiers_conserve(client, h, sens):
    s = _scenario(client, h, sens)
    r = _modifier(client, h, s["mv"], libelle="Libelle corrige", **{s["cle"]: None})
    assert r.status_code == 200, r.text
    assert r.json()[s["cle"]] == s["mv"][s["cle"]] and r.json()["id_commande"] == s["bon"]["id_commande"]
    assert _valider(client, h, s["mv"]).status_code == 200


@pytest.mark.parametrize("sens", SENS)
def test_validation_refusee_si_le_bon_a_change(client, h, sens):
    s = _scenario(client, h, sens)
    corps = {k: s["bon"][k] for k in ("type_commande", "sens", "date_commande", "date_paiement_prevue", "id_categorie",
                                      "id_client", "id_fournisseur")}
    r = client.put(f"/api/commandes/{s['bon']['id_commande']}", json={**corps, "montant": "80000"}, headers=h)
    assert r.status_code == 200, r.text
    assert _valider(client, h, s["mv"]).status_code == 400


@pytest.mark.parametrize("sens", SENS)
def test_validation_refusee_si_le_bon_est_annule(client, h, sens):
    s = _scenario(client, h, sens)
    assert _post(client, h, f"/api/commandes/{s['bon']['id_commande']}/annuler", {"motif": "abandon"}).status_code == 200
    assert _valider(client, h, s["mv"]).status_code == 400


@pytest.mark.parametrize("sens", SENS)
def test_validation_refusee_pour_un_doublon_deja_en_base(client, h, sens):
    """Donnees creees avant la correction : une facture ET un reglement direct en brouillon sur le meme bon."""
    from app.database import SessionLocal
    from app.models import Facture

    s = _scenario(client, h, sens)
    with SessionLocal() as db:
        db.add(Facture(reference="FAC-W-" + uuid.uuid4().hex[:6], type_facture=s["facture"]["type_facture"],
                       date_facture=date.today(), date_echeance=date.today(), montant=100000,
                       id_commande=s["bon"]["id_commande"], id_utilisateur=s["mv"]["id_utilisateur"],
                       **{s["cle"]: s["mv"][s["cle"]]}))
        db.commit()
    assert _valider(client, h, s["mv"]).status_code == 400
