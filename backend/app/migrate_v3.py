"""Migration v3 (phase 0 - fiabilite) : ajoute les index composites utilises par les calculs de tresorerie.

AJOUT UNIQUEMENT : aucune colonne, aucune table ni aucune donnee existante n'est modifiee ou supprimee.
Les index sont ceux declares dans models.py (mouvement_tresorerie, transfert) ; `create_all` ne les cree
pas sur une table deja existante, d'ou ce script.

Usage : python -m app.migrate_v3   (idempotent : peut etre relance sans effet)"""
from sqlalchemy import inspect

from . import models  # noqa: F401  (enregistre toutes les tables)
from .database import Base, engine

TABLES = ("mouvement_tresorerie", "transfert")


def run() -> list[str]:
    Base.metadata.create_all(engine)  # tables manquantes uniquement (aucune modification des existantes)
    crees: list[str] = []
    inspecteur = inspect(engine)
    for nom_table in TABLES:
        existants = {i["name"] for i in inspecteur.get_indexes(nom_table)}
        for index in Base.metadata.tables[nom_table].indexes:
            if index.name.endswith("_agr") and index.name not in existants:
                index.create(engine)
                crees.append(index.name)
    print(f"Index crees : {', '.join(crees)}" if crees else "Index deja a jour.")
    print("Migration v3 terminee.")
    return crees


if __name__ == "__main__":
    run()
