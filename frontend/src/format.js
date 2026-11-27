const nombre = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 2 });
export const fmtAr = (n) => nombre.format(Number(n) || 0) + " Ar";
export const fmtNombre = (n) => nombre.format(Number(n) || 0);
export const fmtCompact = (n) => new Intl.NumberFormat("fr-FR", { notation: "compact" }).format(Number(n) || 0);
export const fmtPct = (v) => (v === null || v === undefined ? "n/d" : `${nombre.format(v)} %`);

export const fmtDate = (d) => {
  if (!d) return "";
  const [y, m, j] = String(d).slice(0, 10).split("-");
  return `${j}/${m}/${y}`;
};
export const fmtDateHeure = (d) => (d ? new Date(d).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" }) : "");

const MOIS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."];
export const fmtMois = (ym) => {
  const [y, m] = String(ym).split("-");
  return `${MOIS[Number(m) - 1] || m} ${String(y).slice(2)}`;
};
// Dates calendaires LOCALES (jamais toISOString : il convertit en UTC et renvoie la veille entre 00h et 03h à UTC+3).
const deux = (n) => String(n).padStart(2, "0");
export const isoLocal = (d = new Date()) => `${d.getFullYear()}-${deux(d.getMonth() + 1)}-${deux(d.getDate())}`;
export const aujourdhui = () => isoLocal(new Date());
export const debutMois = (d = new Date()) => isoLocal(new Date(d.getFullYear(), d.getMonth(), 1));
export const finMois = (d = new Date()) => isoLocal(new Date(d.getFullYear(), d.getMonth() + 1, 0));
export const initiales = (u) => `${(u.prenom || "?")[0]}${(u.nom || "")[0] || ""}`.toUpperCase();

// Lendemain d'une date ISO (AAAA-MM-JJ), sans décalage de fuseau : sert à limiter les dates après une clôture de période.
export const lendemain = (iso) => {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + 1);
  return d.toISOString().slice(0, 10);
};
