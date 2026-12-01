import { fmtAr, fmtDate } from "./format.js";

// Ce que la validation d'une opération en attente fera à la prévision qu'elle paie.
export default function PrevisionPayee({ m }) {
  const p = m.prevision_liee;
  const reste = (Math.round(p.montant * 100) - Math.round(m.montant * 100)) / 100;
  return <span>{p.libelle} du {fmtDate(p.date_prevue)} ({fmtAr(p.montant)}) : à la validation, {reste > 0 && !p.solder ? `il restera ${fmtAr(reste)} à venir` : "elle sera soldée"}.</span>;
}
