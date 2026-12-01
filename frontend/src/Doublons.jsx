import { useState } from "react";
import { api } from "./api";
import { Carte, useChargement, useUI } from "./ui.jsx";
import { fmtAr, fmtDate } from "./format.js";

// Opérations validées qui ressemblent à une prévision encore attendue : sans réponse, le montant compte deux fois.
export default function Doublons({ version, onChange }) {
  const ui = useUI();
  const { donnees, recharger } = useChargement(() => api("/previsions/doublons"), [version]);
  const [occupe, setOccupe] = useState(false);
  if (!donnees?.length) return null;

  const repondre = async (m, id_prevision, solder = false) => {
    setOccupe(true);
    try {
      await api(`/previsions/doublons/${m.id_mouvement}`, { method: "POST", body: { id_prevision, solder } });
      ui.succes(id_prevision ? "Prévision réalisée" : "Noté : ce sont deux choses différentes");
      recharger(); onChange();
    } catch (ex) { ui.erreur(ex.message); recharger(); }
    finally { setOccupe(false); }
  };

  return (
    <Carte titre={`Peut-être comptées deux fois (${donnees.length})`} sousTitre="Ces opérations validées ressemblent à une prévision encore attendue. Est-ce la même chose ?" plat classe="doublons">
      <ul>
        {donnees.map(({ mouvement: m, previsions }) => (
          <li key={m.id_mouvement}>
            <p><b>{m.libelle}</b> · {fmtAr(m.montant)} · {m.type_mouvement === "ENCAISSEMENT" ? "reçue" : "payée"} le {fmtDate(m.date_mouvement)} <span className="texte-doux">({m.reference})</span></p>
            {previsions.map((p) => {
              const reste = (Math.round(p.montant * 100) - Math.round(m.montant * 100)) / 100;
              return (
                <div key={p.id_prevision} className="doublon-choix">
                  <span>Prévision <b>{p.libelle}</b> · {fmtAr(p.montant)} · le {fmtDate(p.date_prevue)}</span>
                  {reste > 0 ? <>
                    <button className="btn btn-secondaire btn-sm" disabled={occupe} onClick={() => repondre(m, p.id_prevision)}>Oui, il reste {fmtAr(reste)}</button>
                    <button className="btn btn-secondaire btn-sm" disabled={occupe} onClick={() => repondre(m, p.id_prevision, true)}>Oui, soldée</button>
                  </> : <button className="btn btn-secondaire btn-sm" disabled={occupe} onClick={() => repondre(m, p.id_prevision)}>Oui, c'est la même</button>}
                </div>
              );
            })}
            <button className="btn btn-lien btn-sm" disabled={occupe} onClick={() => repondre(m, null)}>Non, c'est autre chose</button>
          </li>
        ))}
      </ul>
    </Carte>
  );
}
