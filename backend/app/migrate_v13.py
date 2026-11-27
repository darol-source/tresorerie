"""Migration v13 : categorie.reservee_reglement (categories reservees au reglement d'une creance ou d'une dette).

Ajoute la colonne (faux par defaut) puis marque les categories dont le nom evoque ce reglement :
  - recettes contenant « creance »  (ex. Encaissement de creance)
  - depenses contenant « dette »    (ex. Decaissement de regularisation de dette)
Les creances et dettes sont deja comptees dans les previsions : ces categories sont donc interdites dans les previsions et dans les
recettes/depenses saisies a la main. D'autres categories (ex. Recouvrement clients) peuvent etre cochees depuis la page Categories.
Aucune donnee supprimee. Usage : python -m app.migrate_v13   (idempotent)"""
from sqlalchemy import inspect, text

from . import models  # noqa: F401
from .database import Base, engine


def run() -> list[str]:
    Base.metadata.create_all(engine)
    colonnes = {c["name"] for c in inspect(engine).get_columns("categorie")}
    with engine.begin() as conn:
        if "reservee_reglement" not in colonnes:
            conn.execute(text("ALTER TABLE categorie ADD COLUMN reservee_reglement BOOLEAN NOT NULL DEFAULT 0"))
            print("Colonne categorie.reservee_reglement ajoutee.")
        cible = ("reservee_reglement = 0 AND exige_bon_commande = 0 AND ("
                 "(nature = 'RECETTE' AND (LOWER(libelle_categorie) LIKE '%creance%' OR LOWER(libelle_categorie) LIKE '%créance%')) OR "
                 "(nature = 'DEPENSE' AND LOWER(libelle_categorie) LIKE '%dette%'))")
        noms = [r[0] for r in conn.execute(text(f"SELECT libelle_categorie FROM categorie WHERE {cible}"))]
        if noms:
            conn.execute(text(f"UPDATE categorie SET reservee_reglement = 1 WHERE {cible}"))
    print("Categories marquees : " + ", ".join(noms) if noms else "Aucune categorie a marquer (deja faite, ou aucun nom ne contient « creance » / « dette »).")
    print("Migration v13 terminee.")
    return noms


if __name__ == "__main__":
    run()
