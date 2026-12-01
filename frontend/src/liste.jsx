// Outils communs à toutes les listes : recherche, filtres, tri par colonne, pagination.
// Règles suivies : mêmes commandes au même endroit sur chaque écran, état toujours visible (nombre de résultats, sens du tri),
// retour en arrière en un clic (« Effacer les filtres »), utilisable au clavier (« / » pour chercher, Échap pour vider).
import { useEffect, useMemo, useRef, useState } from "react";
import { Icone } from "./icones.jsx";
import { Vide } from "./ui.jsx";
import { isoLocal } from "./format.js";

/* ------------------------------------------------------------------ recherche et tri (fonctions pures) */
const simplifier = (t) => String(t ?? "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

// Chaque mot saisi doit être trouvé (sans tenir compte des accents ni des majuscules). Un nombre saisi avec ou sans
// espaces (« 1 500 000 » ou « 1500000 ») retrouve le montant correspondant.
export function correspond(champs, saisie) {
  const q = simplifier(saisie).trim();
  if (!q) return true;
  const texte = champs.filter((x) => typeof x !== "number").map(simplifier).join(" | ");
  const nombres = champs.filter((x) => typeof x === "number").map(String);
  if (/^[\d\s]+([.,]\d+)?$/.test(q)) {
    const n = q.replace(/\s/g, "").replace(",", ".");
    return nombres.some((x) => x.includes(n)) || texte.includes(q) || texte.replace(/ /g, "").includes(n);
  }
  return q.split(/\s+/).every((mot) => texte.includes(mot) || nombres.some((x) => x.includes(mot)));
}

const comparer = (a, b) => {
  if (a === b) return 0;
  if (a === null || a === undefined || a === "") return 1;      // les valeurs vides à la fin
  if (b === null || b === undefined || b === "") return -1;
  return typeof a === "number" && typeof b === "number" ? a - b : String(a).localeCompare(String(b), "fr", { numeric: true, sensitivity: "base" });
};

/* ------------------------------------------------------------------ périodes rapides */
const jour = (d, n) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n);
const mois = (d, n) => [isoLocal(new Date(d.getFullYear(), d.getMonth() + n, 1)), isoLocal(new Date(d.getFullYear(), d.getMonth() + n + 1, 0))];
export const PERIODES_PASSEES = [
  ["jour", "Aujourd'hui", (d) => [isoLocal(d), isoLocal(d)]],
  ["7j", "7 derniers jours", (d) => [isoLocal(jour(d, -6)), isoLocal(d)]],
  ["mois", "Ce mois", (d) => mois(d, 0)],
  ["mois-1", "Mois dernier", (d) => mois(d, -1)],
  ["annee", "Cette année", (d) => [`${d.getFullYear()}-01-01`, `${d.getFullYear()}-12-31`]],
];
export const PERIODES_A_VENIR = [
  ["retard", "Date dépassée", (d) => ["", isoLocal(jour(d, -1))]],
  ["7j", "7 prochains jours", (d) => [isoLocal(d), isoLocal(jour(d, 6))]],
  ["30j", "30 prochains jours", (d) => [isoLocal(d), isoLocal(jour(d, 29))]],
  ["mois", "Ce mois", (d) => mois(d, 0)],
  ["mois+1", "Mois prochain", (d) => mois(d, 1)],
];

/* ------------------------------------------------------------------ liste filtrée côté navigateur */
// options : { texte: ligne => [champs cherchés], filtres: { nom: (ligne, valeur) => bool }, defauts: { nom: valeur },
//             date: ligne => "AAAA-MM-JJ", tris: { colonne: ligne => valeur }, tri: [colonne, "asc"|"desc"], parPage }
export function useListe(lignes, options) {
  const { texte, filtres = {}, defauts = {}, date, tris = {}, tri: triInitial = null, parPage = 25 } = options;
  const depart = () => ({ q: "", date_debut: "", date_fin: "", ...Object.fromEntries(Object.keys(filtres).map((k) => [k, ""])), ...defauts });
  const [valeurs, setValeurs] = useState(depart);
  const [tri, setTri] = useState(triInitial);
  const [page, setPage] = useState(1);
  const [taille, setTaille] = useState(parPage);
  const [version, setVersion] = useState(0); // change à chaque « Effacer les filtres »

  const regler = (changes) => { setValeurs((v) => ({ ...v, ...changes })); setPage(1); };
  const effacer = () => { setValeurs(depart()); setPage(1); setVersion((v) => v + 1); };
  const fixerTri = (col, sens) => { setTri([col, sens]); setPage(1); };
  const trier = (col) => { setTri((t) => (t && t[0] === col ? [col, t[1] === "asc" ? "desc" : "asc"] : [col, "asc"])); setPage(1); };

  // arrivée depuis la recherche globale ou « À traiter » : seul le texte cherché filtre (`tout` : valeurs qui montrent tout)
  const chercher = (q, tout = {}) => { setValeurs({ ...depart(), ...tout, q }); setPage(1); setVersion((v) => v + 1); };

  const base = depart();
  const actifs = Object.keys(valeurs).filter((k) => valeurs[k] !== base[k]).length;

  const toutes = lignes || [];
  let resultat = toutes.filter((l) =>
    (!texte || correspond(texte(l), valeurs.q)) &&
    Object.entries(filtres).every(([nom, test]) => valeurs[nom] === "" || test(l, valeurs[nom])) &&
    (!date || ((!valeurs.date_debut || String(date(l) || "").slice(0, 10) >= valeurs.date_debut) &&
               (!valeurs.date_fin || String(date(l) || "9999").slice(0, 10) <= valeurs.date_fin))));
  if (tri && tris[tri[0]]) {
    const val = tris[tri[0]], sens = tri[1] === "asc" ? 1 : -1;
    resultat = [...resultat].sort((a, b) => {
      const x = val(a), y = val(b);
      const vide = (v) => v === null || v === undefined || v === "";
      return vide(x) || vide(y) ? comparer(x, y) : sens * comparer(x, y);
    });
  }
  const pages = Math.max(1, Math.ceil(resultat.length / taille));
  const courante = Math.min(page, pages);
  return {
    valeurs, defauts: base, regler, effacer, chercher, actifs, version, tri, trier, fixerTri,
    total: toutes.length, nombre: resultat.length, resultat,
    visibles: resultat.slice((courante - 1) * taille, courante * taille),
    page: courante, pages, setPage, taille, setTaille: (n) => { setTaille(n); setPage(1); },
  };
}

/* ------------------------------------------------------------------ barre de filtres */
function Periode({ liste, choix, libelle }) {
  const { date_debut, date_fin } = liste.valeurs;
  const trouve = choix.find(([, , f]) => { const [a, b] = f(new Date()); return a === date_debut && b === date_fin; });
  const [perso, setPerso] = useState(false);
  useEffect(() => { setPerso(false); }, [liste.version]);
  const valeur = perso ? "perso" : trouve ? trouve[0] : date_debut || date_fin ? "perso" : "";
  const choisir = (v) => {
    if (v === "perso") { setPerso(true); return; }
    setPerso(false);
    const c = choix.find(([k]) => k === v);
    const [a, b] = c ? c[2](new Date()) : ["", ""];
    liste.regler({ date_debut: a, date_fin: b });
  };
  const inverse = date_debut && date_fin && date_debut > date_fin;
  return (
    <>
      <label className="filtre"><span>{libelle}</span>
        <select value={valeur} onChange={(e) => choisir(e.target.value)}>
          <option value="">Toutes les dates</option>
          {choix.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          <option value="perso">Choisir les dates…</option>
        </select>
      </label>
      {valeur === "perso" && <>
        <label className="filtre"><span>Du</span><input type="date" value={date_debut} max={date_fin || undefined} aria-invalid={!!inverse} onChange={(e) => liste.regler({ date_debut: e.target.value })} /></label>
        <label className="filtre"><span>Au</span><input type="date" value={date_fin} min={date_debut || undefined} aria-invalid={!!inverse} onChange={(e) => liste.regler({ date_fin: e.target.value })} /></label>
      </>}
      {inverse && <span className="filtre-erreur" role="alert">La date de début est après la date de fin.</span>}
    </>
  );
}

// liste : { valeurs, regler, effacer, actifs } ; champs : [{ nom, libelle, options: [[valeur, libellé]], tous }]
// periode : { libelle, choix } ; compte : texte « 3 résultats sur 12 » (calculé si la liste est filtrée ici)
export function Filtres({ liste, recherche, champs = [], periode, compte, children }) {
  const saisie = useRef(null);
  useEffect(() => {
    const h = (e) => {
      if (e.key !== "/" || e.ctrlKey || e.metaKey || e.altKey || document.querySelector("[role=dialog]")) return;
      if (/^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) || e.target.isContentEditable) return;
      if (document.querySelector(".recherche input") !== saisie.current) return; // la première recherche de la page
      e.preventDefault(); saisie.current.focus();
    };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, []);
  const texte = compte ?? (liste.actifs ? `${liste.nombre} résultat${liste.nombre > 1 ? "s" : ""} sur ${liste.total}` : `${liste.nombre} élément${liste.nombre > 1 ? "s" : ""}`);
  return (
    <div className="zone-filtres" role="search">
      <div className="filtres">
        {recherche && (
          <div className="filtre filtre-recherche"><span aria-hidden="true">Recherche</span>
            <div className="recherche"><Icone nom="recherche" taille={16} />
              <input ref={saisie} value={liste.valeurs.q} placeholder={recherche} aria-label="Rechercher" title="Raccourci : touche /"
                onChange={(e) => liste.regler({ q: e.target.value })} onKeyDown={(e) => { if (e.key === "Escape") liste.regler({ q: "" }); }} />
              {liste.valeurs.q && <button type="button" className="recherche-vider" aria-label="Vider la recherche" onClick={() => { liste.regler({ q: "" }); saisie.current.focus(); }}><Icone nom="fermer" taille={14} /></button>}
            </div>
          </div>
        )}
        {champs.map((c) => (
          <label className={`filtre ${liste.valeurs[c.nom] !== (liste.defauts?.[c.nom] ?? "") ? "applique" : ""}`} key={c.nom}><span>{c.libelle}</span>
            <select value={liste.valeurs[c.nom]} onChange={(e) => liste.regler({ [c.nom]: e.target.value })}>
              {c.tous !== null && <option value="">{c.tous || "Tous"}</option>}
              {c.options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
          </label>
        ))}
        {periode && <Periode liste={liste} libelle={periode.libelle} choix={periode.choix || PERIODES_PASSEES} />}
        {children}
      </div>
      <div className="filtres-etat">
        <span aria-live="polite">{texte}</span>
        {liste.actifs > 0 && <button type="button" className="btn btn-lien btn-sm" onClick={liste.effacer}><Icone nom="fermer" taille={14} />Effacer les filtres ({liste.actifs})</button>}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ en-tête triable, pied de liste, aucun résultat */
export function Th({ liste, col, num, children }) {
  const sens = liste.tri && liste.tri[0] === col ? liste.tri[1] : null;
  return (
    <th className={num ? "num" : undefined} aria-sort={sens === "asc" ? "ascending" : sens === "desc" ? "descending" : "none"}>
      <button type="button" className={`tri ${sens ? "actif" : ""}`} onClick={() => liste.trier(col)} title="Cliquer pour trier">
        {children}<span aria-hidden="true" className="tri-fleche">{sens === "asc" ? "▲" : sens === "desc" ? "▼" : "↕"}</span>
      </button>
    </th>
  );
}

// Liste déroulante de tri pour les écrans en cartes (pas d'en-têtes de colonnes à cliquer).
export function ChoixTri({ liste, options }) {
  const valeur = liste.tri ? liste.tri.join(":") : "";
  return (
    <label className="filtre"><span>Trier par</span>
      <select value={valeur} onChange={(e) => liste.fixerTri(...e.target.value.split(":"))}>
        {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
      </select>
    </label>
  );
}

export function Pagination({ liste }) {
  if (liste.nombre <= 25) return null;
  const debut = (liste.page - 1) * liste.taille + 1;
  return (
    <nav className="pagination" aria-label="Pages de la liste">
      <span>{debut}–{Math.min(liste.page * liste.taille, liste.nombre)} sur {liste.nombre}</span>
      <label>Lignes par page <select value={liste.taille} onChange={(e) => liste.setTaille(+e.target.value)}>{[25, 50, 100].map((n) => <option key={n} value={n}>{n}</option>)}</select></label>
      <span className="pagination-boutons">
        <button type="button" className="btn btn-secondaire btn-sm" disabled={liste.page <= 1} onClick={() => liste.setPage(liste.page - 1)}>Précédent</button>
        <span>Page {liste.page} / {liste.pages}</span>
        <button type="button" className="btn btn-secondaire btn-sm" disabled={liste.page >= liste.pages} onClick={() => liste.setPage(liste.page + 1)}>Suivant</button>
      </span>
    </nav>
  );
}

export const AucunResultat = ({ liste }) => (liste.actifs
  ? <Vide icone="recherche" titre="Aucun résultat" texte="Aucun élément ne correspond à la recherche et aux filtres."
      action={<button type="button" className="btn btn-secondaire" onClick={liste.effacer}>Effacer les filtres</button>} />
  : <Vide icone="recherche" titre="Rien à afficher avec ce filtre" texte="Changez le filtre « État » ou « Statut » pour voir les autres éléments." />
);

// Propriétés d'une ligne cliquable : ouvrable aussi au clavier (Tab puis Entrée ou Espace).
export const ligneCliquable = (ouvrir) => ({
  className: "cliquable", tabIndex: 0, onClick: ouvrir,
  onKeyDown: (e) => { if (e.target === e.currentTarget && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); ouvrir(); } },
});

// Applique le texte demandé par la recherche globale à la liste de l'écran, une seule fois.
export function useCherche(cherche, appliquer, onCherche) {
  useEffect(() => { if (cherche) { appliquer(cherche); onCherche?.(); } }, [cherche]); // eslint-disable-line react-hooks/exhaustive-deps
}

export const useOptions = (lignes, cle) => useMemo(() => {
  const vues = new Map();
  (lignes || []).forEach((l) => { const [v, lib] = cle(l); if (v !== null && v !== undefined && v !== "") vues.set(String(v), lib); });
  return [...vues].sort((a, b) => String(a[1]).localeCompare(String(b[1]), "fr"));
}, [lignes]); // eslint-disable-line react-hooks/exhaustive-deps
