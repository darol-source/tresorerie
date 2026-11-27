"""Migration v15 : regularisation des ecarts de rapprochement (rapprochement.id_mouvement_ajustement).

AJOUT UNIQUEMENT. Usage : python -m app.migrate_v15   (idempotent)"""
from sqlalchemy import inspect, text

from . import models  # noqa: F401
from .database import Base, engine


def run() -> bool:
    Base.metadata.create_all(engine)
    colonnes = {c["name"] for c in inspect(engine).get_columns("rapprochement")}
    ajoutee = "id_mouvement_ajustement" not in colonnes
    if ajoutee:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE rapprochement ADD COLUMN id_mouvement_ajustement INTEGER NULL"))
            if engine.dialect.name == "mysql":
                conn.execute(text("ALTER TABLE rapprochement ADD CONSTRAINT fk_rapprochement_ajustement "
                                  "FOREIGN KEY (id_mouvement_ajustement) REFERENCES mouvement_tresorerie(id_mouvement)"))
        print("Colonne rapprochement.id_mouvement_ajustement ajoutee.")
    print("Migration v15 terminee.")
    return ajoutee


if __name__ == "__main__":
    run()
