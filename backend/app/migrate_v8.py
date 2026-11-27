"""Migration v8 : categorie sur les devis et bons de commande (commande.id_categorie), pour alimenter les budgets.

AJOUT UNIQUEMENT. A lancer apres migrate_v5 et avant de redemarrer. Usage : python -m app.migrate_v8   (idempotent)"""
from sqlalchemy import inspect, text

from . import models  # noqa: F401
from .database import Base, engine


def run() -> bool:
    Base.metadata.create_all(engine)
    colonnes = {c["name"] for c in inspect(engine).get_columns("commande")}
    ajoutee = "id_categorie" not in colonnes
    if ajoutee:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE commande ADD COLUMN id_categorie INTEGER NULL"))
            if engine.dialect.name == "mysql":
                conn.execute(text("ALTER TABLE commande ADD CONSTRAINT fk_commande_categorie "
                                  "FOREIGN KEY (id_categorie) REFERENCES categorie(id_categorie)"))
        print("Colonne commande.id_categorie ajoutee.")
    print("Migration v8 terminee.")
    return ajoutee


if __name__ == "__main__":
    run()
