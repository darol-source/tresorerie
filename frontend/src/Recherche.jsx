import { useEffect, useRef, useState } from "react";
import { api, qs } from "./api";
import { Icone } from "./icones.jsx";
import { fmtAr, fmtDate } from "./format.js";

// Recherche globale de la barre du haut : un nom, un numéro ou un montant. Flèches et Entrée au clavier, Échap pour fermer.
export default function Recherche({ allerVers }) {
  const [texte, setTexte] = useState("");
  const [resultats, setResultats] = useState(null); // null : pas encore de réponse pour ce texte
  const [erreur, setErreur] = useState("");
  const [ouvert, setOuvert] = useState(false);
  const [rang, setRang] = useState(0);
  const zone = useRef(null);
  const q = texte.trim();

  useEffect(() => {
    setResultats(null); setErreur(""); setRang(0);
    if (q.length < 2) return undefined;
    let actif = true;
    const t = setTimeout(() => api(`/recherche${qs({ q })}`)
      .then((r) => { if (actif) setResultats(r); })
      .catch((e) => { if (actif) setErreur(e.message); }), 250);
    return () => { actif = false; clearTimeout(t); };
  }, [q]);
  useEffect(() => {
    const h = (e) => { if (zone.current && !zone.current.contains(e.target)) setOuvert(false); };
    document.addEventListener("mousedown", h);
    return () => document.removeEventListener("mousedown", h);
  }, []);

  const choisir = (r) => { setOuvert(false); setTexte(""); allerVers(r.page, r.cherche); };
  const clavier = (e) => {
    if (e.key === "Escape") { if (ouvert) setOuvert(false); else setTexte(""); return; }
    if (!resultats?.length) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); setOuvert(true); setRang((n) => (n + (e.key === "ArrowDown" ? 1 : resultats.length - 1)) % resultats.length); }
    if (e.key === "Enter") { e.preventDefault(); choisir(resultats[rang]); }
  };

  return (
    <div className="recherche-globale" ref={zone} role="search">
      <div className="recherche"><Icone nom="recherche" taille={16} />
        <input value={texte} placeholder="Rechercher partout…" aria-label="Recherche globale" maxLength={80}
          onChange={(e) => { setTexte(e.target.value); setOuvert(true); }} onFocus={() => setOuvert(true)} onKeyDown={clavier} />
      </div>
      {ouvert && q.length >= 2 && (
        <div className="resultats">
          {erreur ? <p className="texte-ko">{erreur}</p> : resultats === null ? <p>Recherche…</p> : !resultats.length ? <p>Aucun résultat pour « {q} ».</p>
            : <ul aria-label="Résultats de la recherche">{resultats.map((r, i) => (
              <li key={i}><button type="button" className={i === rang ? "actif" : ""} onClick={() => choisir(r)} onMouseEnter={() => setRang(i)}>
                <span><b>{r.titre}</b><small>{r.type}{r.detail ? ` · ${r.detail}` : ""}{r.date ? ` · ${fmtDate(r.date)}` : ""}</small></span>
                {r.montant !== null && <em>{fmtAr(r.montant)}</em>}
              </button></li>
            ))}</ul>}
        </div>
      )}
    </div>
  );
}
