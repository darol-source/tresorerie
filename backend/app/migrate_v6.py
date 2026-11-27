"""Migration v6 : previsions recurrentes. Cree la table `prevision_recurrente` et ajoute prevision.id_recurrence.

AJOUT UNIQUEMENT : les previsions existantes restent intactes (id_recurrence vide).
A LANCER AVANT de redemarrer l'application. Usage : python -m app.migrate_v6   (idempotent)"""
from sqlalchemy import inspect, text

from . import models  # noqa: F401
from .database import Base, engine


def run() -> bool:
    Base.metadata.create_all(engine)
    colonnes = {c["name"] for c in inspect(engine).get_columns("prevision")}
    ajoutee = "id_recurrence" not in colonnes
    if ajoutee:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE prevision ADD COLUMN id_recurrence INTEGER NULL"))
            if engine.dialect.name == "mysql":
                conn.execute(text("ALTER TABLE prevision ADD CONSTRAINT fk_prevision_recurrence "
                                  "FOREIGN KEY (id_recurrence) REFERENCES prevision_recurrente(id_recurrence)"))
                conn.execute(text("CREATE INDEX ix_prevision_id_recurrence ON prevision (id_recurrence)"))
        print("Colonne prevision.id_recurrence ajoutee.")
    print("Migration v6 terminee.")
    return ajoutee


if __name__ == "__main__":
    run()
