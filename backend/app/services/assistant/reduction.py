"""Reduction d'un resultat d'outil trop volumineux pour la fenetre de contexte du modele.

Avant : le JSON etait coupe au milieu d'un caractere (invalide) et le modele pouvait additionner des donnees partielles sans le savoir.
Maintenant : on raccourcit les LISTES (les plus longues d'abord) et on l'ecrit dans le resultat (`_tronque` : total reel et nombre
affiche), de sorte que le modele sait que la liste est incomplete et n'additionne pas un sous-ensemble comme s'il s'agissait du tout.

Module PUR (bibliotheque standard uniquement)."""
import copy
import json

MARQUE = " ...[resultat tronque]"


def _json(valeur) -> str:
    return json.dumps(valeur, ensure_ascii=False)


def _listes(noeud, chemin=()):
    """(chemin, liste) pour chaque liste de plus d'un element, a tout niveau d'imbrication."""
    if isinstance(noeud, dict):
        for k, v in noeud.items():
            yield from _listes(v, chemin + (k,))
    elif isinstance(noeud, list):
        if len(noeud) > 1:
            yield chemin, noeud
        for i, v in enumerate(noeud):
            yield from _listes(v, chemin + (i,))


def reduire(valeur, limite: int) -> str:
    """Texte JSON valide de longueur <= limite quand c'est possible ; sinon repli sur une coupure explicitement signalee."""
    texte = _json(valeur)
    if len(texte) <= limite:
        return texte
    if isinstance(valeur, list):
        valeur = {"donnees": valeur}
    if not isinstance(valeur, dict):
        return texte[:limite] + MARQUE
    courant = copy.deepcopy(valeur)
    totaux: dict[str, dict] = {}
    for _ in range(200):  # chaque tour divise la plus grosse liste par deux : converge tres vite
        candidates = [(len(_json(liste)), chemin, liste) for chemin, liste in _listes(courant)
                      if not (chemin and chemin[0] == "_tronque")]
        if not candidates:
            break
        _, chemin, liste = max(candidates, key=lambda c: c[0])
        nom = "/".join(str(c) for c in chemin) or "donnees"
        total = totaux.get(nom, {}).get("total", len(liste))
        garde = max(1, len(liste) // 2)
        liste[:] = liste[:garde]
        totaux[nom] = {"total": total, "affiches": garde}
        courant["_tronque"] = totaux
        resultat = _json(courant)
        if len(resultat) <= limite:
            return resultat
    return texte[:limite] + MARQUE
