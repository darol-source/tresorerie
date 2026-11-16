import { api, qs } from "./api";
import { Badge, Chargement, useChargement } from "./ui.jsx";
import { fmtDateHeure } from "./format.js";
import { libAction } from "./libelles.js";

export default function HistoriqueElement({ entite, id }) {
  const { donnees, chargement, erreur } = useChargement(() => api(`/journal${qs({ entite, id_entite: id, limit: 30 })}`), [entite, id]);
  if (chargement && !donnees) return <Chargement lignes={2} />;
  if (erreur) return <span className="texte-doux">Historique indisponible.</span>;
  if (!donnees.length) return <span className="texte-doux">Aucun événement enregistré.</span>;
  return (
    <ol className="chrono">
      {donnees.map((l) => {
        const [lib, ton] = libAction(l.action);
        return (
          <li key={l.id_journal}>
            <div><Badge ton={ton}>{lib}</Badge> <b>{l.utilisateur_nom}</b> <span className="texte-doux">· {fmtDateHeure(l.date_action)}</span></div>
            <div className="texte-doux">{l.description}</div>
          </li>
        );
      })}
    </ol>
  );
}
