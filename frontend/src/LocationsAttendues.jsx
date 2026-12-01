import { Badge, Carte, Kpi, Vide } from "./ui.jsx";
import { fmtAr, fmtDate } from "./format.js";
import { AucunResultat, Filtres, PERIODES_A_VENIR, Pagination, Th, useListe, useOptions } from "./liste.jsx";

const NATURE = { LOYER: ["Loyer mensuel", "info"], PAIEMENT: ["Paiement du contrat", "info"], ESTIMATION: ["Estimation saisie", "attente"] };

// Part « location » des prévisions, paiement par paiement : ces montants sont déjà dans les totaux.
export default function LocationsAttendues({ donnees, jusqua, allerVers }) {
  const lignes = donnees?.lignes || [];
  const clients = useOptions(lignes.filter((l) => l.client), (l) => [l.client, l.client]);
  const liste = useListe(lignes, {
    texte: (l) => [l.numero, l.client, l.objet, Number(l.montant)],
    filtres: { nature: (l, v) => l.nature === v, client: (l, v) => l.client === v },
    date: (l) => l.date,
    tris: { date: (l) => l.date, client: (l) => l.client || "", montant: (l) => Number(l.montant) },
    tri: ["date", "asc"],
  });
  const retard = lignes.filter((l) => l.en_retard).reduce((s, l) => s + Number(l.montant), 0);

  return (
    <>
      <div className="kpis">
        <Kpi libelle="Locations attendues" valeur={fmtAr(donnees?.total || 0)} icone="location" ton="ok" note={`jusqu'au ${fmtDate(jusqua)}, déjà dans les totaux`} />
        <Kpi libelle="Dont en retard" valeur={fmtAr(retard)} icone="alerte" ton={retard ? "ko" : "ok"} note="Date de paiement dépassée" />
      </div>
      <Carte plat>
        {lignes.length > 0 && <Filtres liste={liste} recherche="N° de contrat, client, bien loué" periode={{ libelle: "Date prévue", choix: PERIODES_A_VENIR }} champs={[
          { nom: "nature", libelle: "Nature", options: Object.entries(NATURE).map(([k, v]) => [k, v[0]]) },
          { nom: "client", libelle: "Client", options: clients },
        ]} />}
        {lignes.length && !liste.nombre ? <AucunResultat liste={liste} /> : lignes.length ? (
          <div className="table-defile"><table className="tableau">
            <thead><tr><Th liste={liste} col="date">Date prévue</Th><Th liste={liste} col="client">Client</Th><th>Contrat et bien loué</th><th>Nature</th><Th liste={liste} col="montant" num>Montant</Th></tr></thead>
            <tbody>{liste.visibles.map((l, i) => (
              <tr key={`${l.numero || l.objet}-${l.date}-${i}`}>
                <td>{fmtDate(l.date)}</td>
                <td>{l.client || "—"}</td>
                <td>{l.numero ? <button className="btn btn-lien" style={{ padding: 0 }} onClick={() => allerVers("locations", l.numero)}>{l.numero}</button> : l.objet}{l.numero && <span className="sous">{l.objet}</span>}</td>
                <td><Badge ton={NATURE[l.nature][1]}>{NATURE[l.nature][0]}</Badge>
                  {l.en_retard && <> <Badge ton="ko">En retard</Badge></>}
                  {l.sans_contrat && <> <Badge ton="ko">Contrat à joindre</Badge></>}
                  {l.projet && <> <Badge ton="attente">{l.comptee ? "Projet" : "Projet non compté"}</Badge></>}</td>
                <td className={`num${l.comptee ? "" : " texte-doux"}`}>{l.comptee ? <b>{fmtAr(l.montant)}</b> : fmtAr(l.montant)}</td>
              </tr>
            ))}</tbody>
          </table></div>
        ) : <Vide icone="location" titre="Aucune location attendue sur cette durée" texte="Les contrats de la section Location apparaissent ici. Allongez la durée pour voir les paiements plus lointains." />}
        <Pagination liste={liste} />
      </Carte>
    </>
  );
}
