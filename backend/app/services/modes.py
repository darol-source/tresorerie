"""Le mode de paiement determine le type de compte : on ne verse pas un virement dans une caisse.

La meme table existe cote ecran (frontend/src/ModeEtCompte.jsx) : la modifier aux deux endroits.
Un mode ajoute plus tard et absent de la table reste accepte sur tous les comptes.
"""
from fastapi import HTTPException

from ..models import CompteTresorerie, ModePaiement, TypeCompte

TYPE_COMPTE_PAR_MODE = {
    "ESPECES": TypeCompte.CAISSE,
    "VIREMENT": TypeCompte.BANQUE,
    "CHEQUE": TypeCompte.BANQUE,
    "MOBILE_MONEY": TypeCompte.MOBILE_MONEY,
}
_NOM_TYPE = {TypeCompte.CAISSE: "une caisse", TypeCompte.BANQUE: "un compte bancaire", TypeCompte.MOBILE_MONEY: "un compte Mobile Money"}
_NOM_MODE = {"ESPECES": "en especes", "VIREMENT": "par virement", "CHEQUE": "par cheque", "MOBILE_MONEY": "par Mobile Money"}


def type_attendu(mode: ModePaiement) -> TypeCompte | None:
    return TYPE_COMPTE_PAR_MODE.get(mode.libelle_mode.upper())


def compatible(compte: CompteTresorerie, mode: ModePaiement) -> bool:
    return type_attendu(mode) in (None, compte.type_compte)


def verifier_compte_mode(compte: CompteTresorerie, mode: ModePaiement) -> None:
    if not compatible(compte, mode):
        raise HTTPException(400, f"Un paiement {_NOM_MODE[mode.libelle_mode.upper()]} doit utiliser {_NOM_TYPE[type_attendu(mode)]} : "
                                 f"« {compte.libelle_compte} » ne convient pas")


def mode_pour_compte(modes: list[ModePaiement], compte: CompteTresorerie) -> ModePaiement | None:
    """Mode par defaut d'un compte (especes pour une caisse, virement pour une banque...)."""
    for libelle, type_compte in TYPE_COMPTE_PAR_MODE.items():  # VIREMENT precede CHEQUE
        if type_compte == compte.type_compte:
            trouve = next((m for m in modes if m.libelle_mode.upper() == libelle), None)
            if trouve:
                return trouve
    return next((m for m in modes if type_attendu(m) is None), None)


def completer_compte_mode(phrase: str, comptes: list, modes: list, compte, norm) -> tuple:
    """Pour l'assistant : complete le compte et le mode a partir de la phrase.
    Retourne (compte, mode, comptes possibles). Si la phrase cite un compte et un mode incompatibles, ils sont gardes tels quels :
    la verification commune les refuse avec une explication."""
    mode = next((m for m in modes if norm(m.libelle_mode).replace("_", " ") in phrase or norm(m.libelle_mode)[:6] in phrase), None)
    possibles = [x for x in comptes if compatible(x, mode)] if mode else list(comptes)
    if not compte and mode and len(possibles) == 1:
        compte = possibles[0]
    if not mode:
        especes = next((m for m in modes if m.libelle_mode.upper() == "ESPECES"), modes[0] if modes else None)
        mode = mode_pour_compte(modes, compte) if compte else especes
    return compte, mode, possibles
