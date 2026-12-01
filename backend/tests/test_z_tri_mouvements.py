"""La liste des operations se trie cote serveur, sur l'ensemble des resultats."""
from datetime import date
from decimal import Decimal


def test_tri_par_montant_sur_toutes_les_pages(client, h, ref):
    for montant in ("300", "100", "200"):
        r = client.post("/api/mouvements", json={"date_mouvement": date.today().isoformat(), "libelle": f"tri-z {montant}", "montant": montant,
                                                  "type_mouvement": "ENCAISSEMENT", "id_compte": ref["caisse"]["id_compte"], "id_categorie": ref["cats"]["Ventes"], "id_mode": ref["mode"]}, headers=h)
        assert r.status_code == 201, r.text
    lire = lambda **p: [Decimal(str(m["montant"])) for m in client.get("/api/mouvements", params={"q": "tri-z", **p}, headers=h).json()]
    assert lire(tri="montant", ordre="asc") == [100, 200, 300]
    assert lire(tri="montant", ordre="desc", limit=2) == [300, 200]
    assert lire(tri="montant", ordre="desc", limit=2, skip=2) == [100]
    assert lire() == [200, 100, 300]                      # par defaut : date puis saisie, la plus recente d'abord


def test_tri_inconnu_refuse(client, h):
    assert client.get("/api/mouvements", params={"tri": "id_utilisateur"}, headers=h).status_code == 422
