"""Migration v7 : categorie sur les previsions recurrentes (prevision_recurrente.id_categorie), pour alimenter les budgets.

AJOUT UNIQUEMENT. A lancer apres migrate_v6 et avant de redemarrer. Usage : python -m app.migrate_v7   (idempotent)"""
from sqlalchemy import inspect, text

from . import models  # noqa: F401
from .database import Base, engine


def run() -> bool:
    Base.metadata.create_all(engine)
    colonnes = {c["name"] for c in inspect(engine).get_columns("prevision_recurrente")}
    ajoutee = "id_categorie" not in colonnes
    if ajoutee:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE prevision_recurrente ADD COLUMN id_categorie INTEGER NULL"))
            if engine.dialect.name == "mysql":
                conn.execute(text("ALTER TABLE prevision_recurrente ADD CONSTRAINT fk_recurrence_categorie "
                                  "FOREIGN KEY (id_categorie) REFERENCES categorie(id_categorie)"))
        print("Colonne prevision_recurrente.id_categorie ajoutee.")
    print("Migration v7 terminee.")
    return ajoutee


if __name__ == "__main__":
    run()
