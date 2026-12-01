"""Le mode de paiement impose le type de compte : saisie, modification, validation, reglements, regularisation et assistant."""
import uuid
from datetime import date

from app.database import SessionLocal
from app.models import MouvementTresorerie


def _modes(client, h):
    return {m["libelle_mode"]: m["id_mode"] for m in client.get("/api/modes-paiement", headers=h).json()}


def _compte(client, h, type_compte, solde="100000"):
    r = client.post("/api/comptes", json={"libelle_compte": f"ZA {uuid.uuid4().hex[:6]}", "type_compte": type_compte, "solde_initial": solde,
                                          "date_ouverture": "2020-01-01"}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def _depense(ref, id_compte, id_mode):
    return {"date_mouvement": date.today().isoformat(), "libelle": "ZA", "montant": "1000", "type_mouvement": "DECAISSEMENT",
            "id_compte": id_compte, "id_categorie": ref["cats"]["Transport"], "id_mode": id_mode}


def test_chaque_mode_n_accepte_que_son_type_de_compte(client, h, ref):
    modes = _modes(client, h)
    comptes = {t: _compte(client, h, t) for t in ("CAISSE", "BANQUE", "MOBILE_MONEY")}
    attendus = {"ESPECES": "CAISSE", "VIREMENT": "BANQUE", "CHEQUE": "BANQUE", "MOBILE_MONEY": "MOBILE_MONEY"}
    for mode, bon in attendus.items():
        for type_compte, c in comptes.items():
            r = client.post("/api/mouvements", json=_depense(ref, c["id_compte"], modes[mode]), headers=h)
            assert r.status_code == (201 if type_compte == bon else 400), f"{mode} sur {type_compte} : {r.text}"


def test_modification_et_validation_controlees(client, h, ref):
    modes, caisse, banque = _modes(client, h), _compte(client, h, "CAISSE"), _compte(client, h, "BANQUE")
    mv = client.post("/api/mouvements", json=_depense(ref, caisse["id_compte"], modes["ESPECES"]), headers=h).json()
    url = f"/api/mouvements/{mv['id_mouvement']}"
    assert client.put(url, json=_depense(ref, caisse["id_compte"], modes["VIREMENT"]), headers=h).status_code == 400
    with SessionLocal() as db:  # saisie anterieure a la regle : virement enregistre sur une caisse
        db.get(MouvementTresorerie, mv["id_mouvement"]).id_mode = modes["VIREMENT"]
        db.commit()
    r = client.post(url + "/valider", headers=h)
    assert r.status_code == 400 and "compte bancaire" in r.json()["detail"]
    assert client.put(url, json=_depense(ref, banque["id_compte"], modes["VIREMENT"]), headers=h).status_code == 200
    assert client.post(url + "/valider", headers=h).status_code == 200


def test_regularisation_d_un_ecart_bancaire_par_virement(client, h):
    banque = _compte(client, h, "BANQUE", "5000")
    r = client.post("/api/rapprochements", json={"id_compte": banque["id_compte"], "date_rapprochement": date.today().isoformat(),
                                                 "solde_reference": "4000"}, headers=h)
    assert r.status_code == 201, r.text
    r = client.post(f"/api/rapprochements/{r.json()['id_rapprochement']}/regulariser", json={}, headers=h)
    assert r.status_code == 201, r.text
    mv = next(m for m in client.get("/api/mouvements", params={"id_compte": banque["id_compte"]}, headers=h).json())
    assert mv["mode_libelle"] == "VIREMENT"
    assert client.post(f"/api/mouvements/{mv['id_mouvement']}/valider", headers=h).status_code == 200


def test_assistant_deduit_le_compte_du_mode_et_le_mode_du_compte(client, h):
    from app.services.assistant.langage import norm
    from app.services.modes import completer_compte_mode
    from app.models import CompteTresorerie, ModePaiement
    from sqlalchemy import select

    _compte(client, h, "BANQUE")
    with SessionLocal() as db:
        modes = list(db.scalars(select(ModePaiement)))
        caisse = db.scalar(select(CompteTresorerie).where(CompteTresorerie.libelle_compte == "Caisse principale"))
        banque = db.scalar(select(CompteTresorerie).where(CompteTresorerie.libelle_compte == "Compte bancaire"))
        lire = lambda phrase, comptes, compte=None: completer_compte_mode(norm(phrase), comptes, modes, compte, norm)
        c, m, _ = lire("depense de 5000 par virement", [caisse, banque])
        assert (c, m.libelle_mode) == (banque, "VIREMENT")                 # seul compte bancaire : choisi d'office
        c, m, _ = lire("depense de 5000", [caisse, banque], banque)
        assert m.libelle_mode == "VIREMENT"                                # compte cite : le mode suit
        c, m, possibles = lire("depense par cheque", [caisse, banque, db.get(CompteTresorerie, _compte(client, h, "BANQUE")["id_compte"])])
        assert c is None and caisse not in possibles and len(possibles) == 2  # plusieurs banques : on demande
