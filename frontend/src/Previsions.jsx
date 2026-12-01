import { useState } from "react";
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, qs } from "./api";
import { useAuth } from "./auth.jsx";
import { Alerte, Badge, Carte, Champ, Chargement, Kpi, Modal, Onglets, PageTete, Segment, Vide, useChargement, useUI } from "./ui.jsx";
import { Icone } from "./icones.jsx";
import PrevisionsRecurrentes from "./PrevisionsRecurrentes.jsx";
import RealiserPrevision from "./RealiserPrevision.jsx";
import Doublons from "./Doublons.jsx";
import LocationsAttendues from "./LocationsAttendues.jsx";
import { AucunResultat, Filtres, PERIODES_A_VENIR, Pagination, Th, useListe, useCherche } from "./liste.jsx";
import { aujourdhui, debutMois, finMois, fmtAr, fmtCompact, fmtDate, fmtPct } from "./format.js";

const HORIZONS = [["", "3 mois"], ["182", "6 mois"], ["365", "12 mois"]];
const dans = (jours) => (jours ? new Date(Date.now() + Number(jours) * 864e5).toISOString().slice(0, 10) : "");

export default function Previsions({ cherche, onCherche, allerVers }) {
  const { peut } = useAuth();
  const ui = useUI();
  const [gran, setGran] = useState("mois");
  const [devis, setDevis] = useState(false); // inclure les devis non confirmés dans le solde prévisionnel
  const [onglet, setOnglet] = useState("ensemble");
  const [horizon, setHorizon] = useState("");
  const { donnees: s, chargement, erreur, recharger } = useChargement(() => api(`/previsions/solde${qs({ granularite: gran, inclure_devis: devis ? "true" : "", jusqua: dans(horizon) })}`), [gran, devis, horizon]);
  const { donnees: liste, recharger: rechargerListe } = useChargement(() => api("/previsions?statut=PREVU"), []);
  const { donnees: real, recharger: rechargerReal } = useChargement(() => api(`/previsions/realisation${qs({ debut: debutMois(), fin: finMois() })}`), []);
  const { donnees: cats } = useChargement(() => api("/categories"), []);
  const nomCat = (id) => (cats || []).find((c) => c.id_categorie === id)?.libelle_categorie || "";
  const [form, setForm] = useState(null);
  const [err, setErr] = useState("");
  const [aRealiser, setARealiser] = useState(null);
  const [version, setVersion] = useState(0); // relance la recherche des doublons après un changement

  const actualiser = () => { recharger(); rechargerListe(); rechargerReal(); };
  const tout = () => { actualiser(); setVersion((v) => v + 1); };
  const creer = async (e) => {
    e.preventDefault(); setErr("");
    try { await api("/previsions", { method: "POST", body: { ...form, montant: String(form.montant), id_categorie: form.id_categorie ? +form.id_categorie : null } }); ui.succes("Prévision enregistrée"); setForm(null); tout(); }
    catch (ex) { setErr(ex.message); }
  };
  const annuler = async (p) => {
    const ok = await ui.confirmer({ titre: "Annuler cette prévision ?", message: p.libelle, libelleOk: "Annuler la prévision", danger: true });
    if (!ok) return;
    try { await api(`/previsions/${p.id_prevision}/annuler`, { method: "PUT" }); ui.succes("Prévision annulée"); tout(); } catch (ex) { ui.erreur(ex.message); }
  };

  const saisies = useListe(liste, {
    texte: (p) => [p.libelle, nomCat(p.id_categorie), Number(p.montant)],
    filtres: { type: (p, v) => p.type_prevision === v, origine: (p, v) => !!p.id_recurrence === (v === "recurrente") },
    date: (p) => p.date_prevue,
    tris: { date: (p) => p.date_prevue, libelle: (p) => p.libelle, montant: (p) => Number(p.montant) },
    tri: ["date", "asc"],
  });

  useCherche(cherche, (q) => { setOnglet("saisies"); saisies.chercher(q); }, onCherche);
  if (erreur) return <Alerte ton="ko">{erreur}</Alerte>;
  if (chargement && !s) return <Chargement lignes={5} />;
  const periodes = s.periodes.map((p) => ({ ...p, solde: Number(p.solde_previsionnel) }));

  return (
    <>
      <PageTete titre="Prévisions de trésorerie" sousTitre="Solde actuel + encaissements prévus − décaissements prévus."
        actions={peut("gerer") && onglet !== "recurrentes" && <button className="btn btn-primaire" onClick={() => { setErr(""); setForm({ type_prevision: "ENCAISSEMENT", date_prevue: aujourdhui(), montant: "", libelle: "", id_categorie: "" }); }}><Icone nom="plus" />Nouvelle prévision</button>} />
      <div className="sous-onglets">
        <Onglets valeur={onglet} onChange={setOnglet} options={[["ensemble", "Vue d'ensemble"], ["locations", "Locations attendues", s.locations?.lignes.length || 0],
          ["saisies", "Prévisions saisies", (liste || []).length], ["recurrentes", "Récurrentes"]]} />
        {(onglet === "ensemble" || onglet === "locations") && (
          <div className="reglages">
            <span className="texte-doux">Durée</span><Segment valeur={horizon} onChange={setHorizon} options={HORIZONS} />
            <label title="Les devis et projets non confirmés ne sont comptés que si vous cochez cette case"><input type="checkbox" checked={devis} onChange={(e) => setDevis(e.target.checked)} />Inclure les devis</label>
          </div>
        )}
      </div>

      {onglet === "ensemble" && <>
      {s.periodes_a_risque > 0 && <Alerte ton="ko">{s.periodes_a_risque} période(s) à risque : le solde prévisionnel passe sous le seuil minimum ou devient négatif.</Alerte>}
      {peut("saisir") && <Doublons version={version} onChange={actualiser} />}
      <div className="kpis">
        <Kpi libelle="Solde actuel" valeur={fmtAr(s.solde_actuel)} icone="portefeuille" ton="brand" />
        <Kpi libelle="Encaissements prévus" valeur={fmtAr(s.total_encaissements)} icone="flecheHaut" ton="ok" note={`jusqu'au ${fmtDate(s.jusqua)}`} />
        <Kpi libelle="Décaissements prévus" valeur={fmtAr(s.total_decaissements)} icone="flecheBas" ton="ko" />
        <Kpi libelle="Solde prévisionnel" valeur={fmtAr(s.solde_previsionnel)} icone="previsions" ton={s.solde_previsionnel < 0 ? "ko" : "ok"} />
      </div>

      {Number(s.locations?.total) > 0 && <p className="texte-doux" style={{ margin: "0 0 14px" }}>Locations comprises dans les encaissements : <b className="texte-ok">+{fmtAr(s.locations.total)}</b>. <button className="btn btn-lien" onClick={() => setOnglet("locations")}>Voir le détail</button></p>}

      {s.commandes && (s.commandes.nombre > 0 || Number(s.commandes.devis_exclus.encaissements) + Number(s.commandes.devis_exclus.decaissements) > 0) && (
        <p className="texte-doux" style={{ margin: "0 0 14px" }}>
          Commandes intégrées : <b className="texte-ok">+{fmtAr(s.commandes.encaissements)}</b> à encaisser, <b className="texte-ko">−{fmtAr(s.commandes.decaissements)}</b> à décaisser
          {!s.commandes.devis_inclus && (Number(s.commandes.devis_exclus.encaissements) + Number(s.commandes.devis_exclus.decaissements) > 0) &&
            <> · devis non comptés : +{fmtAr(s.commandes.devis_exclus.encaissements)} / −{fmtAr(s.commandes.devis_exclus.decaissements)}</>}.
        </p>
      )}

      <div className="grille g-2-1">
        <Carte titre="Solde prévisionnel par période" sousTitre="La ligne pointillée est la somme des seuils minimums des comptes">
          {periodes.length ? (
            <div style={{ height: 260 }}><ResponsiveContainer>
              <LineChart data={periodes} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#ebebeb" vertical={false} />
                <XAxis dataKey="periode" tickLine={false} axisLine={false} fontSize={12} />
                <YAxis tickFormatter={fmtCompact} tickLine={false} axisLine={false} fontSize={12} width={52} />
                <Tooltip formatter={(v) => fmtAr(v)} />
                <ReferenceLine y={Number(s.seuil_total)} stroke="#b45309" strokeDasharray="5 5" />
                <Line dataKey="solde" name="Solde prévisionnel" stroke="#171717" strokeWidth={2.5} dot={{ r: 3 }} />
              </LineChart>
            </ResponsiveContainer></div>
          ) : <Vide icone="previsions" titre="Aucun flux prévu" texte="Ajoutez des prévisions ou des factures avec échéance." />}
        </Carte>
        <Carte titre="Réalisation du mois" sousTitre="Réel comparé au prévu">
          {real ? [["Recettes", real.recettes], ["Dépenses", real.depenses]].map(([n, l]) => (
            <div key={n} style={{ marginBottom: 14 }}>
              <div className="compte-ligne" style={{ color: "inherit" }}><b>{n}</b><span>{fmtPct(l.taux_realisation)}</span></div>
              <div className="compte-ligne"><span>Prévu {fmtAr(l.prevu)}</span><span>Réel {fmtAr(l.reel)}</span></div>
            </div>
          )) : <Chargement lignes={2} />}
        </Carte>
      </div>

      {periodes.length > 0 && (
        <Carte titre="Détail par période" actions={<Segment valeur={gran} onChange={setGran} options={[["jour", "Jour"], ["semaine", "Semaine"], ["mois", "Mois"]]} />} plat><div className="table-defile"><table className="tableau">
          <thead><tr><th>Période</th><th className="num">Encaissements</th><th className="num">Décaissements</th><th className="num">Solde prévisionnel</th><th>Risque</th></tr></thead>
          <tbody>{s.periodes.map((p) => (
            <tr key={p.periode}><td>{p.periode}</td><td className="num texte-ok">{fmtAr(p.encaissements)}</td><td className="num texte-ko">{fmtAr(p.decaissements)}</td><td className="num"><b>{fmtAr(p.solde_previsionnel)}</b></td>
              <td>{p.risque ? <Badge ton="ko">{p.risque === "NEGATIF" ? "Solde négatif" : "Sous le seuil"}</Badge> : <Badge ton="ok">Aucun</Badge>}</td></tr>
          ))}</tbody>
        </table></div></Carte>
      )}

      </>}

      {onglet === "locations" && <LocationsAttendues donnees={s.locations} jusqua={s.jusqua} allerVers={allerVers} />}

      {onglet === "saisies" && <Carte plat>
        {(liste || []).length > 0 && <Filtres liste={saisies} recherche="Libellé, catégorie, montant" periode={{ libelle: "Date prévue", choix: PERIODES_A_VENIR }} champs={[
          { nom: "type", libelle: "Type", options: [["ENCAISSEMENT", "Encaissements"], ["DECAISSEMENT", "Décaissements"]] },
          { nom: "origine", libelle: "Origine", tous: "Toutes", options: [["manuelle", "Saisies une fois"], ["recurrente", "Récurrentes"]] },
        ]} />}
        {(liste || []).length && !saisies.nombre ? <AucunResultat liste={saisies} /> : (liste || []).length ? <div className="table-defile"><table className="tableau">
          <thead><tr><Th liste={saisies} col="date">Date prévue</Th><th>Type</th><Th liste={saisies} col="libelle">Libellé</Th><Th liste={saisies} col="montant" num>Montant</Th><th /></tr></thead>
          <tbody>{saisies.visibles.map((p) => (
            <tr key={p.id_prevision}><td>{fmtDate(p.date_prevue)}</td><td><Badge ton={p.type_prevision === "ENCAISSEMENT" ? "ok" : "ko"}>{p.type_prevision === "ENCAISSEMENT" ? "Encaissement" : "Décaissement"}</Badge></td><td>{p.libelle}{p.id_recurrence && <> <Badge ton="info">Récurrente</Badge></>}{p.id_categorie && <span className="sous">{nomCat(p.id_categorie)}</span>}{p.reservee_par && <span className="sous"><Badge ton="attente">Paiement saisi, en attente de validation</Badge> {p.reservee_par}</span>}</td><td className="num">{fmtAr(p.montant)}</td>
              <td className="actions">
                {peut("saisir") && !p.reservee_par && <button className="btn btn-lien btn-sm" onClick={() => setARealiser(p)}>Réaliser</button>}
                {peut("gerer") && !p.reservee_par && <button className="btn btn-lien ko btn-sm" onClick={() => annuler(p)}>Annuler</button>}
              </td></tr>
          ))}</tbody>
        </table></div> : <Vide icone="previsions" titre="Aucune prévision en attente" />}
        <Pagination liste={saisies} />
      </Carte>}

      {onglet === "recurrentes" && <PrevisionsRecurrentes onChange={tout} />}

      {aRealiser && <RealiserPrevision prevision={aRealiser} onClose={() => setARealiser(null)} onFait={() => { setARealiser(null); tout(); }} />}

      {form && (
        <Modal titre="Nouvelle prévision" taille="sm" onClose={() => setForm(null)} onSubmit={creer} err={err}>
          <div className="full"><Segment valeur={form.type_prevision} onChange={(v) => setForm({ ...form, type_prevision: v, id_categorie: "" })} options={[["ENCAISSEMENT", "Encaissement attendu"], ["DECAISSEMENT", "Décaissement prévu"]]} /></div>
          <Champ label="Date prévue"><input type="date" value={form.date_prevue} onChange={(e) => setForm({ ...form, date_prevue: e.target.value })} required /></Champ>
          <Champ label="Montant (Ar)"><input type="number" min="0.01" step="0.01" value={form.montant} onChange={(e) => setForm({ ...form, montant: e.target.value })} required /></Champ>
          <Champ label="Libellé" full><input value={form.libelle} onChange={(e) => setForm({ ...form, libelle: e.target.value })} required maxLength={255} autoFocus /></Champ>
          <Champ label="Catégorie (facultative)" aide="Relie la prévision au budget de cette catégorie" full>
            <select value={form.id_categorie} onChange={(e) => setForm({ ...form, id_categorie: e.target.value })}><option value="">Aucune</option>
              {(cats || []).filter((c) => c.actif && !c.reservee_reglement && c.nature === (form.type_prevision === "ENCAISSEMENT" ? "RECETTE" : "DEPENSE")).map((c) => <option key={c.id_categorie} value={c.id_categorie}>{c.libelle_categorie}</option>)}</select>
          </Champ>
        </Modal>
      )}
    </>
  );
}
