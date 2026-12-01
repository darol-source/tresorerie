"""Migration v19 : un fournisseur peut aussi etre un client (client.id_fournisseur_lie).

AJOUT UNIQUEMENT : une colonne nullable et un index unique. Aucune donnee modifiee ni supprimee ; aucun lien n'est cree
automatiquement (deux fiches de meme nom restent separees tant qu'on ne les relie pas depuis « Clients et fournisseurs »).
Usage : python -m app.migrate_v19   (idempotent)"""
from sqlalchemy import inspect, text

from . import models  # noqa: F401
from .database import Base, engine


def run() -> bool:
    Base.metadata.create_all(engine)
    colonnes = {c["name"] for c in inspect(engine).get_columns("client")}
    ajoutee = "id_fournisseur_lie" not in colonnes
    with engine.begin() as conn:
        if ajoutee:
            if engine.dialect.name == "mysql":
                conn.execute(text("ALTER TABLE client ADD COLUMN id_fournisseur_lie INT NULL, "
                                  "ADD CONSTRAINT fk_client_fournisseur_lie FOREIGN KEY (id_fournisseur_lie) "
                                  "REFERENCES fournisseur (id_fournisseur)"))
            else:
                conn.execute(text("ALTER TABLE client ADD COLUMN id_fournisseur_lie INTEGER NULL REFERENCES fournisseur (id_fournisseur)"))
            print("Colonne client.id_fournisseur_lie ajoutee.")
        index = {i["name"] for i in inspect(engine).get_indexes("client")}
        if "uq_client_fournisseur_lie" not in index:
            conn.execute(text("CREATE UNIQUE INDEX uq_client_fournisseur_lie ON client (id_fournisseur_lie)"))
            print("Index unique uq_client_fournisseur_lie cree.")
    print("Migration v19 terminee.")
    return ajoutee


if __name__ == "__main__":
    run()
