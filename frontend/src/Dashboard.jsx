import { useState } from "react";
import { api, qs } from "./api";
import { Alerte, Badge, Carte, Chargement, Onglets, PageTete, Segment, Vide, useChargement } from "./ui.jsx";
import { Icone } from "./icones.jsx";
import { fmtAr, fmtDate, fmtMois, fmtPct } from "./format.js";
import { STATUT_MV, TYPE_COMPTE } from "./libelles.js";
import { Barres, C, Colonnes, Courbes, Donut, Ecarts, MiniCourbe, Paves, Sucettes } from "./Graphiques.jsx";

const VUES = [["decider", "Décider"], ["flux", "Recettes et dépenses"], ["tiers", "Créances et dettes"], ["budgets", "Suivi des budgets"]];
const PERIODES = [["mois", "Ce mois"], ["trimestre", "90 jours"], ["annee", "Cette année"]];
const HORIZONS = [[30, "30 j"], [90, "90 j"], [180, "6 mois"]];
const NIVEAUX = { critique: ["ko", "alerte", "Urgent"], attention: ["attente", "alerte", "À décider"], info: ["info", "info", "À savoir"] };
const jourMois = (d) => fmtDate(d).slice(0, 5);
const nombres = (lignes, cles) => lignes.map((l) => ({ ...l, ...Object.fromEntries(cles.map((k) => [k, l[k] === null ? null : Number(l[k])])) }));

// « +12 % » par rapport à une référence ; rien si la comparaison n'a pas de sens.
const variation = (actuel, avant) => (Number(avant) ? (Number(actuel) - Number(avant)) / Math.abs(Number(avant)) * 100 : null);
const Delta = ({ valeur, bonSiHausse = true, texte }) => (
  <span className="tuile-delta"><b className={Number(valeur) === 0 ? "" : (Number(valeur) > 0) === bonSiHausse ? "texte-ok" : "texte-ko"}>
    {Number(valeur) > 0 ? "▲ +" : Number(valeur) < 0 ? "▼ −" : ""}{fmtAr(Math.abs(Number(valeur)))}</b> {texte}</span>
);
const Tuile = ({ libelle, valeur, ton, principal, children }) => (
  <div className={`tuile ${principal ? "principale" : ""}`}>
    <span className="kpi-libelle">{libelle}</span><span className={`tuile-valeur ${ton ? `texte-${ton}` : ""}`}>{valeur}</span>{children}
  </div>
);

export default function Dashboard({ allerVers }) {
  const [vue, setVue] = useState("decider");
  const [periode, setPeriode] = useState("mois");
  const [horizon, setHorizon] = useState(90);
  const { donnees: d, chargement, erreur, majA, recharger } = useChargement(
    () => api(`/dashboard/decisionnel${qs({ periode, horizon })}`), [periode, horizon], { intervalle: 60000 }); // mise à jour automatique chaque minute
  if (erreur) return <Alerte ton="ko">{erreur}</Alerte>;
  if (chargement && !d) return <Chargement lignes={6} />;
  const aujourdhui = new Date().toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
  const urgents = d.decisions.filter((x) => x.niveau !== "info").length;

  return (
    <>
      <PageTete titre="Tableau de bord" sousTitre={aujourdhui.charAt(0).toUpperCase() + aujourdhui.slice(1)}
        actions={<>
          <span className="texte-doux" style={{ marginRight: 10 }} aria-live="polite">{majA ? `Mis à jour à ${majA.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" })}` : ""}</span>
          <button className="btn btn-secondaire" onClick={() => recharger()} title="Actualiser maintenant">Actualiser</button>{" "}
          <a className="btn btn-secondaire" href="#/rapports">Voir les rapports</a></>} />
      {d.comptes_exclus_devise.length > 0 && <Alerte ton="info">Comptes dans une autre devise, non additionnés : {d.comptes_exclus_devise.map((c) => `${c.libelle} (${c.devise})`).join(", ")}.</Alerte>}

      <Indicateurs d={d} />
      <div className="vues"><Onglets valeur={vue} onChange={setVue} options={VUES.map(([k, l]) => [k, k === "decider" && urgents ? `${l} (${urgents})` : l])} /></div>
      <div className={chargement ? "en-recalcul" : undefined}>
        {vue === "decider" && <Decider d={d} horizon={horizon} setHorizon={setHorizon} allerVers={allerVers} />}
        {vue === "flux" && <Flux d={d} periode={periode} setPeriode={setPeriode} />}
        {vue === "tiers" && <Tiers d={d} />}
        {vue === "budgets" && <Budgets d={d} />}
      </div>
    </>
  );
}

function Indicateurs({ d }) {
  const i = d.indicateurs, p = d.projection;
  const autonomie = i.autonomie_mois;
  return (
    <div className="tuiles">
      <Tuile principal libelle="Solde total de trésorerie" valeur={fmtAr(i.solde_total)}>
        <MiniCourbe donnees={nombres(d.tendance, ["solde"])} cle="solde" />
        <Delta valeur={i.solde_total - i.solde_il_y_a_30j} texte="en 30 jours" />
      </Tuile>
      <Tuile libelle="Disponible au-dessus des seuils" valeur={fmtAr(i.marge)} ton={Number(i.marge) < 0 ? "ko" : undefined}>
        <small>Seuils minimums des comptes : {fmtAr(i.seuil_total)}</small>
      </Tuile>
      <Tuile libelle="Autonomie sans nouvelle recette" valeur={autonomie === null ? "n/d" : `${String(autonomie).replace(".", ",")} mois`} ton={autonomie !== null && autonomie < 2 ? "ko" : undefined}>
        <small>{i.depense_mensuelle === null ? "Il faut 30 jours d'historique" : `Dépense moyenne : ${fmtAr(i.depense_mensuelle)} par mois`}</small>
      </Tuile>
      <Tuile libelle="Résultat du mois" valeur={fmtAr(i.resultat_mois)} ton={Number(i.resultat_mois) < 0 ? "ko" : "ok"}>
        <Delta valeur={i.resultat_mois - i.resultat_mois_prec} texte="vs mois dernier à la même date" />
      </Tuile>
      <Tuile libelle="Solde attendu dans 30 jours" valeur={fmtAr(p.solde_30j)} ton={Number(p.solde_30j) < Number(p.seuil) ? "ko" : undefined}>
        <small>Prudent : {fmtAr(p.solde_30j_prudent)}</small>
      </Tuile>
    </div>
  );
}

function Decider({ d, horizon, setHorizon, allerVers }) {
  const p = d.projection;
  const points = nombres(p.points, ["attendu", "prudent", "encaissements", "decaissements"]).map((x) => ({ ...x, semaine: jourMois(x.date) }));
  const maxi = Math.max(1, ...d.comptes.map((c) => Math.max(Number(c.solde), Number(c.seuil_minimum))));
  return (
    <>
      <div className="grille g-2-1">
        <Carte titre="Décisions à prendre" sousTitre="De la plus urgente à la moins urgente" plat>
          {d.decisions.length ? <ul className="decisions">{d.decisions.map((x, i) => {
            const [ton, icone, libelle] = NIVEAUX[x.niveau];
            return (
              <li key={i} className={`niveau-${x.niveau}`}>
                <Badge ton={ton}><Icone nom={icone} taille={13} />{libelle}</Badge>
                <div><b>{x.titre}</b><p>{x.detail}</p></div>
                <button className="btn btn-secondaire btn-sm" onClick={() => allerVers(x.page)} aria-label={`${x.action} : ${x.titre}`}>{x.action}</button>
              </li>
            );
          })}</ul> : <Vide icone="validations" titre="Aucune décision urgente" texte="Soldes, échéances et budgets ne demandent rien pour le moment." />}
        </Carte>
        <Carte titre="Soldes et seuils par compte" actions={<a className="btn btn-lien btn-sm" href="#/comptes">Gérer</a>}>
          {d.comptes.length ? d.comptes.map((c) => {
            const bas = Number(c.solde) < Number(c.seuil_minimum);
            return (
              <div key={c.id_compte} className="jauge-ligne">
                <div><span><b>{c.libelle}</b> <span className="texte-doux">· {TYPE_COMPTE[c.type] || c.type}</span></span><b className={bas ? "texte-ko" : ""}>{fmtAr(c.solde)}</b></div>
                <div className="jauge" role="img" aria-label={`${c.libelle} : ${fmtAr(c.solde)}, seuil ${fmtAr(c.seuil_minimum)}`}>
                  <i style={{ width: `${Math.max(0, Number(c.solde)) / maxi * 100}%`, background: bas ? C.negatif : C.entree }} />
                  {Number(c.seuil_minimum) > 0 && <em style={{ left: `${Number(c.seuil_minimum) / maxi * 100}%` }} title={`Seuil : ${fmtAr(c.seuil_minimum)}`} />}
                </div>
                <small className={bas ? "texte-ko" : "texte-doux"}>{bas ? `Manque ${fmtAr(c.seuil_minimum - c.solde)} pour atteindre le seuil` : Number(c.seuil_minimum) ? `Seuil : ${fmtAr(c.seuil_minimum)}` : "Sans seuil"}</small>
              </div>
            );
          }) : <Vide icone="comptes" titre="Aucun compte actif" />}
        </Carte>
      </div>

      <div className="filtre-graphique"><span>Horizon de la prévision</span><Segment valeur={horizon} onChange={setHorizon} options={HORIZONS} /></div>
      <Courbes titre="Solde à venir" aire x="semaine" xTitre="Au" donnees={points} seuil={Number(p.seuil)} hauteur={280}
        sousTitre={`Point le plus bas : ${fmtAr(p.bas.montant)} le ${fmtDate(p.bas.date)} (prudent : ${fmtAr(p.bas_prudent.montant)}). Prudent : les encaissements déjà en retard ne rentrent pas.`}
        series={[{ cle: "attendu", nom: "Attendu", couleur: C.entree }, { cle: "prudent", nom: "Prudent", couleur: C.prudent, tirets: true }]} />
      <Colonnes titre="Entrées et sorties attendues par semaine" sousTitre="Prévisions, factures ouvertes et bons de commande ; les retards sont comptés la première semaine."
        x="semaine" xTitre="Semaine jusqu'au" donnees={points}
        series={[{ cle: "encaissements", nom: "Entrées", couleur: C.entree }, { cle: "decaissements", nom: "Sorties", couleur: C.sortie }]} />
    </>
  );
}

function Flux({ d, periode, setPeriode }) {
  const [sens, setSens] = useState("depenses");
  const mois = nombres(d.mois, ["recettes", "depenses", "solde"]).map((m) => ({ ...m, nom: fmtMois(m.mois), net: m.recettes - m.depenses }));
  const rythme = nombres(d.rythme, [sens, `${sens}_prec`]);
  const cat = (s) => nombres(d.categories[s], ["montant", "precedent"]);
  const variations = cat("depenses").map((c) => ({ categorie: c.categorie, variation: c.montant - c.precedent })).filter((c) => c.variation).sort((a, b) => b.variation - a.variation);
  const comparaison = `du ${fmtDate(d.periode.debut)} au ${fmtDate(d.periode.fin)}, comparé à la période du ${fmtDate(d.periode.debut_prec)} au ${fmtDate(d.periode.fin_prec)}`;
  return (
    <>
      <div className="grille g-2">
        <Colonnes titre="Recettes et dépenses par mois" sousTitre="12 derniers mois, opérations validées" x="nom" xTitre="Mois" donnees={mois} vide="Aucune opération validée"
          series={[{ cle: "recettes", nom: "Recettes", couleur: C.entree }, { cle: "depenses", nom: "Dépenses", couleur: C.sortie }]} />
        <Ecarts titre="Résultat net par mois" sousTitre="Recettes moins dépenses" x="nom" xTitre="Mois" donnees={mois} cle="net" nom="Résultat net"
          legende={[{ nom: "Excédent", couleur: C.entree }, { nom: "Déficit", couleur: C.negatif }]} />
        <Courbes titre="Solde en fin de mois" aire x="nom" xTitre="Mois" donnees={mois} series={[{ cle: "solde", nom: "Solde", couleur: C.entree }]} />
        <Courbes titre="Rythme du mois" sousTitre="Cumul jour par jour, comparé au mois dernier" x="jour" xTitre="Jour" donnees={rythme} titreBulle={(j) => `Jour ${j}`}
          actions={<Segment valeur={sens} onChange={setSens} options={[["depenses", "Dépenses"], ["recettes", "Recettes"]]} />}
          series={[{ cle: sens, nom: "Ce mois", couleur: sens === "depenses" ? C.sortie : C.entree }, { cle: `${sens}_prec`, nom: "Mois dernier", couleur: C.avant }]} />
      </div>

      <div className="filtre-graphique"><span>Période analysée</span><Segment valeur={periode} onChange={setPeriode} options={PERIODES} /><small>{comparaison}</small></div>
      <div className="grille g-2">
        <Donut titre="Dépenses par catégorie" nom="categorie" nomTitre="Catégorie" cle="montant" donnees={cat("depenses")} vide="Aucune dépense sur la période" />
        <Paves titre="Recettes par catégorie" sousTitre="La surface d'un pavé suit le montant" nom="categorie" nomTitre="Catégorie" cle="montant" donnees={cat("recettes")} vide="Aucune recette sur la période" />
        <Barres titre="Ce qui a changé dans les dépenses" sousTitre="Noir : en hausse. Gris : en baisse." y="categorie" yTitre="Catégorie" donnees={variations}
          series={[{ cle: "variation", nom: "Variation", couleur: C.sortie }]} couleurs={variations.map((v) => (v.variation > 0 ? C.entree : C.sortie))} vide="Aucune variation" />
        <Tiercage titre="Principaux clients" lignes={d.tiers.clients} couleur={C.entree} quoi="recettes" />
        <Tiercage titre="Principaux fournisseurs" lignes={d.tiers.fournisseurs} couleur={C.sortie} quoi="dépenses" />
      </div>

      <Carte titre="Dernières transactions" plat actions={<a className="btn btn-lien btn-sm" href="#/mouvements">Tout voir</a>}>
        {d.dernieres_transactions.length ? (
          <div className="table-defile"><table className="tableau">
            <thead><tr><th>Date</th><th>Libellé</th><th>Compte</th><th className="num">Montant</th><th>Statut</th></tr></thead>
            <tbody>{d.dernieres_transactions.map((m) => {
              const [lib, ton] = STATUT_MV[m.statut];
              return (
                <tr key={m.id_mouvement}>
                  <td>{fmtDate(m.date_mouvement)}</td><td>{m.libelle}<span className="sous">{m.reference}</span></td><td>{m.compte_libelle}</td>
                  <td className={`num ${m.type_mouvement === "ENCAISSEMENT" ? "texte-ok" : "texte-ko"}`}>{m.type_mouvement === "ENCAISSEMENT" ? "+" : "−"}{fmtAr(m.montant)}</td>
                  <td><Badge ton={ton}>{lib}</Badge></td>
                </tr>
              );
            })}</tbody>
          </table></div>
        ) : <Vide icone="mouvements" titre="Aucune transaction" texte="Enregistrez une première recette ou dépense." />}
      </Carte>
    </>
  );
}

// Les cinq plus gros tiers de la période, avec leur part du total : montre la dépendance à un client ou un fournisseur.
function Tiercage({ titre, lignes, couleur, quoi }) {
  const donnees = nombres(lignes, ["montant"]);
  return <Sucettes titre={titre} sousTitre={donnees.length ? `${donnees[0].nom} : ${fmtPct(donnees[0].part)} des ${quoi} de la période` : undefined} y="nom" donnees={donnees}
    cle="montant" nom="Montant" couleur={couleur} colonnes={[["nom", "Nom"], ["montant", "Montant"], ["part", "Part", fmtPct]]} vide="Aucune opération rattachée à un tiers" />;
}

function Tiers({ d }) {
  const bloc = (f, titre, page, quoi) => {
    const retards = nombres(f.retards, ["montant"]);
    return (
      <div className="colonne">
        <div className="tuiles serre">
          <Tuile libelle={`${titre} non réglées`} valeur={fmtAr(f.reste)}><a href={`#/${page}`}>Voir les {titre.toLowerCase()}</a></Tuile>
          <Tuile libelle="Dont en retard" valeur={fmtAr(f.en_retard)} ton={Number(f.en_retard) > 0 ? "ko" : "ok"}><small>{f.nombre_tiers_en_retard} {quoi}(s)</small></Tuile>
          <Tuile libelle="Taux de règlement" valeur={fmtPct(f.taux)}><small>Montant réglé sur montant facturé</small></Tuile>
        </div>
        <Colonnes titre={`${titre} par ancienneté du retard`} x="tranche" xTitre="Retard" couleurs={C.anciennete}
          donnees={Number(f.reste) > 0 ? nombres(f.anciennete, ["montant"]) : []} series={[{ cle: "montant", nom: "Reste à régler", couleur: C.entree }]} vide={`Aucune ${titre.toLowerCase().slice(0, -1)} à régler`} />
        <Barres titre={`${titre} : plus gros retards`} y="tiers" yTitre="Nom" etiquettes donnees={retards} vide="Aucun retard"
          series={[{ cle: "montant", nom: "En retard", couleur: C.anciennete[2] }]} colonnes={[["tiers", "Nom"], ["montant", "En retard"], ["jours", "Jours", (j) => `${j} j`]]} />
      </div>
    );
  };
  return <div className="grille g-2">{bloc(d.creances, "Créances", "factures", "client")}{bloc(d.dettes, "Dettes", "factures-achats", "fournisseur")}</div>;
}

function Budgets({ d }) {
  const lignes = nombres(d.budgets, ["budget", "reel", "engage"]);
  if (!lignes.length) return <Carte plat><Vide icone="budgets" titre="Aucun budget en cours" texte="Créez un budget par catégorie de dépense pour suivre sa consommation." action={<a className="btn btn-primaire" href="#/budgets">Aller aux budgets</a>} /></Carte>;
  return (
    <div className="grille g-2">
      <Carte titre="Consommation des budgets" sousTitre="Plein : dépensé. Clair : engagé (à venir). Trait : part de la période écoulée.">
        {lignes.map((b, i) => (
          <div key={i} className="jauge-ligne">
            <div><b>{b.libelle}</b><span className={b.etat === "DEPASSE" ? "texte-ko" : ""}><b>{fmtPct(b.taux)}</b> <span className="texte-doux">de {fmtAr(b.budget)}</span></span></div>
            <div className="jauge" role="img" aria-label={`${b.libelle} : ${fmtPct(b.taux)} dépensé, ${fmtPct(b.taux_engage)} engagé, ${fmtPct(b.temps_ecoule)} de la période écoulée`}>
              <i className="clair" style={{ width: `${Math.min(100, b.taux_engage)}%`, background: b.etat === "DEPASSE" ? C.negatif : C.sortie }} />
              <i style={{ width: `${Math.min(100, b.taux)}%`, background: b.etat === "DEPASSE" ? C.negatif : C.sortie }} />
              <em style={{ left: `${Math.min(100, b.temps_ecoule)}%` }} title={`${fmtPct(b.temps_ecoule)} de la période écoulée`} />
            </div>
            <small className={b.etat === "DEPASSE" ? "texte-ko" : "texte-doux"}>
              {b.etat === "DEPASSE" ? `Dépassé de ${fmtAr(b.reel - b.budget)}` : b.risque ? `Sera dépassé de ${fmtAr(b.engage - b.budget)} avec les dépenses à venir`
                : b.taux > b.temps_ecoule + 10 ? "Consommé plus vite que le temps ne passe" : `Reste ${fmtAr(b.budget - b.reel)} jusqu'au ${fmtDate(b.fin)}`}
            </small>
          </div>
        ))}
      </Carte>
      <Barres titre="Budget, dépensé et engagé" y="libelle" yTitre="Catégorie" donnees={lignes}
        series={[{ cle: "budget", nom: "Budget", couleur: C.avant }, { cle: "reel", nom: "Dépensé", couleur: C.sortie }, { cle: "engage", nom: "Engagé au total", couleur: C.prudent }]} />
    </div>
  );
}
