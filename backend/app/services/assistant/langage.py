"""Langage de l'assistant : lecture des periodes, montants, dates et intentions dans une phrase francaise.

Module PUR (bibliotheque standard uniquement) : aucune base de donnees, aucun acces reseau. Il peut donc etre teste
isolement (tests/test_i_assistant_pur.py). Le code d'origine vient de assistant_integre.py, deplace sans modification
de comportement ; les ajouts sont en bas de fichier."""
import re
import unicodedata
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

MOIS = {"janvier": 1, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12}
MOIS_LIB = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]




def norm(texte: str) -> str:
    t = unicodedata.normalize("NFKD", texte.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"[’'`\-]", " ", t)
    t = re.sub(r"[^a-z0-9/%.,\s-]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def ar(v) -> str:
    return f"{float(v):,.0f}".replace(",", " ") + " Ar"


def fr(d) -> str:
    d = date.fromisoformat(str(d)[:10])
    return d.strftime("%d/%m/%Y")


def pluriel(n: int, mot: str) -> str:
    return f"{n} {mot}{'s' if n > 1 else ''}"


# ---------------------------------------------------------------- intentions
# (expression régulière sur le texte normalisé, poids). L'ordre sert à départager les égalités.
INTENTIONS = {
    "aide": [(r"\baide\b|que sais tu|que peux tu|sais tu faire|peux tu faire|fonctionnalite|comment (ca )?(marche|fonctionne)", 4)],
    "salut": [(r"^(bonjour|bonsoir|salut|hello|coucou|salama|salam)\b", 2)],
    "prevision": [(r"prevision|previsionnel|prevoir|projection|futur", 4),
                  (r"dans \d+ (jour|semaine|mois)|dans (un|une) (mois|semaine)|(mois|semaine) prochaine?|prochains? (jours|mois|semaines)", 5), (r"risque|manquer|a court", 1)],
    "attente": [(r"en attente|a valider|validation|brouillon|non valide", 4), (r"\bvalider\b", 2)],
    "rapprochement": [(r"rapprochement|ecarts?|releve|controle de caisse", 4)],
    "dernieres": [(r"derniere?s? (operation|transaction|mouvement|saisie|depense|recette)", 5), (r"(operation|transaction|mouvement)s? recente?s?", 5),
                  (r"historique des (operations|mouvements|transactions)", 4)],
    "budgets": [(r"budget", 4), (r"depasse|consomm|enveloppe", 2)],
    "creances": [(r"creance", 4), (r"me doit|me doivent|doit moi|impaye|recouvrement|a encaisser|a recevoir", 3), (r"factures? clients?", 3),
                 (r"clients?.*retard|retard.*clients?", 2), (r"client", 1), (r"retard", 1), (r"relance|rappel", 1)],
    "dettes": [(r"dette", 4), (r"dois je|je dois|nous devons|on doit|a payer|a regler", 3), (r"factures? fournisseurs?", 3), (r"fournisseur", 2), (r"retard", 1)],
    "categories": [(r"categorie", 4), (r"repartition|ventilation|poste|ou part|ou va|plus (grosse|gros|importante?)", 3)],
    "alertes": [(r"alerte|seuil|probleme|attention|urgent|anomalie|a surveiller|faible", 3)],
    "flux": [(r"recette|encaisse|entrees?", 2), (r"depense|decaisse|sorties?|charges?", 2), (r"bilan|resume|synthese|rapport|chiffre d affaires|\bca\b", 3), (r"variation|benefice|resultat", 2)],
    "solde": [(r"\bsolde\b", 3), (r"tresorerie", 2), (r"combien (j ai|ai je|il y a|me reste|reste)", 3), (r"disponible|en caisse|en banque|argent", 1), (r"\b(caisse|banque|mobile money)\b", 1)],
}


INTENTIONS.update({
    "transferts": [(r"transferts?", 6)],
    "commandes": [(r"bons? de commande|\bdevis\b|\bcommandes?\b", 6)],
    "liste_previsions": [(r"(liste|quelles|mes)( sont)?( les| des)? previsions|previsions? (en retard|saisies?|en attente|prevues?|recurrentes?)|recurrentes?", 10)],
    "clotures": [(r"clotur", 7)],
    "rappels": [(r"rappels? (envoye|par e ?mail|clients?)|historique des rappels|relances? envoyee|(mes|les|derniers) rappels", 7)],
    "journal": [(r"journal|qui a (valide|saisi|annule|modifie|cree|fait|supprime)|activite recente", 8)],
    "notifications": [(r"notifications?", 6)],
    "tiers": [(r"(liste|combien)( des| de| de mes)? (clients|fournisseurs)\b(?!.*(retard|doi|paye|impaye))|(mes|quels sont les) (clients|fournisseurs) ?$", 7)],
})


def intention(n: str, categories_citees: bool = False) -> tuple[str | None, int]:
    meilleur, score = None, 0
    for nom, regles in INTENTIONS.items():
        s = sum(p for rx, p in regles if re.search(rx, n))
        if nom == "categories" and categories_citees:
            s += 3
        if s > score:
            meilleur, score = nom, s
    return meilleur, score


# ---------------------------------------------------------------- périodes
def periode(n: str, t: date | None = None) -> tuple[date, date, str]:
    t = t or date.today()
    premier = lambda d: d.replace(day=1)
    fin_mois = lambda d: (d.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    if re.search(r"aujourd hui|ce jour", n):
        return t, t, "aujourd'hui"
    if re.search(r"\bhier\b", n):
        return t - timedelta(days=1), t - timedelta(days=1), "hier"
    if re.search(r"semaine (derniere|precedente|passee)", n):
        lundi = t - timedelta(days=t.weekday() + 7)
        return lundi, lundi + timedelta(days=6), "la semaine dernière"
    if re.search(r"cette semaine", n):
        return t - timedelta(days=t.weekday()), t, "cette semaine"
    if re.search(r"mois (dernier|precedent|passe)", n):
        fin = premier(t) - timedelta(days=1)
        return premier(fin), fin, "le mois dernier"
    if re.search(r"annee (derniere|precedente|passee)", n):
        return date(t.year - 1, 1, 1), date(t.year - 1, 12, 31), "l'année dernière"
    if re.search(r"cette annee|annee en cours|depuis janvier", n):
        return date(t.year, 1, 1), t, "cette année"
    if re.search(r"ce trimestre|trimestre en cours", n):
        return date(t.year, 3 * ((t.month - 1) // 3) + 1, 1), t, "ce trimestre"
    m = re.search(r"(\d+) derniers? jours|sur (\d+) jours|depuis (\d+) jours", n)
    if m:
        jours = int(next(g for g in m.groups() if g))
        return t - timedelta(days=jours), t, f"les {jours} derniers jours"
    if re.search(r"depuis le debut|depuis toujours|au total", n):
        return date(2000, 1, 1), t, "depuis le début"
    for nom, num in MOIS.items():
        if re.search(rf"\b{nom}\b", n):
            a = re.search(r"\b(20\d\d)\b", n)
            annee = int(a.group(1)) if a else (t.year if num <= t.month else t.year - 1)
            debut = date(annee, num, 1)
            return debut, min(fin_mois(debut), t) if (annee, num) == (t.year, t.month) else fin_mois(debut), f"{MOIS_LIB[num - 1]} {annee}"
    return premier(t), t, "ce mois-ci"


def a_une_periode(n: str) -> bool:
    return periode(n)[2] != "ce mois-ci" or bool(re.search(r"ce mois|mois en cours", n))




# references generees par l'application, telles que norm() les ecrit (« FAC-F-20261130-2F9A5F » -> « fac f 20261130 2f9a5f »)
REFERENCE = re.compile(r"\b(?:fac [cf]|rec|dep|trf|cmd) \d{8} [0-9a-f]{6}\b")


def montant(n: str) -> Decimal | None:
    sans_dates = re.sub(r"\d{1,2}/\d{1,2}(/\d{2,4})?", " ", REFERENCE.sub(" ", n))
    for m in re.finditer(r"(\d+(?:[ .]\d{3})*(?:[.,]\d+)?)\s*(millions?|mille|milliers?|k)?(?![a-z0-9])", sans_dates):
        brut = m.group(1).replace(" ", "")
        if re.fullmatch(r"\d{1,3}(\.\d{3})+", brut):
            brut = brut.replace(".", "")
        try:
            v = Decimal(brut.replace(",", "."))
        except InvalidOperation:
            continue
        unite = m.group(2) or ""
        v *= 1_000_000 if unite.startswith("million") else 1000 if unite else 1
        if v > 0:
            return v
    return None


def date_saisie(n: str) -> date:
    m = re.search(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", n)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        except ValueError:
            pass
    return date.today() - timedelta(days=1) if re.search(r"\bhier\b", n) else date.today()



CREATION = re.compile(r"^(?:\w+\s+)?(cree|creer|creez|ajoute|ajouter|ajoutez|enregistre|enregistrer|enregistrez|saisis|saisir|inscris|nouveau|nouvelle|prevois|planifie|programme|paie|paye|payez|regle|reglez)\b")



# ====================================================================== ajouts (assistant de conseil)
_date_saisie = date_saisie  # nom historique conserve

# Nouvelles intentions. Elles sont AJOUTEES apres les existantes : a score egal, une intention existante garde la priorite.
INTENTIONS["explication"] = [(r"pourquoi|qu est ce qui explique|explique moi|expliquer|a cause de quoi|d ou vient|raison de la (baisse|hausse)", 4)]
INTENTIONS["comparaison"] = [(r"compar|par rapport a|versus|\bvs\b|difference entre|evolution entre|face a", 6)]
INTENTIONS["faisabilite"] = [(r"puis je (payer|regler|decaisser|depenser|me permettre|virer|rembourser)|peut on (payer|regler|decaisser)|"
                              r"est ce que je peux (payer|regler)|je peux (payer|regler)|ai je (assez|les moyens|suffisamment|de quoi)|"
                              r"suffisant pour (payer|regler)", 8)]
INTENTIONS["priorites"] = [(r"priorite|prioritaire|par quoi commencer|que dois je faire|que faire|quoi faire|"
                           r"a faire (aujourd hui|en premier|maintenant)|plan d action|a traiter|que me conseilles|que recommandes|conseil", 5)]

_ECHEANCE = re.compile(r"dans \d+ (jour|semaine|mois)s?|\ba \d+ jours?\b|\b\d+ jours?\b|fin (du|de) mois|\b\d{1,2}/\d{1,2}(/\d{2,4})?\b")


def retirer_echeance(n: str) -> str:
    """Enleve de la phrase les expressions de date (« dans 30 jours », « 31/12/2026 »...) pour ne pas les lire comme des montants."""
    return _ECHEANCE.sub(" ", n)


def date_echeance(n: str, t: date | None = None) -> date | None:
    """Date explicite (JJ/MM/AAAA, JJ/MM), « dans N jours/semaines/mois », « a N jours » ou « fin du mois ». None si aucune."""
    t = t or date.today()
    m = re.search(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b", n)
    if m:
        annee = int(m.group(3)) if m.group(3) else t.year
        annee += 2000 if annee < 100 else 0
        try:
            d = date(annee, int(m.group(2)), int(m.group(1)))
        except ValueError:
            return None
        if not m.group(3) and d < t:  # « le 15/01 » sans annee : prochaine occurrence
            d = d.replace(year=d.year + 1)
        return d
    m = re.search(r"dans (\d+) (jour|semaine|mois)", n)
    if m:
        return t + timedelta(days=int(m.group(1)) * {"jour": 1, "semaine": 7, "mois": 30}[m.group(2)])
    m = re.search(r"\ba (\d+) jours?\b|\b(\d+) jours?\b", n)
    if m:
        return t + timedelta(days=int(m.group(1) or m.group(2)))
    if re.search(r"fin (du|de) mois", n):
        return (t.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    return None


_PHRASES = [("aujourd hui", r"aujourd hui|ce jour"), ("hier", r"\bhier\b"), ("cette semaine", r"cette semaine"),
            ("la semaine derniere", r"semaine (derniere|precedente|passee)"), ("ce mois", r"\bce mois\b|mois en cours"),
            ("le mois dernier", r"mois (dernier|precedent|passe)"), ("ce trimestre", r"ce trimestre|trimestre en cours"),
            ("cette annee", r"cette annee|annee en cours"), ("l annee derniere", r"annee (derniere|precedente|passee)")]


def deux_periodes(n: str, t: date | None = None):
    """Deux periodes citees dans la phrase (« octobre et novembre », « ce mois et le mois dernier »).
    Retourne ((debut, fin, libelle), (debut, fin, libelle)) dans l'ordre de la phrase, ou None si moins de deux."""
    t = t or date.today()
    trouvees = sorted((m.start(), nom) for nom, rx in _PHRASES if (m := re.search(rx, n)))
    mois = []
    for nom in MOIS:
        for m in re.finditer(rf"\b{nom}\b", n):  # un meme mois peut revenir avec deux annees differentes
            annee = re.match(r"\s*(20\d\d)\b", n[m.end():])
            mois.append((m.start(), f"{nom} {annee.group(1)}" if annee else nom))
    mois.sort()
    if len(mois) >= 2:
        return periode(mois[0][1], t), periode(mois[1][1], t)
    if len(trouvees) >= 2:
        return periode(trouvees[0][1], t), periode(trouvees[1][1], t)
    return None


_INTERROGATIF = re.compile(r"^(quel|quelle|quels|quelles|combien|qui|comment|pourquoi|est ce|puis je|y a t il|que|qu est|peux tu|pouvez vous)\b")
MARQUEURS_QUESTION = ("Il me manque", "S'agit-il d'une recette", "Quel est le nom du")




def fusionner_creation(historique: list[dict]) -> str | None:
    """Suite d'une saisie : si l'assistant vient de demander une information manquante, la reponse courte de l'utilisateur
    est rattachee a la demande d'origine (sur plusieurs tours). None si le dernier message n'est pas une telle reponse."""
    if not historique or historique[-1]["role"] != "user":
        return None
    courant = historique[-1]["content"]
    n = norm(courant)
    # Nouvelle demande (et non reponse a « Il me manque… ») : question, intention tres forte, ou nouvelle saisie. Une reponse
    # comme « 800 000 Ar dans 30 jours » reste une reponse, meme si « dans 30 jours » ressemble a une prevision (score 5 < 6).
    if "?" in courant or _INTERROGATIF.match(n) or intention(n)[1] >= 6 or CREATION.search(n):
        return None
    reponses, i = [courant], len(historique) - 1
    while i >= 2:
        assistant, avant = historique[i - 1], historique[i - 2]
        if assistant["role"] != "assistant" or avant["role"] != "user" or not assistant["content"].startswith(MARQUEURS_QUESTION):
            return None
        if CREATION.search(norm(avant["content"])):
            morceaux = re.split(r"(?i)\s+pour\s+", avant["content"], maxsplit=1)
            tete, queue = morceaux[0], (morceaux[1] if len(morceaux) > 1 else "")
            suite = " ".join(reversed(reponses))
            # le libelle (« pour taxi ») reste en fin de phrase, sauf si la reponse en donne un nouveau
            libelle = f" pour {queue}" if queue and not re.search(r"(?i)\bpour\b", suite) else ""
            return f"{tete} {suite}{libelle}".strip()
        reponses.append(avant["content"])
        i -= 2
    return None
