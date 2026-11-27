"""Migration v17 : cloture de periode (table cloture_periode).

AJOUT UNIQUEMENT : une nouvelle table ; aucune donnee existante n'est touchee (aucune periode n'est cloturee au depart).
Usage : python -m app.migrate_v17   (idempotent)"""
from . import models  # noqa: F401
from .database import Base, engine


def run() -> None:
    Base.metadata.create_all(engine)
    print("Table cloture_periode prete.")
    print("Migration v17 terminee.")


if __name__ == "__main__":
    run()
