"""Migration v12 : marque comme « categorie d'achat » les categories de depense dont le nom commence par « Achat »
(ex. Achats, Achat de materiel), pour que les bons de commande fournisseur les proposent et que les dettes directes les excluent.

Aucune ligne n'est supprimee. Sans effet sur les autres categories ; vous pouvez ensuite cocher ou decocher la case
« Categorie d'achat » depuis la page Categories. Usage : python -m app.migrate_v12   (idempotent)"""
from sqlalchemy import text

from . import models  # noqa: F401
from .database import Base, engine


def run() -> int:
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        resultat = conn.execute(text(
            "UPDATE categorie SET exige_bon_commande = 1 "
            "WHERE nature = 'DEPENSE' AND LOWER(libelle_categorie) LIKE 'achat%' AND exige_bon_commande = 0"))
    n = resultat.rowcount or 0
    print(f"{n} categorie(s) marquee(s) comme categorie d'achat." if n else "Aucune categorie a marquer (deja faite, ou aucune ne commence par « Achat »).")
    print("Migration v12 terminee.")
    return n


if __name__ == "__main__":
    run()
