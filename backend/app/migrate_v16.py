"""Migration v16 : l'administrateur n'a plus aucun droit financier ; seul le directeur general valide.

Aucune modification de la base : ce script verifie qu'au moins un directeur general actif existe, sinon plus personne ne pourrait
valider d'operation. S'il n'y en a pas, connectez-vous en administrateur, page Utilisateurs, et creez un utilisateur de role
DIRECTEUR_GENERAL. Usage : python -m app.migrate_v16"""
from sqlalchemy import func, select

from .database import SessionLocal
from .models import Role, Utilisateur


def run() -> int:
    with SessionLocal() as db:
        n = db.scalar(select(func.count()).select_from(Utilisateur).join(Role).where(
            Role.libelle_role == "DIRECTEUR_GENERAL", Utilisateur.actif.is_(True))) or 0
    if n:
        print(f"{n} directeur(s) general(aux) actif(s) : ils valideront les operations.")
    else:
        print("ATTENTION : aucun directeur general actif. Creez-en un (page Utilisateurs, connecte en administrateur), sinon personne ne peut valider.")
    print("Migration v16 terminee.")
    return n


if __name__ == "__main__":
    run()
