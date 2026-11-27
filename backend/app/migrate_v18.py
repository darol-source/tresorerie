"""Migration v18 : echeancier des creances et dettes (table echeance_facture + facture.mode_reglement).

AJOUT UNIQUEMENT. Les factures existantes passent en mode UNE_FOIS (une echeance, paiements partiels permis comme avant).
Usage : python -m app.migrate_v18   (idempotent)"""
from sqlalchemy import inspect, text

from . import models  # noqa: F401
from .database import Base, engine


def run() -> bool:
    Base.metadata.create_all(engine)  # cree echeance_facture si elle manque
    colonnes = {c["name"] for c in inspect(engine).get_columns("facture")}
    ajoutee = "mode_reglement" not in colonnes
    if ajoutee:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE facture ADD COLUMN mode_reglement VARCHAR(10) NOT NULL DEFAULT 'UNE_FOIS'"))
        print("Colonne facture.mode_reglement ajoutee.")
    print("Migration v18 terminee.")
    return ajoutee


if __name__ == "__main__":
    run()
