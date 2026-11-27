import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from .database import get_db
from .models import Utilisateur
from .security import decode_token

oauth2 = OAuth2PasswordBearer(tokenUrl="/api/auth/login")

ADMIN = "ADMINISTRATEUR"
DG = "DIRECTEUR_GENERAL"
RF = "RESPONSABLE_FINANCIER"
CAISSIER = "CAISSIER"
COMPTABLE = "COMPTABLE"

# L'administrateur gere l'application (utilisateurs, roles, journal), pas l'argent : aucun droit financier.
# Seul le directeur general valide, y compris ses propres operations (pas de regle « pas d'auto-validation »).
ROLES_VALIDATION = (DG,)
ROLES_VALIDATION_ELEVEE = (DG,)
ROLES_SAISIE = (DG, RF, CAISSIER)
ROLES_AUDIT = (ADMIN, DG, RF, COMPTABLE)


def get_current_user(request: Request, token: str = Depends(oauth2), db: Session = Depends(get_db)) -> Utilisateur:
    erreur = HTTPException(status.HTTP_401_UNAUTHORIZED, "Authentification invalide")
    try:
        payload = decode_token(token)
        user = db.get(Utilisateur, int(payload["sub"]))
    except (jwt.PyJWTError, KeyError, ValueError):
        raise erreur
    if not user or not user.actif:
        raise erreur
    # Sert au journal d'activité : qui agit, depuis quelle adresse
    db.info["audit_user"] = (user.id_utilisateur, f"{user.prenom} {user.nom}".strip(), request.client.host if request.client else None)
    return user


def require_roles(*roles: str):
    def verifier(user: Utilisateur = Depends(get_current_user)) -> Utilisateur:
        if user.role_libelle not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Permission insuffisante")
        return user

    return verifier


def interdire_admin(user: Utilisateur = Depends(get_current_user)) -> None:
    """Dependance des routeurs financiers : l'administrateur de l'application n'a pas acces a la tresorerie."""
    if user.role_libelle == ADMIN:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "L'administrateur gere l'application, pas la tresorerie")
