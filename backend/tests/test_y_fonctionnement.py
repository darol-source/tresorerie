"""Previsions realisees, alertes des paiements par mois et lecture des references par l'assistant."""
import uuid
from datetime import date, timedelta

from app.services.assistant.langage import montant, norm


def _creer(client, h, chemin, corps):
    r = client.post(chemin, json=corps, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def _prevision(client, h):
    return _creer(client, h, "/api/previsions", {"type_prevision": "DECAISSEMENT", "date_prevue": date.today().isoformat(),
                                                 "montant": "5000", "libelle": "Y " + uuid.uuid4().hex[:6]})


def _etat(client, h, p):
    return next(x for x in client.get("/api/previsions", headers=h).json() if x["id_prevision"] == p["id_prevision"])


def test_prevision_realisee_par_une_operation_validee_une_seule_fois(client, h, ref):
    p1, p2 = _prevision(client, h), _prevision(client, h)
    mv = _creer(client, h, "/api/mouvements", {"date_mouvement": date.today().isoformat(), "libelle": "Y", "montant": "5000",
                                               "type_mouvement": "DECAISSEMENT", "id_compte": ref["caisse"]["id_compte"],
                                               "id_categorie": ref["cats"]["Transport"], "id_mode": ref["mode"]})
    realiser = lambda p: client.post(f"/api/previsions/{p['id_prevision']}/realiser", json={"id_mouvement": mv["id_mouvement"]}, headers=h)
    assert realiser(p1).status_code == 400  # brouillon
    assert client.post(f"/api/mouvements/{mv['id_mouvement']}/valider", headers=h).status_code == 200
    assert realiser(p1).status_code == 200
    assert realiser(p2).status_code == 400  # operation deja utilisee
    r = client.post(f"/api/mouvements/{mv['id_mouvement']}/annuler", json={"motif": "erreur"}, headers=h)
    assert r.status_code == 200, r.text
    assert _etat(client, h, p1)["statut"] == "PREVU" and _etat(client, h, p1)["id_mouvement"] is None


def test_mensualite_en_retard_notifiee(client, h, ref):
    f = _creer(client, h, "/api/fournisseurs", {"nom_fournisseur": "Y " + uuid.uuid4().hex[:6]})
    debut = date.today() - timedelta(days=100)
    dette = _creer(client, h, "/api/factures", {
        "type_facture": "DETTE", "date_facture": debut.isoformat(), "date_echeance": debut.isoformat(), "montant": "1200000",
        "id_fournisseur": f["id_fournisseur"], "id_categorie": ref["cats"]["Transport"], "mode_reglement": "PAR_MOIS",
        "nb_mensualites": 24, "date_premiere_echeance": debut.isoformat()})
    for _ in range(2):  # pas de doublon a la seconde consultation
        notes = [n for n in client.get("/api/notifications", headers=h).json() if dette["reference"] in n["message"]]
        assert len(notes) == 1 and notes[0]["type_notification"] == "FACTURE_RETARD"
        assert "mensualite 1" in notes[0]["message"] and "100 jour" in notes[0]["message"]


def test_une_reference_n_est_pas_un_montant():
    for reference in ("FAC-C-20261130-123456", "FAC-F-20261130-2F9A5F", "DEP-20261130-ABCDEF"):
        assert montant(norm(f"Paye {reference}")) is None
        assert montant(norm(f"Paye 9 000 Ar de {reference}")) == 9000
