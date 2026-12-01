"""Verrouillage : configuration et SQL produit pour MySQL (la concurrence reelle se verifie avec verif_concurrence_mysql.py)."""
from sqlalchemy.dialects import mysql
from sqlalchemy.exc import OperationalError

from app.database import options_moteur, verrouiller_ligne
from app.models import Commande, Facture, MouvementTresorerie, Transfert


def test_mysql_en_read_committed():
    for url in ("mysql+pymysql://u:p@localhost/x", "mariadb+pymysql://u:p@localhost/x"):
        assert options_moteur(url)["isolation_level"] == "READ COMMITTED"
    assert "isolation_level" not in options_moteur("sqlite:///./x.db")


def test_le_verrou_ne_porte_que_sur_la_ligne_demandee():
    for modele in (MouvementTresorerie, Commande, Facture, Transfert):
        requetes = []

        class Session:
            def execute(self, stmt):
                requetes.append(str(stmt.compile(dialect=mysql.dialect())))

            def get(self, m, identifiant, populate_existing):
                assert populate_existing is True

        verrouiller_ligne(Session(), modele, 1)
        assert requetes[0].endswith("FOR UPDATE") and "JOIN" not in requetes[0]


def test_interblocage_renvoie_409(client, h, monkeypatch):
    from app.routers import mouvements

    for code in (1205, 1213):
        def echec(*a, **k):
            raise OperationalError("SELECT", {}, Exception(code, "conflit"))

        monkeypatch.setattr(mouvements, "charger", echec)
        r = client.post("/api/mouvements/1/valider", headers=h)
        assert r.status_code == 409 and "reessayez" in r.json()["detail"]
