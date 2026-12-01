import { api } from "./api";
import { Alerte, Badge, Carte, Chargement, PageTete, Vide, useChargement } from "./ui.jsx";
import { fmtAr, fmtDate } from "./format.js";
import { ligneCliquable } from "./liste.jsx";

// Ce qui attend une action, selon le rôle. Cliquer sur une ligne ouvre l'écran concerné, filtré sur cet élément.
export default function ATraiter({ rafraichir, allerVers }) {
  const { donnees, chargement, erreur, recharger } = useChargement(() => api("/a-traiter"), [], { intervalle: 60000 });
  if (erreur) return <Alerte ton="ko">{erreur}</Alerte>;
  if (chargement && !donnees) return <Chargement />;
  const groupes = donnees?.groupes || [];

  return (
    <>
      <PageTete titre="À traiter" sousTitre="Ce qui attend une action de votre part."
        actions={<button className="btn btn-secondaire" onClick={() => { recharger(); rafraichir?.(); }}>Actualiser</button>} />
      {!groupes.length && <Carte plat><Vide icone="validations" titre="Tout est à jour" texte="Rien n'attend d'action pour le moment." /></Carte>}
      {groupes.map((g) => (
        <Carte key={g.cle} plat sousTitre={g.aide}
          titre={<>{g.titre} <Badge ton={g.compte ? "attente" : "info"}>{g.nombre}</Badge></>}
          actions={<button className="btn btn-secondaire btn-sm" onClick={() => allerVers(g.page)} aria-label={`Tout voir : ${g.titre}`}>Tout voir</button>}>
          <div className="table-defile"><table className="tableau"><tbody>
            {g.elements.map((e, i) => (
              <tr key={i} {...ligneCliquable(() => allerVers(g.page, e.cherche))}>
                <td style={{ width: 110 }} className={e.retard ? "texte-ko" : undefined}>{e.date ? fmtDate(e.date) : ""}</td>
                <td>{e.titre}<span className="sous">{e.detail}</span></td>
                <td className="num">{e.montant === null ? "" : fmtAr(e.montant)}</td>
              </tr>
            ))}
          </tbody></table></div>
          {g.nombre > g.elements.length && <div className="pied-liste"><button className="btn btn-lien btn-sm" onClick={() => allerVers(g.page)}>et {g.nombre - g.elements.length} de plus</button></div>}
        </Carte>
      ))}
    </>
  );
}
