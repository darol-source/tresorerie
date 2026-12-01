"""Lecture d'un bon de commande ou d'un devis PDF (modele Odoo « Commande n° ... »). Lecture sur le serveur, rien n'est envoye ailleurs.

L'application ne fait que PROPOSER les valeurs : l'utilisateur les verifie face au document avant d'enregistrer.
Seuls les PDF contenant du texte sont lus (pas les scans ni les photos)."""
import io
import re
import unicodedata
from collections import Counter
from datetime import date, datetime, timedelta
from decimal import Decimal

PAGES_MAX = 10
MONTANT = r"(\d{1,3}(?:[ .]\d{3})*,\d{2,3}|\d+,\d{2,3})"
DEVISE = r"\s*(?:Ar|MGA)\b"


class LectureImpossible(Exception):
    """Message destine a l'utilisateur."""


def texte_du_pdf(contenu: bytes) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as e:  # l'application demarre meme sans la bibliotheque
        raise LectureImpossible("La lecture des PDF n'est pas installée sur le serveur (pip install -r requirements.txt)") from e
    try:
        lecteur = PdfReader(io.BytesIO(contenu))
        if lecteur.is_encrypted:
            raise LectureImpossible("Ce PDF est protégé par un mot de passe : saisissez la commande à la main")
        if len(lecteur.pages) > PAGES_MAX:
            raise LectureImpossible(f"Ce PDF dépasse {PAGES_MAX} pages : vérifiez qu'il s'agit d'un seul bon de commande")
        texte = "\n".join(p.extract_text(extraction_mode="layout") or "" for p in lecteur.pages)
    except LectureImpossible:
        raise
    except Exception as e:  # fichier abîmé ou non conforme
        raise LectureImpossible("Ce fichier PDF est illisible : saisissez la commande à la main") from e
    texte = texte.replace("\xa0", " ").replace("\u202f", " ")
    if len(texte.strip()) < 20:
        raise LectureImpossible("Ce PDF ne contient pas de texte (scan ou photo) : saisissez la commande à la main")
    return texte


def _montant(s: str) -> Decimal:
    return Decimal(s.replace(" ", "").replace(".", "").replace(",", ".")).quantize(Decimal("0.01"))


def _ligne_montant(texte: str, libelle: str) -> list[Decimal]:
    return [_montant(m) for m in re.findall(rf"^\s*(?:.*\s{{2,}})?{libelle}\s+{MONTANT}{DEVISE}\s*$", texte, re.M | re.I)]


def _colonnes(entete: str) -> tuple[str | None, str]:
    """L'en-tete a deux colonnes : l'emetteur a gauche, le destinataire a droite.
    Renvoie (nom du destinataire : premiere ligne de droite, texte de la colonne de gauche)."""
    lignes = [li.rstrip() for li in entete.splitlines() if li.strip()]
    debuts = [m.end() for li in lignes for m in [re.search(r"\S\s{4,}(?=\S)", li)] if m]
    if not debuts:
        return None, entete
    limite = max(Counter(debuts).most_common(1)[0][0] - 3, 0)
    nom, gauche = None, []
    for li in lignes:
        avant, droite = li[:limite], li[limite:]
        if droite.strip() and avant.strip() and not avant.endswith("  "):  # longue ligne de gauche qui deborde
            gauche.append(li)
            continue
        gauche.append(avant)
        nom = nom or droite.strip() or None
    return nom, "\n".join(gauche)


def analyser(texte: str) -> dict:
    """Valeurs trouvees dans le texte, et alertes sur tout ce qui merite verification. Une valeur absente vaut None."""
    r: dict = {k: None for k in ("numero_document", "type_commande", "date_commande", "date_paiement_prevue", "montant", "montant_ht", "taxes",
                                 "destinataire", "emetteur", "reference_client", "designation")}
    alertes: list[str] = []
    titre = re.search(r"^\s*(Bon de commande(?: fournisseur)?|Commande(?: fournisseur)?|Devis|Demande de prix)\s*n\s*[°ºo]\s*:?\s*(\S+)", texte, re.M | re.I)
    if titre:
        r["numero_document"] = titre.group(2)[:60]
        r["type_commande"] = "DEVIS" if titre.group(1).lower() in ("devis", "demande de prix") else "BON_COMMANDE"
        if r["type_commande"] == "BON_COMMANDE" and r["numero_document"].upper().startswith("DEV"):
            alertes.append("Le document s'intitule « Commande » mais son numéro commence par « DEV » : vérifiez qu'il est confirmé, sinon choisissez « Devis ».")
    else:
        alertes.append("Numéro du document introuvable.")

    jour = re.search(r"Date (?:de commande|de la commande|du devis|de devis)\s*:?[\s\S]{0,200}?(\d{2}/\d{2}/\d{4})", texte, re.I)
    if jour:
        try:
            r["date_commande"] = datetime.strptime(jour.group(1), "%d/%m/%Y").date()
        except ValueError:
            pass
    if not r["date_commande"]:
        alertes.append("Date de la commande introuvable.")
    elif r["date_commande"] > date.today():
        alertes.append("La date de la commande est dans le futur : vérifiez-la.")

    delai = re.search(r"Conditions? de (?:règlement|reglement|paiement)\s*:?\s*([^\n]*)", texte, re.I)
    if delai and r["date_commande"]:
        condition = delai.group(1).strip()
        jours = re.fullmatch(r"(\d{1,3})\s*jours?(?:\s*nets?)?", condition, re.I)
        if jours:
            r["date_paiement_prevue"] = r["date_commande"] + timedelta(days=int(jours.group(1)))
        elif re.search(r"imm[ée]diat|comptant", condition, re.I):
            r["date_paiement_prevue"] = r["date_commande"]
        else:
            alertes.append(f"Conditions de règlement « {condition[:60]} » : indiquez vous-même la date de paiement prévue.")
    if not r["date_paiement_prevue"] and not any("règlement" in a for a in alertes):
        alertes.append("Délai de paiement introuvable : indiquez la date de paiement prévue.")

    total = _ligne_montant(texte, r"(?:Total TTC|Montant TTC|Total)")
    ht = _ligne_montant(texte, r"(?:Montant HT|Total HT|Montant hors taxes)")
    taxes = _ligne_montant(texte, r"(?:TVA|Taxes?)(?:\s*\([^)]*\))?(?:\s*\d+\s*%)?")
    r["montant_ht"] = ht[-1] if ht else None
    r["taxes"] = sum(taxes) if taxes else None
    if total:
        r["montant"] = total[-1]
        if r["montant_ht"] is not None and abs(r["montant_ht"] + (r["taxes"] or 0) - r["montant"]) > 1:
            alertes.append("Le total ne correspond pas au montant hors taxes plus les taxes : vérifiez le montant.")
        elif r["montant_ht"] is None:
            alertes.append("Montant hors taxes absent : le total n'a pas pu être contrôlé.")
    else:
        alertes.append("Montant total en ariary introuvable.")

    entete = texte[:titre.start()] if titre else ""
    r["destinataire"], gauche = _colonnes(entete)
    # l'emetteur n'est souvent ecrit que dans son logo : son nom est deduit de l'adresse e-mail de la colonne de gauche
    courriel = re.search(r"[\w.+-]+@([\w-]+)\.", gauche)
    r["emetteur"] = courriel.group(1).upper() if courriel else None

    bc = re.search(r"(?:SUIVANT|SELON)\s+(?:VOTRE\s+)?(?:BC|BON DE COMMANDE)\s*(?:N\s*[°º])?\s*:?\s*([A-Z0-9][\w/-]*)", texte, re.I)
    r["reference_client"] = bc.group(1) if bc else None
    article = re.search(r"^\s*\[[^\]]+\]\s*(.+?)\s{2,}", texte, re.M)
    r["designation"] = article.group(1).strip() if article else None

    if not r["numero_document"] and r["montant"] is None:
        raise LectureImpossible("Ce document n'est pas reconnu comme un bon de commande : saisissez-le à la main")
    return {**r, "alertes": alertes}


def normaliser(nom: str) -> str:
    """Pour comparer deux noms : sans accents, ponctuation ni forme juridique."""
    n = unicodedata.normalize("NFKD", nom or "").encode("ascii", "ignore").decode().upper()
    mots = [m for m in re.split(r"[^A-Z0-9]+", n) if m and m not in {"SA", "SARL", "SARLU", "SAS", "SASU", "EURL", "STE", "SOCIETE", "ETS"}]
    return "".join(mots)
