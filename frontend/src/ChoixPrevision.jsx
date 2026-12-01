import { useEffect, useState } from "react";
import { api, qs } from "./api";
import { fmtAr, fmtDate } from "./format.js";

const centimes = (n) => Math.round(Number(n) * 100);

// Paiement inférieur à la prévision : on demande ce que devient la différence. `valeur` : true soldée, false il reste, null pas répondu.
export function QuestionReste({ nom, prevu, paye, valeur, onChange }) {
  const reste = (centimes(prevu) - centimes(paye)) / 100;
  if (!(reste > 0)) return reste < 0 ? <p className="question-note">{fmtAr(-reste)} de plus que prévu : la prévision sera soldée.</p> : null;
  return (
    <fieldset className="question sous-question">
      <legend>Ce montant est inférieur à la prévision. Que devient la différence ?</legend>
      <label><input type="radio" name={nom} checked={valeur === false} onChange={() => onChange(false)} required /><span>Il reste <b>{fmtAr(reste)}</b> à venir</span></label>
      <label><input type="radio" name={nom} checked={valeur === true} onChange={() => onChange(true)} required /><span>La prévision est soldée : rien d'autre à venir</span></label>
    </fieldset>
  );
}

// Dans le formulaire d'une recette ou d'une dépense : « paie-t-elle une prévision ? » Rien n'apparaît si aucune ne ressemble.
// reponse : null pas répondu, 0 aucune, sinon l'identifiant de la prévision.
export default function ChoixPrevision({ type, categorie, montant, date, idMouvement, reponse, solder, onChange }) {
  const [liste, setListe] = useState([]);
  const pret = categorie && Number(montant) > 0 && date;

  useEffect(() => {
    if (!pret) { setListe([]); onChange({ reponse_prevision: null, solder_prevision: null }); return undefined; }
    let actif = true;
    const t = setTimeout(async () => {
      try {
        const r = await api(`/previsions/correspondances${qs({ type_mouvement: type, id_categorie: categorie, montant, date_mouvement: date, id_mouvement: idMouvement })}`);
        if (!actif) return;
        setListe(r.previsions);
        onChange((f) => {
          const connue = (v) => v === 0 || r.previsions.some((p) => p.id_prevision === v);
          if (r.previsions.length && connue(f.reponse_prevision)) return {};
          if (r.previsions.length && connue(r.reponse)) return { reponse_prevision: r.reponse, solder_prevision: r.solder };
          return { reponse_prevision: null, solder_prevision: null };
        });
      } catch { if (actif) setListe([]); } // sans réponse, « À traiter » signalera un éventuel doublon
    }, 300);
    return () => { actif = false; clearTimeout(t); };
  }, [type, categorie, montant, date, idMouvement]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!liste.length) return null;
  const recette = type === "ENCAISSEMENT";
  const choisie = liste.find((p) => p.id_prevision === reponse);
  const choisir = (v) => onChange({ reponse_prevision: v, solder_prevision: null });
  return (
    <div className="full">
      <fieldset className="question">
        <legend>{recette ? "Cette recette" : "Cette dépense"} correspond-elle à une prévision ?</legend>
        <p>La prévision choisie sortira du solde prévisionnel à la validation, pour ne pas compter deux fois.</p>
        {liste.map((p) => (
          <label key={p.id_prevision}><input type="radio" name="prevision" checked={reponse === p.id_prevision} onChange={() => choisir(p.id_prevision)} required />
            <span><b>{p.libelle}</b> · {fmtAr(p.montant)} · prévue le {fmtDate(p.date_prevue)}{p.date_prevue < date && <em> (en retard)</em>}</span></label>
        ))}
        <label><input type="radio" name="prevision" checked={reponse === 0} onChange={() => choisir(0)} required /><span>Aucune : {recette ? "recette" : "dépense"} hors prévision</span></label>
      </fieldset>
      {choisie && <QuestionReste nom="reste" prevu={choisie.montant} paye={montant} valeur={solder} onChange={(v) => onChange({ solder_prevision: v })} />}
    </div>
  );
}
