"""Migration v14 : marque comme « categorie de vente » (exige un bon de commande client) les categories de recette dont le nom
commence par « Vente » (ex. Ventes). Aucune ligne supprimee ; vous pouvez cocher ou decocher la case depuis la page Categories.
Usage : python -m app.migrate_v14   (idempotent)"""
from sqlalchemy import text

from . import models  # noqa: F401
from .database import Base, engine


def run() -> list[str]:
    Base.metadata.create_all(engine)
    cible = "nature = 'RECETTE' AND LOWER(libelle_categorie) LIKE 'vente%' AND exige_bon_commande = 0 AND reservee_reglement = 0"
    with engine.begin() as conn:
        noms = [r[0] for r in conn.execute(text(f"SELECT libelle_categorie FROM categorie WHERE {cible}"))]
        if noms:
            conn.execute(text(f"UPDATE categorie SET exige_bon_commande = 1 WHERE {cible}"))
    print("Categories de vente marquees : " + ", ".join(noms) if noms else "Aucune categorie a marquer (deja faite, ou aucune ne commence par « Vente »).")
    print("Migration v14 terminee.")
    return noms


if __name__ == "__main__":
    run()
