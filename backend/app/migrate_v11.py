"""Migration v11 : categorie sur les factures (facture.id_categorie) : les dettes directes portent une categorie hors achat.

AJOUT UNIQUEMENT. Usage : python -m app.migrate_v11   (idempotent)"""
from sqlalchemy import inspect, text

from . import models  # noqa: F401
from .database import Base, engine


def run() -> bool:
    Base.metadata.create_all(engine)
    colonnes = {c["name"] for c in inspect(engine).get_columns("facture")}
    ajoutee = "id_categorie" not in colonnes
    if ajoutee:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE facture ADD COLUMN id_categorie INTEGER NULL"))
            if engine.dialect.name == "mysql":
                conn.execute(text("ALTER TABLE facture ADD CONSTRAINT fk_facture_categorie "
                                  "FOREIGN KEY (id_categorie) REFERENCES categorie(id_categorie)"))
        print("Colonne facture.id_categorie ajoutee.")
    print("Migration v11 terminee.")
    return ajoutee


if __name__ == "__main__":
    run()
