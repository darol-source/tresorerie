from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import ADMIN, DG, RF, get_current_user, require_roles
from ..models import Budget, Categorie, Client, Fournisseur, ModePaiement, MouvementTresorerie, Prevision
from ..schemas import (CategorieIn, CategorieOut, ClientIn, ClientOut,
                       FournisseurIn, FournisseurOut, ModeOut)

ECRITURE = (ADMIN, DG, RF)


def verifier_nature_categorie(db: Session, obj: Categorie, data: CategorieIn) -> None:
    """La nature (RECETTE/DEPENSE) d'une categorie deja utilisee est figee : la changer retournerait
    retroactivement les rapports, budgets et previsions qui la referencent."""
    if data.nature == obj.nature:
        return
    cle = obj.id_categorie
    utilisee = (db.scalar(select(MouvementTresorerie.id_mouvement).where(MouvementTresorerie.id_categorie == cle).limit(1))
                or db.scalar(select(Budget.id_budget).where(Budget.id_categorie == cle).limit(1))
                or db.scalar(select(Prevision.id_prevision).where(Prevision.id_categorie == cle).limit(1)))
    if utilisee:
        raise HTTPException(400, "La nature d'une categorie deja utilisee (operations, budgets ou previsions) ne peut pas "
                                 "etre modifiee : creez une nouvelle categorie et desactivez celle-ci.")


def crud_router(prefix: str, tag: str, Model, SchemaIn, SchemaOut, colonne_nom: str, verifier_modification=None) -> APIRouter:
    """Fabrique un CRUD (lister, creer, modifier, desactiver) pour une table de reference.
    verifier_modification(db, obj, data) : controle metier optionnel avant toute modification (leve HTTPException)."""
    router = APIRouter(prefix=prefix, tags=[tag])
    cle = list(Model.__table__.primary_key.columns)[0].name

    @router.get("", response_model=list[SchemaOut])
    def lister(q: str | None = None, db: Session = Depends(get_db), _=Depends(get_current_user)):
        stmt = select(Model).order_by(getattr(Model, colonne_nom))
        if q:
            stmt = stmt.where(getattr(Model, colonne_nom).ilike(f"%{q}%"))
        return db.scalars(stmt).all()

    @router.post("", response_model=SchemaOut, status_code=201)
    def creer(data: SchemaIn, db: Session = Depends(get_db), _=Depends(require_roles(*ECRITURE))):
        obj = Model(**data.model_dump())
        db.add(obj)
        db.commit()
        db.refresh(obj)
        return obj

    @router.put("/{identifiant}", response_model=SchemaOut)
    def modifier(identifiant: int, data: SchemaIn, db: Session = Depends(get_db),
                 _=Depends(require_roles(*ECRITURE))):
        obj = db.get(Model, identifiant)
        if not obj:
            raise HTTPException(404, "Introuvable")
        if verifier_modification:
            verifier_modification(db, obj, data)
        for champ, valeur in data.model_dump().items():
            setattr(obj, champ, valeur)
        db.commit()
        return obj

    @router.put("/{identifiant}/desactiver", response_model=SchemaOut)
    def desactiver(identifiant: int, db: Session = Depends(get_db), _=Depends(require_roles(*ECRITURE))):
        obj = db.get(Model, identifiant)
        if not obj:
            raise HTTPException(404, "Introuvable")
        obj.actif = False
        db.commit()
        return obj

    return router


categories = crud_router("/categories", "Categories", Categorie, CategorieIn, CategorieOut, "libelle_categorie",
                       verifier_modification=verifier_nature_categorie)
clients = crud_router("/clients", "Clients", Client, ClientIn, ClientOut, "nom_client")
fournisseurs = crud_router("/fournisseurs", "Fournisseurs", Fournisseur, FournisseurIn, FournisseurOut, "nom_fournisseur")

modes = APIRouter(prefix="/modes-paiement", tags=["Modes de paiement"])


@modes.get("", response_model=list[ModeOut])
def lister_modes(db: Session = Depends(get_db), _=Depends(get_current_user)):
    return db.scalars(select(ModePaiement).order_by(ModePaiement.libelle_mode)).all()
