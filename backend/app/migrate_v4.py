"""Migration v4 : ajoute mouvement_tresorerie.reference_paiement (reference Mvola, Orange Money, Airtel Money ou bancaire).

AJOUT UNIQUEMENT : une colonne facultative et son index ; les operations existantes restent intactes (reference vide).
Usage : python -m app.migrate_v4   (idempotent : peut etre relance sans effet)"""
from sqlalchemy import inspect, text

from . import models  # noqa: F401  (enregistre toutes les tables)
from .database import Base, engine


def run() -> bool:
    Base.metadata.create_all(engine)  # tables manquantes uniquement
    inspecteur = inspect(engine)
    colonnes = {c["name"] for c in inspecteur.get_columns("mouvement_tresorerie")}
    ajoutee = "reference_paiement" not in colonnes
    if ajoutee:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE mouvement_tresorerie ADD COLUMN reference_paiement VARCHAR(80) NULL"))
        print("Colonne reference_paiement ajoutee.")
    existants = {i["name"] for i in inspecteur.get_indexes("mouvement_tresorerie")}
    if "ix_mouvement_tresorerie_reference_paiement" not in existants:
        with engine.begin() as conn:
            conn.execute(text("CREATE INDEX ix_mouvement_tresorerie_reference_paiement ON mouvement_tresorerie (reference_paiement)"))
        print("Index cree.")
    print("Migration v4 terminee.")
    return ajoutee


if __name__ == "__main__":
    run()
