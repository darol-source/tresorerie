"""Migration v10 : categorie.exige_bon_commande (les depenses de cette categorie exigent un bon de commande fournisseur).

AJOUT UNIQUEMENT : colonne a FAUX par defaut, donc aucune categorie existante ne change de comportement.
Usage : python -m app.migrate_v10   (idempotent)"""
from sqlalchemy import inspect, text

from . import models  # noqa: F401
from .database import Base, engine


def run() -> bool:
    Base.metadata.create_all(engine)
    colonnes = {c["name"] for c in inspect(engine).get_columns("categorie")}
    ajoutee = "exige_bon_commande" not in colonnes
    if ajoutee:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE categorie ADD COLUMN exige_bon_commande BOOLEAN NOT NULL DEFAULT 0"))
        print("Colonne categorie.exige_bon_commande ajoutee.")
    print("Migration v10 terminee.")
    return ajoutee


if __name__ == "__main__":
    run()
