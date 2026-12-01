import { useState } from "react";
import { api, qs } from "./api";
import { Alerte, Chargement, Kpi, Segment, useChargement } from "./ui.jsx";
import { C, Courbes, Ecarts } from "./Graphiques.jsx";
import { fmtAr, fmtDate, fmtMois, fmtPct } from "./format.js";

const PASSE = [[3, "3 mois"], [6, "6 mois"], [12, "12 mois"]];
const nombre = (v) => (v === null || v === undefined ? null : Number(v));

// Une teinte et un trait par nature : réel en noir plein, prévu en gris tireté, à venir en pointillé.
const REEL = { couleur: C.entree, points: true };
const PREVU = { couleur: "#8c8c8c", tirets: true, points: true };
const AVENIR = { couleur: C.prudent, motif: "2 4", points: true };

export default function ReelPrevu() {
  const [passe, setPasse] = useState(6);
  const { donnees: d, chargement, erreur } = useChargement(() => api(`/rapports/comparaison${qs({ mois: passe })}`), [passe]);
  if (erreur) return <Alerte ton="ko">{erreur}</Alerte>;
  if (chargement && !d) return <Chargement lignes={5} />;

  const clos = d.lignes.filter((l) => l.etat === "CLOS");
  const compares = clos.filter((l) => l.solde_prevu !== null);
  const point = (nom, reel = null, prevu = null, avenir = null) => ({ nom, reel: nombre(reel), prevu: nombre(prevu), avenir: nombre(avenir) });
  const soldes = [
    ...clos.map((l) => point(fmtMois(l.mois), l.solde_reel, l.solde_prevu)),
    point("Auj.", d.solde_actuel, null, d.solde_actuel),
    ...d.lignes.filter((l) => l.etat !== "CLOS").map((l) => point(`fin ${fmtMois(l.mois)}`, null, null, l.solde_avenir)),
  ];
  const flux = (sens) => d.lignes.map((l) => ({
    nom: fmtMois(l.mois), reel: l.etat === "CLOS" ? nombre(l[`reel_${sens}`]) : null, prevu: nombre(l[`prevu_${sens}`]), // un mois entamé ferait chuter la courbe réelle
  }));
  let reelCumule = 0, prevuCumule = 0;
  const cumul = compares.map((l) => {
    reelCumule += Number(l.reel_recettes) - Number(l.reel_depenses);
    prevuCumule += Number(l.prevu_recettes) - Number(l.prevu_depenses);
    return { nom: fmtMois(l.mois), reel: reelCumule, prevu: prevuCumule };
  });
  const ecarts = compares.map((l) => ({ nom: fmtMois(l.mois), ecart: Number(l.solde_reel) - Number(l.solde_prevu) }));
  const fin = d.lignes[d.lignes.length - 1];
  const taux = (t) => (t.taux === null ? "Rien de prévu sur les mois terminés" : `${fmtAr(t.reel)} réalisés sur ${fmtAr(t.prevu)} prévus`);
  const duo = [{ cle: "reel", nom: "Réel", ...REEL }, { cle: "prevu", nom: "Prévu", ...PREVU }];

  return (
    <div className={chargement ? "en-recalcul" : undefined}>
      <div className="filtre-graphique"><span>Mois passés à comparer</span><Segment valeur={passe} onChange={setPasse} options={PASSE} />
        <small>Prévu : prévisions saisies et échéances des créances et dettes de chaque mois.</small></div>
      {compares.length < clos.length && <Alerte ton="info">{clos.length - compares.length} mois sans aucune prévision ni échéance : la courbe « Prévu » s'y interrompt.</Alerte>}
      {!clos.length && <Alerte ton="info">Aucun mois terminé avec des opérations : la comparaison apparaîtra à la fin du premier mois.</Alerte>}

      <div className="kpis">
        <Kpi libelle="Solde réel aujourd'hui" valeur={fmtAr(d.solde_actuel)} icone="portefeuille" note={`au ${fmtDate(d.aujourdhui)}`} />
        <Kpi libelle="Solde à venir" valeur={fmtAr(fin.solde_avenir)} icone="balance" ton={Number(fin.solde_avenir) < Number(d.seuil) ? "ko" : "brand"} note={`à fin ${fmtMois(fin.mois)}`} />
        <Kpi libelle="Recettes réalisées / prévues" valeur={fmtPct(d.recettes.taux)} icone="flecheHaut" ton="ok" note={taux(d.recettes)} />
        <Kpi libelle="Dépenses réalisées / prévues" valeur={fmtPct(d.depenses.taux)} icone="flecheBas" ton="ko" note={taux(d.depenses)} />
      </div>

      <Courbes titre="Solde réel, solde prévu et solde à venir" sousTitre="Fin de chaque mois. Le prévu part du solde réel de début de mois." x="nom" xTitre="Mois"
        donnees={soldes} seuil={Number(d.seuil)} hauteur={300}
        series={[{ cle: "reel", nom: "Réel", ...REEL }, { cle: "prevu", nom: "Prévu", ...PREVU }, { cle: "avenir", nom: "À venir", ...AVENIR }]} />
      <div className="grille g-2">
        <Courbes titre="Recettes : réel et prévu" sousTitre="Réel : mois terminés. Prévu : jusqu'à 3 mois après le mois en cours." x="nom" xTitre="Mois" donnees={flux("recettes")} series={duo} />
        <Courbes titre="Dépenses : réel et prévu" sousTitre="Réel : mois terminés. Prévu : jusqu'à 3 mois après le mois en cours." x="nom" xTitre="Mois" donnees={flux("depenses")} series={duo} />
        <Courbes titre="Résultat cumulé : réel et prévu" sousTitre="Recettes moins dépenses, additionnées sur les mois comparés" aire x="nom" xTitre="Mois" donnees={cumul} series={duo} />
        <Ecarts titre="Écart de solde par mois" sousTitre="Solde réel moins solde prévu" x="nom" xTitre="Mois" donnees={ecarts} cle="ecart" nom="Écart"
          legende={[{ nom: "Mieux que prévu", couleur: C.entree }, { nom: "Moins bien que prévu", couleur: C.negatif }]} />
      </div>
    </div>
  );
}
