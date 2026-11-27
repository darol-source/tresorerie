"""Migration v5 : devis et bons de commande. Cree la table `commande` et ajoute facture.id_commande.

AJOUT UNIQUEMENT : une table et une colonne facultative ; les factures existantes restent intactes (id_commande vide).
A LANCER AVANT de redemarrer l'application (les requetes sur les factures lisent la nouvelle colonne).
Usage : python -m app.migrate_v5   (idempotent : peut etre relance sans effet)"""
from sqlalchemy import inspect, text

from . import models  # noqa: F401  (enregistre toutes les tables)
from .database import Base, engine


def run() -> bool:
    Base.metadata.create_all(engine)  # cree `commande` si elle manque
    colonnes = {c["name"] for c in inspect(engine).get_columns("facture")}
    ajoutee = "id_commande" not in colonnes
    if ajoutee:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE facture ADD COLUMN id_commande INTEGER NULL"))
            if engine.dialect.name == "mysql":
                conn.execute(text("ALTER TABLE facture ADD CONSTRAINT fk_facture_commande "
                                  "FOREIGN KEY (id_commande) REFERENCES commande(id_commande)"))
                conn.execute(text("CREATE INDEX ix_facture_id_commande ON facture (id_commande)"))
        print("Colonne facture.id_commande ajoutee.")
    print("Migration v5 terminee.")
    return ajoutee


if __name__ == "__main__":
    run()
