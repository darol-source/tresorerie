"""Documents justificatifs joints : verification, enregistrement et envoi."""
import os
import uuid

from fastapi import HTTPException, UploadFile
from fastapi.responses import FileResponse

from ..config import settings

# type reconnu a son contenu (et non au nom du fichier)
SIGNATURES = {b"%PDF": (".pdf", "application/pdf"), b"\x89PNG": (".png", "image/png"), b"\xff\xd8\xff": (".jpg", "image/jpeg")}


async def lire_document(fichier: UploadFile, extensions: tuple[str, ...] = (".pdf",)) -> tuple[bytes, str]:
    """Renvoie (contenu, extension) ; refuse un fichier trop gros ou d'un autre type."""
    contenu = await fichier.read(settings.taille_max_fichier + 1)
    if len(contenu) > settings.taille_max_fichier:
        raise HTTPException(400, "Fichier trop volumineux (5 Mo maximum)")
    for debut, (extension, _) in SIGNATURES.items():
        if contenu.startswith(debut) and extension in extensions:
            return contenu, extension
    raise HTTPException(400, "Choisissez un fichier PDF" if extensions == (".pdf",) else "Choisissez un fichier PDF, JPG ou PNG")


def enregistrer(contenu: bytes, extension: str) -> str:
    os.makedirs(settings.upload_dir, exist_ok=True)
    nom = f"{uuid.uuid4().hex}{extension}"
    with open(os.path.join(settings.upload_dir, nom), "wb") as f:
        f.write(contenu)
    return nom


def envoyer(nom: str) -> FileResponse:
    chemin = os.path.join(settings.upload_dir, os.path.basename(nom))
    if not os.path.exists(chemin):
        raise HTTPException(404, "Fichier introuvable")
    extension = os.path.splitext(chemin)[1]
    return FileResponse(chemin, media_type=next((t for e, t in SIGNATURES.values() if e == extension), None))
