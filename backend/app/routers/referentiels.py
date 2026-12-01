from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import DG, RF, get_current_user, require_roles
from ..models import Budget, Categorie, Client, Fournisseur, ModePaiement, MouvementTresorerie, Prevision
from ..schemas import (CategorieIn, CategorieOut, ClientIn, ClientOut,
                       FournisseurIn, FournisseurOut, LierFournisseurIn, ModeOut)

ECRITURE = (DG, RF)


def verifier_nature_categorie(db: Session, obj: Categorie, data: CategorieIn) -> None:
    """La nature (RECETTE/DEPENSE) d'une categorie deja utilisee est figee : la changer retournerait
    retroactivement les rapports, budgets et previsions qui la referencent."""
    if obj.locative and (data.nature != obj.nature or not data.exige_bon_commande or data.reservee_reglement):
        raise HTTPException(400, "La categorie de location reste une categorie de recette liee a un contrat : seuls son nom et sa description changent")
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


# ---- Un fournisseur peut aussi etre un client : on relie les deux fiches (client.id_fournisseur_lie) ----
def _client(db: Session, id_client: int) -> Client:
    c = db.get(Client, id_client)
    if not c:
        raise HTTPException(404, "Client introuvable")
    return c


def _fournisseur(db: Session, id_fournisseur: int) -> Fournisseur:
    f = db.get(Fournisseur, id_fournisseur)
    if not f:
        raise HTTPException(404, "Fournisseur introuvable")
    return f


def _verifier_libres(client: Client, fournisseur: Fournisseur) -> None:
    if client.id_fournisseur_lie:
        raise HTTPException(409, f"Ce client est deja lie au fournisseur « {client.fournisseur_lie_nom} ».")
    if fournisseur.client_lie:
        raise HTTPException(409, f"Ce fournisseur est deja lie au client « {fournisseur.client_lie_nom} ».")


@clients.put("/{id_client}/lier-fournisseur", response_model=ClientOut)
def lier_client_a_un_fournisseur(id_client: int, data: LierFournisseurIn, db: Session = Depends(get_db),
                                 _=Depends(require_roles(*ECRITURE))):
    """Relie ce client a un fournisseur existant (meme entreprise ou personne)."""
    client, fournisseur = _client(db, id_client), _fournisseur(db, data.id_fournisseur)
    _verifier_libres(client, fournisseur)
    client.id_fournisseur_lie = fournisseur.id_fournisseur
    db.commit()
    db.refresh(client)
    return client


@clients.post("/{id_client}/creer-fournisseur", response_model=ClientOut, status_code=201)
def creer_fournisseur_pour_un_client(id_client: int, db: Session = Depends(get_db), _=Depends(require_roles(*ECRITURE))):
    """Cree la fiche fournisseur de ce client (coordonnees copiees) et relie les deux."""
    client = _client(db, id_client)
    if client.id_fournisseur_lie:
        raise HTTPException(409, f"Ce client est deja lie au fournisseur « {client.fournisseur_lie_nom} ».")
    f = Fournisseur(nom_fournisseur=client.nom_client, telephone=client.telephone, email=client.email, adresse=client.adresse)
    db.add(f)
    db.flush()
    client.id_fournisseur_lie = f.id_fournisseur
    db.commit()
    db.refresh(client)
    return client


@clients.put("/{id_client}/delier-fournisseur", response_model=ClientOut)
def delier_client_du_fournisseur(id_client: int, db: Session = Depends(get_db), _=Depends(require_roles(*ECRITURE))):
    """Supprime le lien ; les deux fiches et tout leur historique sont conserves."""
    client = _client(db, id_client)
    client.id_fournisseur_lie = None
    db.commit()
    db.refresh(client)
    return client


@fournisseurs.post("/{id_fournisseur}/creer-client", response_model=FournisseurOut, status_code=201)
def creer_client_pour_un_fournisseur(id_fournisseur: int, db: Session = Depends(get_db), _=Depends(require_roles(*ECRITURE))):
    """Cree la fiche client de ce fournisseur (coordonnees copiees) et relie les deux."""
    f = _fournisseur(db, id_fournisseur)
    if f.client_lie:
        raise HTTPException(409, f"Ce fournisseur est deja lie au client « {f.client_lie_nom} ».")
    c = Client(nom_client=f.nom_fournisseur, telephone=f.telephone, email=f.email, adresse=f.adresse, id_fournisseur_lie=f.id_fournisseur)
    db.add(c)
    db.commit()
    db.refresh(f)
    return f

modes = APIRouter(prefix="/modes-paiement", tags=["Modes de paiement"])


@modes.get("", response_model=list[ModeOut])
def lister_modes(db: Session = Depends(get_db), _=Depends(get_current_user)):
    return db.scalars(select(ModePaiement).order_by(ModePaiement.libelle_mode)).all()
