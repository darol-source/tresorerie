from sqlalchemy import create_engine, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import settings


def options_moteur(url: str) -> dict:
    """MySQL/MariaDB isolent par defaut en REPEATABLE READ : apres l'attente d'un verrou, une lecture simple verrait encore
    l'etat d'avant (solde ou reste a payer perime). READ COMMITTED relit les donnees validees par l'autre transaction."""
    options: dict = {"pool_pre_ping": True}
    if make_url(url).get_backend_name() in ("mysql", "mariadb"):
        options["isolation_level"] = "READ COMMITTED"
    return options


engine = create_engine(settings.database_url, **options_moteur(settings.database_url))
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def verrouiller_ligne(db: Session, modele, identifiant):
    """Verrouille UNE ligne jusqu'a la fin de la transaction, puis la relit. Renvoie None si elle n'existe pas.

    Le verrou porte sur la seule cle primaire : un FOR UPDATE sur l'objet complet verrouillerait aussi les tables jointes.
    A appeler avant de modifier l'objet (la relecture ecrase les changements non enregistres).
    Ordre a respecter pour eviter les interblocages : operation, commande, facture, compte. SQLite ignore FOR UPDATE."""
    cle = modele.__mapper__.primary_key[0]
    db.execute(select(cle).where(cle == identifiant).with_for_update())
    return db.get(modele, identifiant, populate_existing=True)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
