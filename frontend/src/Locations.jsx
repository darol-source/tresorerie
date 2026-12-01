import { useEffect, useRef, useState } from "react";
import { api, qs } from "./api";
import { useAuth } from "./auth.jsx";
import { Alerte, Badge, Carte, Champ, Chargement, Kpi, MenuActions, Modal, PageTete, Segment, Vide, useChargement, useUI } from "./ui.jsx";
import { Icone } from "./icones.jsx";
import { aujourdhui, fmtAr, fmtDate } from "./format.js";
import { champReference } from "./libelles.js";
import ModeEtCompte from "./ModeEtCompte.jsx";
import FactureDepuisBon from "./FactureDepuisBon.jsx";
import DocumentJoint from "./DocumentJoint.jsx";
import { TAILLE_MAX, joindreBon } from "./ImportBon.jsx";
import { AucunResultat, Filtres, PERIODES_A_VENIR, Pagination, Th, useListe, useOptions, useCherche } from "./liste.jsx";

const TYPES_CONTRAT = "application/pdf,image/jpeg,image/png,.pdf,.jpg,.jpeg,.png";
const vide = () => ({ type_commande: "BON_COMMANDE", numero_document: "", tiers: "", description: "", date_commande: aujourdhui(), date_debut: aujourdhui(), date_fin: "",
  mode: "UNE_FOIS", montant: "", date_paiement_prevue: aujourdhui(), loyer: "", nb: 12, premiere: aujourdhui(), fichier: null });

// État affiché d'un contrat, à partir du contrat et de sa créance éventuelle.
export function etatContrat(c, recu) {
  if (c.statut === "ANNULEE") return ["Annulé", "ko"];
  if (c.type_commande === "DEVIS") return ["Projet", "attente"];
  if (recu >= Number(c.montant)) return ["Encaissé", "ok"];
  if (Number(c.montant_facture) > 0) return [c.location.mode === "PAR_MOIS" ? "Loyers en cours" : "Créance en cours", "info"];
  return c.recette_enregistree ? ["Recette à valider", "info"] : ["À encaisser", "attente"];
}

// Location : les contrats par lesquels l'entreprise loue des biens à ses clients.
export default function Locations({ ouvrir, onOuvert, cherche, onCherche, allerVers }) {
  const { peut } = useAuth();
  const ui = useUI();
  const { donnees: rows, chargement, erreur, recharger: rechargerContrats } = useChargement(() => api(`/commandes${qs({ sens: "CLIENT", location: "true" })}`), []);
  const { donnees: creances, recharger: rechargerCreances } = useChargement(() => api("/factures?type_facture=CREANCE"), []);
  const { donnees: comptes } = useChargement(() => api("/comptes?actifs_seulement=true"), []);
  const { donnees: modes } = useChargement(() => api("/modes-paiement"), []);
  const recharger = () => { rechargerContrats(); rechargerCreances(); };
  const [clients, setClients] = useState([]);
  const [form, setForm] = useState(null);
  const [enc, setEnc] = useState(null);
  const [fact, setFact] = useState(null);
  const [voir, setVoir] = useState(null);
  const [err, setErr] = useState("");
  const [occupe, setOccupe] = useState(false);
  const aJoindre = useRef(null);
  const champJoindre = useRef(null);
  const nouveau = () => { setErr(""); setForm(vide()); };
  useEffect(() => { if (ouvrir) { nouveau(); onOuvert(); } }, [ouvrir]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { api("/clients").then(setClients).catch((e) => ui.erreur(e.message)); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const creanceDe = (c) => (creances || []).find((f) => f.id_commande === c.id_commande && !f.annulee);
  const recuDe = (c) => Number(c.montant_encaisse) + Number(creanceDe(c)?.montant_paye || 0);
  const echeanceDe = (c) => creanceDe(c)?.date_echeance_courante || (c.location.mode === "PAR_MOIS" ? c.location.date_premiere_echeance : c.date_paiement_prevue);
  const resteDe = (c) => Math.max(Number(c.montant) - recuDe(c), 0);
  const retardDe = (c) => c.statut === "OUVERTE" && c.type_commande === "BON_COMMANDE" && resteDe(c) > 0 && echeanceDe(c) < aujourdhui();
  const sansContrat = (c) => c.statut === "OUVERTE" && c.type_commande === "BON_COMMANDE" && !c.a_document;

  const nomsTiers = useOptions(rows, (c) => [c.tiers_nom, c.tiers_nom]);
  const liste = useListe(rows, {
    texte: (c) => [c.numero_document, c.reference, c.tiers_nom, c.description, Number(c.montant)],
    filtres: {
      etat: (c, v) => (v === "TOUTES" ? true : v === "EN_RETARD" ? retardDe(c) : v === "SANS_CONTRAT" ? sansContrat(c) : v === "ANNULEE" ? c.statut === "ANNULEE" : c.statut === "OUVERTE"),
      mode: (c, v) => c.location.mode === v,
      tiers: (c, v) => c.tiers_nom === v,
    },
    defauts: { etat: "OUVERTE" },
    date: (c) => echeanceDe(c),
    tris: { document: (c) => c.numero_document, tiers: (c) => c.tiers_nom, date: (c) => echeanceDe(c), montant: (c) => Number(c.montant), reste: (c) => resteDe(c) },
    tri: ["date", "asc"],
  });
  useCherche(cherche, (q) => liste.chercher(q, { etat: "TOUTES" }), onCherche);
  const signes = (rows || []).filter((c) => c.statut === "OUVERTE" && c.type_commande === "BON_COMMANDE");
  const aEncaisser = signes.reduce((s, c) => s + resteDe(c), 0);
  const aVenir = signes.filter(sansContrat).length;

  const parMois = form?.mode === "PAR_MOIS";
  const total = parMois ? Number(form.loyer || 0) * Number(form.nb || 0) : 0;
  const maj = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const choisirFichier = (e) => {
    const fichier = e.target.files?.[0] || null;
    if (fichier && fichier.size > TAILLE_MAX) { e.target.value = ""; setErr("Fichier trop volumineux (5 Mo maximum)"); return; }
    setErr(""); setForm((f) => f && { ...f, fichier });
  };
  const creer = async (e) => {
    e.preventDefault(); setErr("");
    if (occupe) return;
    setOccupe(true);
    try {
      const r = await api("/locations", { method: "POST", body: {
        type_commande: form.type_commande, numero_document: form.numero_document.trim(), id_client: +form.tiers, description: form.description.trim(),
        date_commande: form.date_commande, date_debut: form.date_debut, date_fin: form.date_fin, mode: form.mode,
        ...(parMois ? { loyer: String(form.loyer), nb_mensualites: +form.nb, date_premiere_echeance: form.premiere }
          : { montant: String(form.montant), date_paiement_prevue: form.date_paiement_prevue }) } });
      ui.succes(form.type_commande === "DEVIS" ? "Projet de location enregistré" : parMois ? "Contrat enregistré : ses loyers sont dans les créances" : "Contrat de location enregistré");
      if (form.fichier) {
        try { await joindreBon(r.id_commande, form.fichier); }
        catch (ex) { ui.erreur(`Le contrat est enregistré, mais le document n'a pas été joint (${ex.message}). Utilisez « Joindre le contrat » dans le menu de la ligne.`); }
      }
      setForm(null); recharger();
    } catch (ex) { setErr(ex.message); } finally { setOccupe(false); }
  };
  const joindre = async (c, fichier) => {
    try { await joindreBon(c.id_commande, fichier); ui.succes("Contrat joint"); recharger(); } catch (ex) { ui.erreur(ex.message); }
  };
  const confirmer = async (c) => {
    const ok = await ui.confirmer({ titre: "Confirmer ce projet ?", message: `${c.numero_document} — ${c.tiers_nom}. Il deviendra un contrat signé et entrera dans les prévisions${c.location.mode === "PAR_MOIS" ? " ; la créance des loyers sera créée" : ""}.`, libelleOk: "Confirmer" });
    if (!ok) return;
    try { await api(`/commandes/${c.id_commande}/confirmer`, { method: "POST" }); ui.succes("Contrat confirmé"); recharger(); } catch (ex) { ui.erreur(ex.message); }
  };
  const annuler = async (c) => {
    const motif = await ui.saisir({ titre: `Annuler le contrat ${c.numero_document}`, libelle: "Motif", min: 3, libelleOk: "Annuler le contrat", danger: true });
    if (!motif) return;
    try { await api(`/commandes/${c.id_commande}/annuler`, { method: "POST", body: { motif } }); ui.succes("Contrat annulé"); recharger(); } catch (ex) { ui.erreur(ex.message); }
  };
  const encaisser = async (e) => {
    e.preventDefault(); setErr("");
    try {
      await api(`/commandes/${enc.contrat.id_commande}/encaisser`, { method: "POST", body: {
        id_compte: +enc.id_compte, id_mode: +enc.id_mode, id_categorie: null, reference_paiement: (enc.reference_paiement || "").trim() || null, date_mouvement: enc.date_mouvement } });
      ui.succes("Recette enregistrée : elle doit être validée pour solder le contrat"); setEnc(null); recharger();
    } catch (ex) { setErr(ex.message); }
  };
  const majE = (k) => (e) => setEnc({ ...enc, [k]: e.target.value });

  return (
    <>
      <PageTete titre="Contrats de location" sousTitre="Les contrats signés alimentent les prévisions : chaque montant est compté à sa date de paiement."
        actions={peut("saisir") && <button className="btn btn-primaire" onClick={nouveau}><Icone nom="plus" />Nouveau contrat</button>} />

      {erreur && <Alerte ton="ko">{erreur}</Alerte>}

      <div className="kpis">
        <Kpi libelle="Reste à encaisser" valeur={fmtAr(aEncaisser)} icone="flecheHaut" ton="brand" note="Contrats signés" />
        <Kpi libelle="Contrats à joindre" valeur={String(aVenir)} icone="trombone" ton={aVenir ? "ko" : "ok"} note="Aucun encaissement sans le contrat signé" />
      </div>

      <Carte plat>
        <Filtres liste={liste} recherche="N° de contrat, client, bien loué" periode={{ libelle: "Prochain paiement", choix: PERIODES_A_VENIR }} champs={[
          { nom: "etat", libelle: "État", tous: null, options: [["OUVERTE", "Ouverts"], ["EN_RETARD", "En retard"], ["SANS_CONTRAT", "Contrat à joindre"], ["ANNULEE", "Annulés"], ["TOUTES", "Tous"]] },
          { nom: "mode", libelle: "Paiement", options: [["UNE_FOIS", "En une fois"], ["PAR_MOIS", "Par mois"]] },
          { nom: "tiers", libelle: "Client", options: nomsTiers },
        ]} />
        {chargement && !rows ? <div className="carte-corps"><Chargement /></div> : liste.total && !liste.nombre ? <AucunResultat liste={liste} /> : liste.total ? (
          <div className="table-defile"><table className="tableau">
            <thead><tr><Th liste={liste} col="document">Contrat</Th><Th liste={liste} col="tiers">Client</Th><th>Période louée</th><th>Paiement</th><Th liste={liste} col="date">Prochain paiement</Th><Th liste={liste} col="montant" num>Montant</Th><Th liste={liste} col="reste" num>Reste</Th><th>État</th><th /></tr></thead>
            <tbody>{liste.visibles.map((c) => {
              const l = c.location, creance = creanceDe(c), recu = recuDe(c), ouvert = c.statut === "OUVERTE", signe = ouvert && c.type_commande === "BON_COMMANDE";
              const [lib, ton] = etatContrat(c, recu);
              const libre = signe && Number(c.montant_facture) === 0 && !c.recette_enregistree && resteDe(c) > 0;
              return (
                <tr key={c.id_commande}>
                  <td><b>{c.numero_document}</b>{c.a_document && <span className="texte-doux" title="Contrat joint"> <Icone nom="trombone" taille={15} /></span>}<span className="sous">{c.description}</span></td>
                  <td>{c.tiers_nom}</td>
                  <td>{fmtDate(l.date_debut)}<span className="sous">au {fmtDate(l.date_fin)}</span></td>
                  <td>{l.mode === "PAR_MOIS" ? <>Par mois<span className="sous">{l.nb_mensualites} × {fmtAr(Math.floor(Number(c.montant) / l.nb_mensualites))}</span></> : "En une fois"}</td>
                  <td>{ouvert && resteDe(c) > 0 ? fmtDate(echeanceDe(c)) : "—"}</td>
                  <td className="num">{fmtAr(c.montant)}</td>
                  <td className="num"><b>{fmtAr(ouvert ? resteDe(c) : 0)}</b></td>
                  <td><Badge ton={ton}>{lib}</Badge>{retardDe(c) && <> <Badge ton="ko">En retard</Badge></>}{sansContrat(c) && <> <Badge ton="ko">Contrat à joindre</Badge></>}</td>
                  <td className="actions"><MenuActions actions={[
                    c.a_document && { libelle: "Voir le contrat", onClick: () => setVoir(c) },
                    !c.a_document && ouvert && peut("saisir") && { libelle: "Joindre le contrat", onClick: () => { aJoindre.current = c; champJoindre.current.click(); } },
                    ouvert && c.type_commande === "DEVIS" && peut("valider") && { libelle: "Confirmer le projet", onClick: () => confirmer(c) },
                    libre && c.a_document && peut("saisir") && l.mode === "UNE_FOIS" && { libelle: "Encaisser", onClick: () => { setErr(""); setEnc({ contrat: c, id_compte: "", id_mode: "", reference_paiement: "", date_mouvement: aujourdhui() }); } },
                    libre && peut("saisir") && (l.mode === "UNE_FOIS" || peut("gerer")) && { libelle: "Créer la créance", onClick: () => setFact(c) },
                    creance && { libelle: "Voir la créance", onClick: () => allerVers("factures", creance.reference) },
                    ouvert && peut("valider") && { libelle: "Annuler le contrat", danger: true, onClick: () => annuler(c) },
                  ]} /></td>
                </tr>
              );
            })}</tbody>
          </table></div>
        ) : <Vide icone="location" titre="Aucun contrat de location" texte="Enregistrez un contrat pour suivre ses paiements et les voir dans les prévisions." />}
        <Pagination liste={liste} />
      </Carte>

      {form && (
        <Modal titre="Nouveau contrat de location" taille="sm" onClose={() => setForm(null)} onSubmit={creer} err={err} occupe={occupe}>
          <div className="full"><Segment valeur={form.type_commande} onChange={(v) => setForm({ ...form, type_commande: v })} options={[["BON_COMMANDE", "Contrat signé"], ["DEVIS", "Projet"]]} /></div>
          <Champ label="N° du contrat" full><input value={form.numero_document} onChange={maj("numero_document")} maxLength={60} required /></Champ>
          <Champ label="Client" aide={peut("gerer") ? <a href="#/tiers">Créer un client</a> : undefined} full>
            <select value={form.tiers} onChange={maj("tiers")} required><option value="">Choisir…</option>{clients.filter((t) => t.actif).map((t) => <option key={t.id_client} value={t.id_client}>{t.nom_client}</option>)}</select>
          </Champ>
          <Champ label="Ce qui est loué" full><input value={form.description} onChange={maj("description")} maxLength={255} required placeholder="Ex. groupe électrogène 20 kVA" /></Champ>
          <Champ label="Date du contrat" full><input type="date" value={form.date_commande} onChange={maj("date_commande")} required /></Champ>
          <Champ label="Début de la location"><input type="date" value={form.date_debut} onChange={maj("date_debut")} required /></Champ>
          <Champ label="Fin de la location"><input type="date" value={form.date_fin} min={form.date_debut} onChange={maj("date_fin")} required /></Champ>
          {peut("gerer") && <div className="full"><Segment valeur={form.mode} onChange={(v) => setForm({ ...form, mode: v })} options={[["UNE_FOIS", "En une fois"], ["PAR_MOIS", "Loyers par mois"]]} /></div>}
          {parMois ? <>
            <Champ label="Loyer par mois (Ar)"><input type="number" min="0.01" step="0.01" value={form.loyer} onChange={maj("loyer")} required /></Champ>
            <Champ label="Nombre de loyers"><input type="number" min="2" max="60" value={form.nb} onChange={maj("nb")} required /></Champ>
            <Champ label="Premier loyer le" aide={total > 0 ? `Total du contrat : ${fmtAr(total)}. Un loyer chaque mois à partir de cette date.` : "Un loyer chaque mois à partir de cette date"} full><input type="date" value={form.premiere} min={form.date_commande} onChange={maj("premiere")} required /></Champ>
          </> : <>
            <Champ label="Montant total (Ar)"><input type="number" min="0.01" step="0.01" value={form.montant} onChange={maj("montant")} required /></Champ>
            <Champ label="Paiement prévu le"><input type="date" value={form.date_paiement_prevue} min={form.date_commande} onChange={maj("date_paiement_prevue")} required /></Champ>
          </>}
          <Champ label="Contrat signé (PDF, JPG ou PNG)" aide="Aucun encaissement n'est accepté sans ce document. Vous pourrez aussi le joindre plus tard." full>
            <input type="file" accept={TYPES_CONTRAT} onChange={choisirFichier} />
          </Champ>
        </Modal>
      )}

      <input ref={champJoindre} type="file" accept={TYPES_CONTRAT} hidden aria-label="Contrat à joindre"
        onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f && aJoindre.current) joindre(aJoindre.current, f); }} />
      {voir && <DocumentJoint chemin={`/commandes/${voir.id_commande}/document`} numero={voir.numero_document} sousTitre={`${voir.tiers_nom} · ${voir.description}`} onClose={() => setVoir(null)} />}

      {enc && (
        <Modal titre={`Encaisser ${enc.contrat.numero_document}`} sousTitre={`Le client règle ${fmtAr(enc.contrat.reste_a_facturer)} en une seule fois. La recette sera à valider.`}
          taille="sm" onClose={() => setEnc(null)} onSubmit={encaisser} err={err} libelleOk="Enregistrer l'encaissement">
          <ModeEtCompte modes={modes || []} comptes={comptes || []} valeurs={enc} onChange={(changes) => setEnc((x) => ({ ...x, ...changes }))} />
          {(() => {
            const mode = (modes || []).find((m) => String(m.id_mode) === String(enc.id_mode))?.libelle_mode;
            const { label, aide, requis } = champReference(mode, true);
            return <Champ label={label} aide={aide} full><input value={enc.reference_paiement} onChange={majE("reference_paiement")} maxLength={80} required={requis} /></Champ>;
          })()}
          <Champ label="Date de l'encaissement" full><input type="date" value={enc.date_mouvement} onChange={majE("date_mouvement")} required /></Champ>
        </Modal>
      )}

      {fact && <FactureDepuisBon client commande={fact} onClose={() => setFact(null)} onCreee={() => { setFact(null); recharger(); }} />}
    </>
  );
}
