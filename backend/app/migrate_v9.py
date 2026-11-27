"""Migration v9 : recette liee a un bon de commande (mouvement_tresorerie.id_commande), pour le reglement en une seule fois.

AJOUT UNIQUEMENT. A lancer apres migrate_v5 et avant de redemarrer. Usage : python -m app.migrate_v9   (idempotent)"""
from sqlalchemy import inspect, text

from . import models  # noqa: F401
from .database import Base, engine


def run() -> bool:
    Base.metadata.create_all(engine)
    colonnes = {c["name"] for c in inspect(engine).get_columns("mouvement_tresorerie")}
    ajoutee = "id_commande" not in colonnes
    if ajoutee:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE mouvement_tresorerie ADD COLUMN id_commande INTEGER NULL"))
            if engine.dialect.name == "mysql":
                conn.execute(text("ALTER TABLE mouvement_tresorerie ADD CONSTRAINT fk_mouvement_commande "
                                  "FOREIGN KEY (id_commande) REFERENCES commande(id_commande)"))
                conn.execute(text("CREATE INDEX ix_mouvement_id_commande ON mouvement_tresorerie (id_commande)"))
        print("Colonne mouvement_tresorerie.id_commande ajoutee.")
    print("Migration v9 terminee.")
    return ajoutee


if __name__ == "__main__":
    run()
