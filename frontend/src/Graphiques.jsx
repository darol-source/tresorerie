import { useState } from "react";
import { Area, Bar, BarChart, CartesianGrid, Cell, ComposedChart, LabelList, Line, LineChart, Pie, PieChart, ReferenceLine, ResponsiveContainer, Tooltip, Treemap, XAxis, YAxis } from "recharts";
import { Carte, Vide } from "./ui.jsx";
import { fmtAr, fmtCompact, fmtPct } from "./format.js";

// Graduations : une décimale, pour que « 10,5 M » ne s'affiche pas « 11 M ».
const compact = new Intl.NumberFormat("fr-FR", { notation: "compact", maximumFractionDigits: 1 });
const fmtAxe = (n) => compact.format(Number(n) || 0);

// Graphiques en niveaux de gris : les séries se distinguent par leur clarté (et par des tirets pour les courbes), lisibles aussi en cas de daltonisme.
// Une teinte désigne toujours la même chose : entrées en noir, sorties en gris moyen, comparaison en gris clair. Le rouge reste réservé aux alertes.
export const C = {
  entree: "#262626", sortie: "#8c8c8c", prudent: "#5c5c5c", avant: "#d4d4d4", negatif: "#dc2626",
  anciennete: ["#bdbdbd", "#929292", "#626262", "#262626"], grille: "#ebebeb", axe: "#6b6b6b",
};

const AXE = { tickLine: false, axisLine: false, fontSize: 12, tick: { fill: C.axe } };
const grille = (vertical = false) => <CartesianGrid stroke={C.grille} vertical={vertical} horizontal={!vertical} />;
const bulle = (titre) => <Tooltip formatter={(v) => (v === null ? "—" : fmtAr(v))} labelFormatter={titre} cursor={{ fill: "rgba(0,0,0,.04)", stroke: C.avant }} />;
const court = (t, n = 22) => (String(t).length > n ? `${String(t).slice(0, n - 1)}…` : t);

const Legende = ({ series }) => (
  <ul className="legende">{series.map((s) => <li key={s.cle || s.nom}><i style={{ background: s.couleur, color: s.couleur }} className={s.trait ? (s.motif ? "trait pointille" : s.tirets ? "trait tirets" : "trait") : undefined} />{s.nom}</li>)}</ul>
);

// Carte d'un graphique : légende, et « Voir les chiffres » qui remplace le dessin par un tableau lisible sans la couleur.
// colonnes : [[clé, libellé, format?]] ; la première colonne nomme la ligne.
export function Graphique({ titre, sousTitre, actions, legende, colonnes, lignes, vide, hauteur = 260, libre, children }) {
  const [tableau, setTableau] = useState(false);
  const rien = !lignes.length;
  return (
    <Carte classe="graphique" titre={titre} sousTitre={sousTitre} actions={<>{actions}{!rien && <button type="button" className="btn btn-lien btn-sm" aria-pressed={tableau}
      aria-label={`${tableau ? "Voir le graphique" : "Voir les chiffres"} : ${titre}`} onClick={() => setTableau((v) => !v)}>{tableau ? "Graphique" : "Chiffres"}</button>}</>}>
      {rien ? <Vide icone="rapports" titre={vide || "Rien à afficher"} /> : tableau ? (
        <div className="table-defile chiffres" style={{ maxHeight: Math.max(hauteur, 220) }}><table className="tableau">
          <thead><tr>{colonnes.map(([k, l], i) => <th key={k} className={i ? "num" : undefined}>{l}</th>)}</tr></thead>
          <tbody>{lignes.map((l, n) => <tr key={n}>{colonnes.map(([k, , f], i) => <td key={k} className={i ? "num" : undefined}>{l[k] === null ? "—" : f ? f(l[k]) : i ? fmtAr(l[k]) : l[k]}</td>)}</tr>)}</tbody>
        </table></div>
      ) : (<>
        {legende && <Legende series={legende} />}
        {libre ? children : <div style={{ height: hauteur }}><ResponsiveContainer>{children}</ResponsiveContainer></div>}
      </>)}
    </Carte>
  );
}

/* ---- barres verticales : une ou plusieurs séries côte à côte ---- */
export function Colonnes({ titre, sousTitre, actions, donnees, x, xTitre, series, vide, hauteur, couleurs }) {
  return (
    <Graphique titre={titre} sousTitre={sousTitre} actions={actions} vide={vide} hauteur={hauteur} lignes={donnees}
      legende={series.length > 1 ? series : null} colonnes={[[x, xTitre], ...series.map((s) => [s.cle, s.nom])]}>
      <BarChart data={donnees} barGap={2} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
        {grille()}<XAxis dataKey={x} {...AXE} minTickGap={8} /><YAxis tickFormatter={fmtAxe} width={58} {...AXE} />{bulle()}
        {series.map((s) => (
          <Bar key={s.cle} dataKey={s.cle} name={s.nom} fill={s.couleur} radius={[4, 4, 0, 0]} maxBarSize={couleurs ? 48 : 22}>
            {couleurs && donnees.map((_, i) => <Cell key={i} fill={couleurs[i % couleurs.length]} />)}
          </Bar>
        ))}
      </BarChart>
    </Graphique>
  );
}

/* ---- barres au-dessus et au-dessous de zéro ---- */
export function Ecarts({ titre, sousTitre, donnees, x, xTitre, cle, nom, positif = C.entree, negatif = C.negatif, legende }) {
  return (
    <Graphique titre={titre} sousTitre={sousTitre} lignes={donnees} legende={legende} colonnes={[[x, xTitre], [cle, nom]]}>
      <BarChart data={donnees} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
        {grille()}<XAxis dataKey={x} {...AXE} minTickGap={8} /><YAxis tickFormatter={fmtAxe} width={58} {...AXE} />{bulle()}
        <ReferenceLine y={0} stroke={C.axe} />
        <Bar dataKey={cle} name={nom} maxBarSize={22} radius={[4, 4, 0, 0]}>{donnees.map((l, i) => <Cell key={i} fill={l[cle] >= 0 ? positif : negatif} />)}</Bar>
      </BarChart>
    </Graphique>
  );
}

/* ---- barres horizontales : classement, comparaison, ancienneté ---- */
export function Barres({ titre, sousTitre, donnees, y, yTitre, series, couleurs, etiquettes, colonnes, vide }) {
  const hauteur = Math.max(150, donnees.length * (series.length * 16 + 22) + 30);
  return (
    <Graphique titre={titre} sousTitre={sousTitre} vide={vide} hauteur={hauteur} lignes={donnees}
      legende={series.length > 1 ? series : null} colonnes={colonnes || [[y, yTitre], ...series.map((s) => [s.cle, s.nom])]}>
      <BarChart data={donnees} layout="vertical" barGap={2} margin={{ top: 0, right: etiquettes ? 76 : 12, left: 0, bottom: 0 }}>
        {grille(true)}<XAxis type="number" tickFormatter={fmtAxe} {...AXE} /><YAxis type="category" dataKey={y} width={140} tickFormatter={(t) => court(t)} {...AXE} />{bulle()}
        {series.map((s) => (
          <Bar key={s.cle} dataKey={s.cle} name={s.nom} fill={s.couleur} radius={[0, 4, 4, 0]} maxBarSize={18}>
            {couleurs && donnees.map((_, i) => <Cell key={i} fill={couleurs[i % couleurs.length]} />)}
            {etiquettes && <LabelList dataKey={s.cle} position="right" formatter={(v) => (v ? fmtCompact(v) : "")} fontSize={12} fill={C.axe} />}
          </Bar>
        ))}
      </BarChart>
    </Graphique>
  );
}

/* ---- courbes ---- */
export function Courbes({ titre, sousTitre, actions, donnees, x, xTitre, series, seuil, hauteur, aire, titreBulle }) {
  const Dessin = aire ? ComposedChart : LineChart;
  const legende = [...series, ...(seuil === undefined ? [] : [{ cle: "seuil", nom: "Seuil minimum", couleur: C.negatif }])].map((s) => ({ ...s, trait: true }));
  return (
    <Graphique titre={titre} sousTitre={sousTitre} actions={actions} hauteur={hauteur} lignes={donnees} legende={legende.length > 1 ? legende : null}
      colonnes={[[x, xTitre], ...series.map((s) => [s.cle, s.nom])]}>
      <Dessin data={donnees} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
        {grille()}<XAxis dataKey={x} {...AXE} minTickGap={24} /><YAxis tickFormatter={fmtAxe} width={58} {...AXE} domain={[(min) => Math.min(0, min), "auto"]} />{bulle(titreBulle)}
        {seuil !== undefined && <ReferenceLine y={seuil} stroke={C.negatif} strokeDasharray="5 4" ifOverflow="extendDomain" />}
        {aire && <Area dataKey={series[0].cle} name={series[0].nom} stroke={series[0].couleur} strokeWidth={2} fill={series[0].couleur} fillOpacity={0.1} dot={false} />}
        {series.slice(aire ? 1 : 0).map((s) => <Line key={s.cle} dataKey={s.cle} name={s.nom} stroke={s.couleur} strokeWidth={2} strokeDasharray={s.motif || (s.tirets ? "7 4" : undefined)} dot={s.points ? { r: 3, fill: s.couleur, strokeWidth: 0 } : false} activeDot={{ r: 5, stroke: "#fff", strokeWidth: 2 }} connectNulls={false} />)}
      </Dessin>
    </Graphique>
  );
}

/* ---- répartition : anneau et pavés, du plus foncé (la plus grosse part) au plus clair ---- */
const PARTS = ["#171717", "#4a4a4a", "#757575", "#9e9e9e", "#c4c4c4", "#e0e0e0"];
// Six parts au plus : au-delà, les gris ne se distinguent plus, les plus petites sont regroupées.
export function enParts(lignes, nom, cle, max = PARTS.length) {
  const triees = lignes.filter((l) => l[cle] > 0).sort((a, b) => b[cle] - a[cle]);
  const total = triees.reduce((s, l) => s + l[cle], 0);
  const reste = triees.length > max ? triees.slice(max - 1) : [];
  const gardees = reste.length ? [...triees.slice(0, max - 1), { [nom]: "Autres catégories", [cle]: reste.reduce((s, l) => s + l[cle], 0), precedent: reste.reduce((s, l) => s + (l.precedent || 0), 0) }] : triees;
  return gardees.map((l, i) => ({ ...l, part: Math.round((l[cle] / total) * 1000) / 10, couleur: PARTS[i] }));
}
const colonnesParts = (nom, nomTitre, cle) => [[nom, nomTitre], [cle, "Période"], ["part", "Part", fmtPct], ["precedent", "Période précédente"]];

export function Donut({ titre, sousTitre, donnees, nom, nomTitre, cle, vide }) {
  const parts = enParts(donnees, nom, cle);
  const total = parts.reduce((s, l) => s + l[cle], 0);
  return (
    <Graphique titre={titre} sousTitre={sousTitre} vide={vide} lignes={parts} colonnes={colonnesParts(nom, nomTitre, cle)} libre>
      <div className="donut">
        <div className="donut-dessin">
          <ResponsiveContainer>
            <PieChart>
              <Pie data={parts} dataKey={cle} nameKey={nom} innerRadius="64%" outerRadius="100%" startAngle={90} endAngle={-270} stroke="#fff" strokeWidth={2}>
                {parts.map((l) => <Cell key={l[nom]} fill={l.couleur} />)}
              </Pie>
              <Tooltip formatter={(v) => fmtAr(v)} wrapperStyle={{ zIndex: 2 }} />
            </PieChart>
          </ResponsiveContainer>
          <div className="donut-centre"><b>{fmtCompact(total)} Ar</b><small>au total</small></div>
        </div>
        <ul className="donut-legende">{parts.map((l) => <li key={l[nom]}><i style={{ background: l.couleur }} /><span>{l[nom]}</span><b>{fmtPct(l.part)}</b><small>{fmtAr(l[cle])}</small></li>)}</ul>
      </div>
    </Graphique>
  );
}

function Pave({ x, y, width, height, index, nom, parts }) {
  const l = parts[index];
  if (!l || !(width > 0) || !(height > 0)) return null;
  const encre = index < 3 ? "#fff" : "#141414";
  return (
    <g>
      <rect x={x} y={y} width={width} height={height} fill={l.couleur} stroke="#fff" strokeWidth={2} />
      {width > 74 && height > 38 && <>
        <text x={x + 8} y={y + 18} fontSize={12} fontWeight={600} fill={encre} stroke="none">{court(l[nom], Math.floor((width - 12) / 7))}</text>
        <text x={x + 8} y={y + 33} fontSize={12} fill={encre} stroke="none">{fmtPct(l.part)}</text>
      </>}
    </g>
  );
}
export function Paves({ titre, sousTitre, donnees, nom, nomTitre, cle, vide, hauteur = 220 }) {
  const parts = enParts(donnees, nom, cle);
  return (
    <Graphique titre={titre} sousTitre={sousTitre} vide={vide} hauteur={hauteur} lignes={parts} colonnes={colonnesParts(nom, nomTitre, cle)}
      legende={parts.map((l) => ({ cle: l[nom], nom: l[nom], couleur: l.couleur }))}>
      <Treemap data={parts} dataKey={cle} nameKey={nom} isAnimationActive={false} content={<Pave parts={parts} nom={nom} />}><Tooltip formatter={(v) => fmtAr(v)} /></Treemap>
    </Graphique>
  );
}

/* ---- sucettes : un classement court, un trait fin et un point ---- */
const Sucette = ({ x, y, width, height, fill }) => (
  <g><rect x={x} y={y + height / 2 - 1} width={Math.max(0, width)} height={2} fill={fill} /><circle cx={x + Math.max(0, width)} cy={y + height / 2} r={6} fill={fill} /></g>
);
export function Sucettes({ titre, sousTitre, donnees, y, yTitre, cle, nom, couleur, colonnes, vide }) {
  const hauteur = Math.max(150, donnees.length * 38 + 30);
  return (
    <Graphique titre={titre} sousTitre={sousTitre} vide={vide} hauteur={hauteur} lignes={donnees} colonnes={colonnes || [[y, yTitre], [cle, nom]]}>
      <BarChart data={donnees} layout="vertical" margin={{ top: 0, right: 82, left: 0, bottom: 0 }}>
        {grille(true)}<XAxis type="number" tickFormatter={fmtAxe} {...AXE} /><YAxis type="category" dataKey={y} width={140} tickFormatter={(t) => court(t)} {...AXE} />{bulle()}
        <Bar dataKey={cle} name={nom} fill={couleur} maxBarSize={14} shape={<Sucette />} isAnimationActive={false}>
          <LabelList dataKey={cle} position="right" offset={12} formatter={(v) => (v ? fmtCompact(v) : "")} fontSize={12} fill={C.axe} />
        </Bar>
      </BarChart>
    </Graphique>
  );
}

/* ---- petite courbe sans axes pour une tuile ---- */
export const MiniCourbe = ({ donnees, cle }) => (
  <div className="mini-courbe" aria-hidden="true"><ResponsiveContainer><LineChart data={donnees} margin={{ top: 3, right: 2, left: 2, bottom: 3 }}>
    <YAxis hide domain={["dataMin", "dataMax"]} /><Line dataKey={cle} stroke={C.entree} strokeWidth={2} dot={false} isAnimationActive={false} />
  </LineChart></ResponsiveContainer></div>
);
