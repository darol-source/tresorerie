import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { Icone } from "./icones.jsx";

/* ------------------------------------------------------------------ chargement de données */
// `intervalle` (ms) : met les données à jour toutes seules, sans clignotement ni message d'erreur si une mise à jour échoue.
// `majA` : heure de la dernière mise à jour réussie.
export function useChargement(fn, deps = [], { intervalle = 0 } = {}) {
  const [etat, setEtat] = useState({ donnees: null, chargement: true, erreur: "", majA: null });
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const recharger = useCallback(async (silencieux = false) => {
    const discret = silencieux === true; // (un clic passe un événement, pas `true`)
    if (!discret) setEtat((e) => ({ ...e, chargement: true }));
    try { setEtat({ donnees: await fn(), chargement: false, erreur: "", majA: new Date() }); }
    catch (e) { setEtat((x) => ({ ...x, chargement: false, erreur: discret ? x.erreur : e.message })); }
  }, deps);
  useEffect(() => { recharger(); }, [recharger]);
  useEffect(() => {
    if (!intervalle) return undefined;
    const t = setInterval(() => { if (!document.hidden) recharger(true); }, intervalle);
    return () => clearInterval(t);
  }, [recharger, intervalle]);
  return { ...etat, recharger };
}

// Montant qui « défile » de 0 à sa valeur à l'affichage (« 1 250 000 Ar »). Les textes à virgule ou sans nombre restent tels quels.
function ValeurAnimee({ texte }) {
  const [affiche, setAffiche] = useState(texte);
  useEffect(() => {
    const m = typeof texte === "string" ? texte.match(/^([^\d]*)(\d(?:[\d\s\u00a0\u202f]*\d)?)(\D*)$/) : null;
    const reduit = typeof window !== "undefined" && window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const cible = m ? parseInt(m[2].replace(/\D/g, ""), 10) : 0;
    if (!m || reduit || !Number.isFinite(cible) || cible === 0) { setAffiche(texte); return undefined; }
    const fmt = new Intl.NumberFormat("fr-FR");
    let debut = null, raf = 0;
    const pas = (t) => {
      if (debut === null) debut = t;
      const p = Math.min((t - debut) / 800, 1);
      if (p < 1) { setAffiche(`${m[1]}${fmt.format(Math.round(cible * (1 - Math.pow(1 - p, 3))))}${m[3]}`); raf = requestAnimationFrame(pas); }
      else setAffiche(texte);
    };
    raf = requestAnimationFrame(pas);
    return () => cancelAnimationFrame(raf);
  }, [texte]);
  return <>{affiche}</>;
}

/* ------------------------------------------------------------------ notifications et dialogues */
const UIContext = createContext(null);
export const useUI = () => useContext(UIContext);

export function UIProvider({ children }) {
  const [toasts, setToasts] = useState([]);
  const [dialogue, setDialogue] = useState(null);
  const compteur = useRef(0);

  const toast = useCallback((ton, message) => {
    const id = ++compteur.current;
    setToasts((t) => [...t, { id, ton, message }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), ton === "ko" ? 6500 : 3500);
  }, []);

  const ui = useMemo(() => ({
    succes: (m) => toast("ok", m),
    erreur: (m) => toast("ko", m),
    info: (m) => toast("info", m),
    confirmer: (opts) => new Promise((resolve) => setDialogue({ type: "confirmer", ...opts, resolve })),
    saisir: (opts) => new Promise((resolve) => setDialogue({ type: "saisir", ...opts, resolve })),
  }), [toast]);

  return (
    <UIContext.Provider value={ui}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {toasts.map((t) => (
          <div key={t.id} className={`toast toast-${t.ton}`}><Icone nom={t.ton === "ko" ? "alerte" : t.ton === "ok" ? "check" : "info"} /><span>{t.message}</span></div>
        ))}
      </div>
      {dialogue && <Dialogue d={dialogue} fermer={() => setDialogue(null)} />}
    </UIContext.Provider>
  );
}

function Dialogue({ d, fermer }) {
  const [valeur, setValeur] = useState("");
  const [erreur, setErreur] = useState("");
  const finir = (resultat) => { d.resolve(resultat); fermer(); };
  const annuler = () => finir(d.type === "saisir" ? null : false);
  const valider = (e) => {
    e.preventDefault();
    if (d.type === "saisir") {
      if (d.requis !== false && valeur.trim().length < (d.min || 1)) { setErreur(`Saisie obligatoire (${d.min || 1} caractère(s) minimum)`); return; }
      finir(valeur.trim());
    } else finir(true);
  };
  return (
    <Modal titre={d.titre} taille="sm" onClose={annuler} onSubmit={valider} libelleOk={d.libelleOk || "Confirmer"} dangereux={d.danger} err={erreur}>
      {d.message && <p className="full texte-doux">{d.message}</p>}
      {d.type === "saisir" && (
        <Champ label={d.libelle || "Motif"} full>
          <textarea rows={3} value={valeur} onChange={(e) => setValeur(e.target.value)} autoFocus />
        </Champ>
      )}
    </Modal>
  );
}

/* ------------------------------------------------------------------ fenêtre modale */
export function Modal({ titre, sousTitre, onClose, onSubmit, err, children, libelleOk = "Enregistrer", libelleFermer = "Annuler",
  taille = "md", occupe = false, pied, sansChamps = false, dangereux = false }) {
  useEffect(() => {
    const h = (e) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [onClose]);
  const Racine = onSubmit ? "form" : "div";
  return (
    <div className="overlay" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <Racine className={`modal modal-${taille}`} role="dialog" aria-modal="true" aria-label={titre} onSubmit={onSubmit}>
        <div className="modal-tete">
          <div><h2>{titre}</h2>{sousTitre && <p>{sousTitre}</p>}</div>
          <button type="button" className="icone-btn" onClick={onClose} aria-label="Fermer"><Icone nom="fermer" /></button>
        </div>
        <div className="modal-corps">
          {err && <div className="bandeau ko">{err}</div>}
          {sansChamps ? children : <div className="fields">{children}</div>}
        </div>
        <div className="modal-pied">
          {pied}
          {onSubmit ? (
            <>
              <button type="button" className="btn btn-secondaire" onClick={onClose}>{libelleFermer}</button>
              <button className={`btn ${dangereux ? "btn-danger" : "btn-primaire"}`} disabled={occupe}>{libelleOk}</button>
            </>
          ) : <button type="button" className="btn btn-secondaire" onClick={onClose}>Fermer</button>}
        </div>
      </Racine>
    </div>
  );
}

/* ------------------------------------------------------------------ éléments d'interface */
export const Champ = ({ label, aide, full, children }) => (
  <label className={`champ${full ? " full" : ""}`}><span>{label}</span>{children}{aide && <small>{aide}</small>}</label>
);

export const Badge = ({ ton = "neutre", children, titre }) => <span className={`badge badge-${ton}`} title={titre}>{children}</span>;

export const Carte = ({ titre, sousTitre, actions, children, plat = false, classe = "" }) => (
  <section className={`carte ${classe}`}>
    {(titre || actions) && (
      <header className="carte-tete">
        <div><h3>{titre}</h3>{sousTitre && <p>{sousTitre}</p>}</div>
        {actions && <div className="carte-actions">{actions}</div>}
      </header>
    )}
    <div className={plat ? "" : "carte-corps"}>{children}</div>
  </section>
);

export const Kpi = ({ libelle, valeur, ton = "neutre", icone, note }) => (
  <div className="kpi">
    <div className={`kpi-icone ton-${ton}`}>{icone && <Icone nom={icone} />}</div>
    <div className="kpi-texte">
      <span className="kpi-libelle">{libelle}</span>
      <span className={`kpi-valeur ${ton === "ok" || ton === "ko" ? `texte-${ton}` : ""}`}><ValeurAnimee texte={valeur} /></span>
      {note && <span className="kpi-note">{note}</span>}
    </div>
  </div>
);

export const PageTete = ({ titre, sousTitre, actions }) => (
  <div className="page-tete">
    <div><h2>{titre}</h2>{sousTitre && <p>{sousTitre}</p>}</div>
    {actions && <div className="page-actions">{actions}</div>}
  </div>
);

export const Vide = ({ icone = "info", titre, texte, action }) => (
  <div className="vide"><div className="vide-icone"><Icone nom={icone} taille={26} /></div><h4>{titre}</h4>{texte && <p>{texte}</p>}{action}</div>
);

export const Chargement = ({ lignes = 4 }) => (
  <div className="chargement" aria-busy="true">
    {Array.from({ length: lignes }, (_, i) => <div key={i} className="sk" style={{ height: i === 0 ? 70 : 44, width: i === 0 ? "100%" : `${92 - i * 8}%` }} />)}
  </div>
);

export const Onglets = ({ valeur, options, onChange }) => (
  <div className="onglets" role="tablist">
    {options.map(([cle, libelle, compte]) => (
      <button key={cle} role="tab" aria-selected={valeur === cle} className={valeur === cle ? "actif" : ""} onClick={() => onChange(cle)}>
        {libelle}{compte !== undefined && <span className="onglet-compte">{compte}</span>}
      </button>
    ))}
  </div>
);

export const Barre = ({ pct, ton }) => (
  <div className="barre" role="progressbar" aria-valuenow={Math.round(pct)} aria-valuemin={0} aria-valuemax={100}>
    <i className={ton} style={{ width: `${Math.max(0, Math.min(pct, 100))}%` }} />
  </div>
);

export const Segment = ({ valeur, options, onChange }) => (
  <div className="segment">
    {options.map(([cle, libelle]) => <button type="button" key={cle} className={valeur === cle ? "actif" : ""} onClick={() => onChange(cle)}>{libelle}</button>)}
  </div>
);

export const Alerte = ({ ton = "attente", children }) => <div className={`bandeau ${ton}`}><Icone nom={ton === "ko" ? "alerte" : "info"} />{children}</div>;

/* ------------------------------------------------------------------ menu « trois points » d'une ligne de tableau */
// actions : [{ libelle, onClick, danger? }] ; les entrées fausses (action non permise) sont ignorées, et sans action rien ne s'affiche.
// Le menu est positionné par rapport à l'écran (position: fixed) pour ne pas être coupé par le défilement horizontal du tableau.
export function MenuActions({ actions }) {
  const liste = (actions || []).filter(Boolean);
  const [pos, setPos] = useState(null);
  const bouton = useRef(null);
  useEffect(() => {
    if (!pos) return undefined;
    const fermer = () => setPos(null);
    const touche = (e) => { if (e.key === "Escape") fermer(); };
    window.addEventListener("scroll", fermer, true);
    window.addEventListener("resize", fermer);
    window.addEventListener("keydown", touche);
    return () => { window.removeEventListener("scroll", fermer, true); window.removeEventListener("resize", fermer); window.removeEventListener("keydown", touche); };
  }, [pos]);
  if (!liste.length) return null;
  const ouvrir = () => {
    if (pos) { setPos(null); return; }
    const r = bouton.current.getBoundingClientRect();
    const hauteur = liste.length * 38 + 14;
    const enHaut = r.bottom + hauteur > window.innerHeight - 8 && r.top > hauteur; // pas assez de place dessous : le menu s'ouvre vers le haut
    setPos({ droite: Math.max(8, window.innerWidth - r.right), haut: enHaut ? r.top - hauteur - 4 : r.bottom + 4 });
  };
  return (
    <>
      <button ref={bouton} type="button" className="menu-points" aria-label="Actions" aria-haspopup="menu" aria-expanded={!!pos} onClick={ouvrir}><span aria-hidden="true">⋮</span></button>
      {pos && <>
        <div className="menu-fond" onClick={() => setPos(null)} />
        <div className="menu-liste" role="menu" style={{ top: pos.haut, right: pos.droite }}>
          {liste.map((a) => <button key={a.libelle} type="button" role="menuitem" className={`menu-item ${a.danger ? "ko" : ""}`} onClick={() => { setPos(null); a.onClick(); }}>{a.libelle}</button>)}
        </div>
      </>}
    </>
  );
}
