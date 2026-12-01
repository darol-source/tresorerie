import { useEffect, useState } from "react";
import { api, qs, telecharger } from "./api";
import { useAuth } from "./auth.jsx";
import { Alerte, Badge, Carte, Champ, Chargement, Kpi, MenuActions, Modal, PageTete, Vide, useChargement, useUI } from "./ui.jsx";
import { Icone } from "./icones.jsx";
import { aujourdhui, fmtAr, fmtDate, fmtPct } from "./format.js";
import { STATUT_FACTURE, champReference } from "./libelles.js";
import ModeEtCompte from "./ModeEtCompte.jsx";
import FactureDepuisBon from "./FactureDepuisBon.jsx";
import ModalFactureReelle, { ChampsReelle, joindreApresCreation } from "./FactureReelle.jsx";
import DocumentJoint from "./DocumentJoint.jsx";
import { AucunResultat, Filtres, PERIODES_A_VENIR, Pagination, Th, useListe, useOptions, useCherche } from "./liste.jsx";

export default function Factures({ cote, ouvrir, onOuvert, cherche, onCherche }) {
  const { peut } = useAuth();
  const ui = useUI();
  const type = cote === "achats" ? "DETTE" : "CREANCE";
  const { donnees: rows, chargement, erreur, recharger } = useChargement(() => api(`/factures${qs({ type_facture: type })}`), [type]);
  const { donnees: syn, recharger: rechargerSyn } = useChargement(() => api("/factures/synthese"), []);
  const [ref, setRef] = useState({ tiers: [], comptes: [], modes: [], categories: [] });
  const [nouvelle, setNouvelle] = useState(null);
  const [ajout, setAjout] = useState(null);
  const [paiement, setPaiement] = useState(null);
  const [depuisBon, setDepuisBon] = useState(false);
  const [plan, setPlan] = useState(null); // échéancier affiché d'une facture payable par mois
  const [err, setErr] = useState("");
  const [reelle, setReelle] = useState(null);  // facture dont on saisit la facture réelle
  const [voir, setVoir] = useState(null);      // facture dont on consulte le document
  const [envoi, setEnvoi] = useState(false);
  const nouvelleDette = () => { setErr(""); setAjout(null); setNouvelle({ tiers: "", date_facture: aujourdhui(), date_echeance: aujourdhui(), montant: "", description: "", id_categorie: "", numero_reel: "", fichier: null }); };
  useEffect(() => { if (ouvrir) { nouvelleDette(); onOuvert(); } }, [ouvrir]); // eslint-disable-line react-hooks/exhaustive-deps

  const creance = type === "CREANCE";
  const echeance = (f) => f.date_echeance_courante || f.date_echeance;
  const nomsTiers = useOptions(rows, (f) => [f.tiers_nom, f.tiers_nom]);
  const liste = useListe(rows, {
    texte: (f) => [f.reference, f.numero_reel, f.tiers_nom, f.description, f.categorie_libelle, Number(f.montant), Number(f.reste)],
    filtres: {
      statut: (f, v) => (v === "A_REGLER" ? !f.annulee && Number(f.reste) > 0 : v === "EN_RETARD" ? !!f.en_retard : f.statut_paiement === v),
      tiers: (f, v) => f.tiers_nom === v,
      reelle: (f, v) => !f.annulee && (v === "A_RENSEIGNER" ? !f.numero_reel : v === "SANS_DOCUMENT" ? !f.a_document : !!f.numero_reel),
    },
    date: echeance,
    tris: { reference: (f) => f.numero_reel || f.reference, tiers: (f) => f.tiers_nom, echeance, montant: (f) => Number(f.montant), paye: (f) => Number(f.montant_paye), reste: (f) => Number(f.reste) },
    tri: ["echeance", "asc"],
  });
  useCherche(cherche, (q) => liste.chercher(q), onCherche);
  const cleTiers = creance ? "id_client" : "id_fournisseur";
  const nomTiers = creance ? "nom_client" : "nom_fournisseur";

  useEffect(() => { api(creance ? "/clients" : "/fournisseurs").then((tiers) => setRef((x) => ({ ...x, tiers }))).catch((e) => ui.erreur(e.message)); }, [type]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    Promise.all([api("/comptes?actifs_seulement=true"), api("/modes-paiement"), api("/categories")])
      .then(([comptes, modes, categories]) => setRef((x) => ({ ...x, comptes, modes, categories }))).catch((e) => ui.erreur(e.message));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const tout = () => { recharger(); rechargerSyn(); };
  const bloc = syn && (creance ? syn.creances : syn.dettes);

  const creerTiers = async () => {
    if (!ajout?.trim()) return;
    try {
      const t = await api(creance ? "/clients" : "/fournisseurs", { method: "POST", body: { [nomTiers]: ajout.trim() } });
      setRef((x) => ({ ...x, tiers: [...x.tiers, t] }));
      setNouvelle((n) => ({ ...n, tiers: String(t[cleTiers]) })); setAjout(null);
      ui.succes(`${creance ? "Client" : "Fournisseur"} créé`);
    } catch (ex) { setErr(ex.message); }
  };

  const creer = async (e) => {
    e.preventDefault(); setErr("");
    if (envoi) return;
    setEnvoi(true);
    try {
      const creee = await api("/factures", { method: "POST", body: { numero_reel: nouvelle.numero_reel.trim() || null, type_facture: type, date_facture: nouvelle.date_facture, date_echeance: nouvelle.date_echeance, montant: String(nouvelle.montant), description: nouvelle.description || null, id_categorie: nouvelle.id_categorie ? +nouvelle.id_categorie : null, [cleTiers]: +nouvelle.tiers } });
      ui.succes("Facture enregistrée");
      await joindreApresCreation(creee, nouvelle.fichier, ui);
      setNouvelle(null); tout();
    } catch (ex) { setErr(ex.message); } finally { setEnvoi(false); }
  };

  const payer = async (e) => {
    e.preventDefault(); setErr("");
    try {
      await api(`/factures/${paiement.id}/paiements`, { method: "POST", body: { date_mouvement: paiement.date_mouvement, montant: String(paiement.montant), id_compte: +paiement.id_compte, id_mode: +paiement.id_mode, id_categorie: +paiement.id_categorie, reference_paiement: (paiement.reference_paiement || "").trim() || null } });
      ui.succes("Paiement enregistré en attente de validation"); setPaiement(null); tout();
    } catch (ex) { setErr(ex.message); }
  };

  const rappeler = async (f) => {
    const ok = await ui.confirmer({ titre: "Envoyer un rappel par e-mail ?", message: `Un rappel sera envoyé à ${f.tiers_nom} pour la facture ${f.reference}.`, libelleOk: "Envoyer" });
    if (!ok) return;
    try { const r = await api(`/rappels/facture/${f.id_facture}`, { method: "POST" }); ui.succes(`Rappel envoyé à ${r.envoye_a}`); } catch (ex) { ui.erreur(ex.message); }
  };

  const annuler = async (f) => {
    const motif = await ui.saisir({ titre: `Annuler la facture ${f.reference}`, libelle: "Motif", min: 3, libelleOk: "Annuler la facture", danger: true });
    if (!motif) return;
    try { await api(`/factures/${f.id_facture}/annuler`, { method: "POST", body: { motif } }); ui.succes("Facture annulée"); tout(); } catch (ex) { ui.erreur(ex.message); }
  };

  const maj = (k) => (e) => setNouvelle({ ...nouvelle, [k]: e.target.value });
  const majP = (k) => (e) => setPaiement({ ...paiement, [k]: e.target.value });

  return (
    <>
      <PageTete titre={creance ? "Créances clients" : "Dettes fournisseurs"} sousTitre="Une facture impayée est une créance ou une dette, pas une recette ni une dépense."
        actions={<>
          <div className="groupe-btn" title="L'export contient toutes les factures de cet écran, sans les filtres">{["xlsx", "pdf"].map((x) => <button key={x} className="btn btn-secondaire btn-sm" onClick={() => telecharger(`/rapports/factures/export${qs({ type_facture: type, format: x })}`, `factures.${x}`).catch((e) => ui.erreur(e.message))}>{x.toUpperCase()}</button>)}</div>
          {peut("saisir") && (creance
          ? <button className="btn btn-primaire" onClick={() => setDepuisBon(true)}><Icone nom="plus" />Créer depuis un bon de commande</button>
          : <><button className="btn btn-secondaire" onClick={() => setDepuisBon(true)}>Achat : depuis un bon de commande</button>{" "}
            <button className="btn btn-primaire" onClick={nouvelleDette}><Icone nom="plus" />Nouvelle dette</button></>)}
        </>} />

      {erreur && <Alerte ton="ko">{erreur}</Alerte>}

      {bloc && (
        <div className="kpis">
          <Kpi libelle="Total facturé" valeur={fmtAr(bloc.total_facture)} icone="factures" />
          <Kpi libelle={creance ? "Total encaissé" : "Total payé"} valeur={fmtAr(bloc.total_paye)} icone="check" ton="ok" />
          <Kpi libelle={creance ? "Reste à recevoir" : "Reste à payer"} valeur={fmtAr(bloc.reste)} icone="portefeuille" ton="brand" note={`${creance ? "Recouvrement" : "Règlement"} : ${fmtPct(bloc.taux)}`} />
          <Kpi libelle="En retard" valeur={bloc.nombre_en_retard} icone="alerte" ton={bloc.nombre_en_retard ? "ko" : "ok"} note={fmtAr(bloc.montant_en_retard)} />
        </div>
      )}

      <Carte plat>
        <Filtres liste={liste} recherche="N° de facture, tiers, montant" periode={{ libelle: "Échéance", choix: PERIODES_A_VENIR }} champs={[
          { nom: "statut", libelle: "Statut", options: [["A_REGLER", "Reste à régler"], ["EN_RETARD", "En retard"], ...Object.entries(STATUT_FACTURE).map(([k, [l]]) => [k, l])] },
          { nom: "tiers", libelle: creance ? "Client" : "Fournisseur", options: nomsTiers },
          { nom: "reelle", libelle: "Facture réelle", options: [["A_RENSEIGNER", "Numéro à renseigner"], ["RENSEIGNEE", "Numéro renseigné"], ["SANS_DOCUMENT", "Sans document"]] },
        ]} />
        {syn && <div className="carte-corps texte-doux">Position nette créances − dettes : <b className={syn.position_nette >= 0 ? "texte-ok" : "texte-ko"}>{fmtAr(syn.position_nette)}</b></div>}
        {chargement && !rows ? <div className="carte-corps"><Chargement /></div> : liste.total && !liste.nombre ? <AucunResultat liste={liste} /> : liste.total ? (
          <div className="table-defile"><table className="tableau">
            <thead><tr><Th liste={liste} col="reference">Facture</Th><Th liste={liste} col="tiers">{creance ? "Client" : "Fournisseur"}</Th><Th liste={liste} col="echeance">Échéance</Th><Th liste={liste} col="montant" num>Montant</Th><Th liste={liste} col="paye" num>Réglé</Th><Th liste={liste} col="reste" num>Reste</Th><th>Statut</th><th /></tr></thead>
            <tbody>{liste.visibles.map((f) => {
              const [lib, ton] = STATUT_FACTURE[f.statut_paiement];
              const ouverte = f.reste > 0 && !f.annulee;
              return (
                <tr key={f.id_facture}>
                  <td><b>{f.numero_reel || f.reference}</b>{f.a_document && <span className="texte-doux" title="Document joint"> <Icone nom="trombone" taille={15} /></span>}
                    <span className="sous">{f.numero_reel ? `${f.reference} · ` : ""}{fmtDate(f.date_facture)}</span>
                    {!f.numero_reel && !f.annulee && <span className="sous">Facture à renseigner</span>}</td><td>{f.tiers_nom}{f.categorie_libelle && <span className="sous">{f.categorie_libelle}</span>}{f.mode_reglement === "PAR_MOIS" && <span className="sous">Par mois · {f.echeances.length} mensualités</span>}</td>
                  <td>{fmtDate(f.date_echeance_courante || f.date_echeance)}{f.mode_reglement === "PAR_MOIS" && Number(f.reste) > 0 && <span className="sous">{fmtAr(f.montant_echeance_courante)} à régler</span>}{f.en_retard && <span className="sous texte-ko">{f.jours_retard} jour(s) de retard</span>}</td>
                  <td className="num">{fmtAr(f.montant)}</td><td className="num">{fmtAr(f.montant_paye)}</td><td className="num"><b>{fmtAr(f.reste)}</b></td>
                  <td><Badge ton={ton}>{lib}</Badge></td>
                  <td className="actions"><MenuActions actions={[
                    f.mode_reglement === "PAR_MOIS" && { libelle: "Échéancier", onClick: () => setPlan(f) },
                    f.a_document && { libelle: "Voir la facture", onClick: () => setVoir(f) },
                    !f.annulee && peut("saisir") && { libelle: "Renseigner la facture réelle", onClick: () => setReelle(f) },
                    ouverte && peut("saisir") && { libelle: creance ? "Encaisser" : "Payer", onClick: () => { setErr(""); setPaiement({ id: f.id_facture, id_commande: f.id_commande, location: !!f.location, reference: f.reference, tiers: f.tiers_nom, reste: f.reste, date_mouvement: aujourdhui(), montant: f.mode_reglement === "PAR_MOIS" ? f.montant_echeance_courante : f.reste, id_compte: "", id_mode: "", id_categorie: f.id_categorie ? String(f.id_categorie) : f.location ? String(ref.categories.find((c) => c.locative && c.actif)?.id_categorie || "") : "", reference_paiement: "" }); } },
                    ouverte && creance && peut("saisir") && { libelle: "Envoyer un rappel", onClick: () => rappeler(f) },
                    !f.annulee && Number(f.montant_paye) === 0 && peut("valider") && { libelle: "Annuler la facture", danger: true, onClick: () => annuler(f) },
                  ]} /></td>
                </tr>
              );
            })}</tbody>
          </table></div>
        ) : <Vide icone="factures" titre={creance ? "Aucune créance" : "Aucune dette"} texte="Enregistrez une facture à crédit pour suivre son règlement." />}
        <Pagination liste={liste} />
      </Carte>

      {nouvelle && (
        <Modal titre={creance ? "Nouvelle créance client" : "Nouvelle dette fournisseur"} onClose={() => setNouvelle(null)} onSubmit={creer} err={err} occupe={envoi}>
          <Champ label={creance ? "Client" : "Fournisseur"} full>
            <select value={nouvelle.tiers} onChange={maj("tiers")} required><option value="">{ref.tiers.some((t) => t.actif) ? "Choisir…" : "Aucun enregistré"}</option>
              {ref.tiers.filter((t) => t.actif).map((t) => <option key={t[cleTiers]} value={t[cleTiers]}>{t[nomTiers]}</option>)}</select>
          </Champ>
          {peut("gerer") && (
            <div className="full">
              {ajout === null ? <button type="button" className="btn btn-lien btn-sm" onClick={() => setAjout("")}><Icone nom="plus" taille={15} />Nouveau {creance ? "client" : "fournisseur"}</button> : (
                <div style={{ display: "flex", gap: 8 }}>
                  <input autoFocus style={{ flex: 1 }} placeholder="Nom" value={ajout} onChange={(e) => setAjout(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); creerTiers(); } }} />
                  <button type="button" className="btn btn-primaire btn-sm" onClick={creerTiers}>Créer</button>
                  <button type="button" className="btn btn-secondaire btn-sm" onClick={() => setAjout(null)}>Annuler</button>
                </div>)}
            </div>)}
          {!creance && <>
            <Champ label="Catégorie de la dette" aide="Hors achat : un achat (matériel…) se crée depuis un bon de commande fournisseur" full>
              <select value={nouvelle.id_categorie} onChange={maj("id_categorie")} required><option value="">Choisir…</option>
                {ref.categories.filter((c) => c.actif && c.nature === "DEPENSE" && !c.exige_bon_commande).map((c) => <option key={c.id_categorie} value={c.id_categorie}>{c.libelle_categorie}</option>)}</select>
            </Champ></>}
          <Champ label="Date de la facture"><input type="date" value={nouvelle.date_facture} onChange={maj("date_facture")} required /></Champ>
          <Champ label="Date d'échéance"><input type="date" value={nouvelle.date_echeance} min={nouvelle.date_facture} onChange={maj("date_echeance")} required /></Champ>
          <Champ label="Montant (Ar)"><input type="number" min="0.01" step="0.01" value={nouvelle.montant} onChange={maj("montant")} required /></Champ>
          <Champ label="Description (facultative)"><input value={nouvelle.description} onChange={maj("description")} maxLength={255} /></Champ>
          <ChampsReelle numero={nouvelle.numero_reel} onNumero={(v) => setNouvelle((n) => n && { ...n, numero_reel: v })} onFichier={(v) => setNouvelle((n) => n && { ...n, fichier: v })} />
        </Modal>
      )}

      {reelle && <ModalFactureReelle facture={reelle} onClose={() => { setReelle(null); tout(); }} onEnregistre={() => { setReelle(null); tout(); }} />}
      {voir && <DocumentJoint chemin={`/factures/${voir.id_facture}/document`} numero={voir.numero_reel || voir.reference}
        sousTitre={`${voir.tiers_nom} · ${fmtAr(voir.montant)}`} onClose={() => setVoir(null)} />}

      {depuisBon && <FactureDepuisBon client={creance} onClose={() => setDepuisBon(false)} onCreee={() => { setDepuisBon(false); tout(); }} />}

      {plan && (
        <Modal titre={`Échéancier ${plan.reference}`} sousTitre={`${plan.tiers_nom} · ${fmtAr(plan.montant)}. Les paiements couvrent d'abord la mensualité la plus ancienne.`} taille="md"
          onClose={() => setPlan(null)} onSubmit={(e) => { e.preventDefault(); setPlan(null); }} libelleOk="Fermer">
          <div className="full table-defile"><table className="tableau">
            <thead><tr><th>N°</th><th>Échéance</th><th className="num">Montant</th><th className="num">Payé</th><th className="num">Reste</th><th>État</th></tr></thead>
            <tbody>{plan.echeances.map((e) => (
              <tr key={e.numero}>
                <td>{e.numero}</td><td>{fmtDate(e.date_echeance)}</td><td className="num">{fmtAr(e.montant)}</td><td className="num">{fmtAr(e.paye)}</td><td className="num">{fmtAr(e.reste)}</td>
                <td>{Number(e.reste) <= 0 ? <Badge ton="ok">Soldée</Badge> : e.en_retard ? <Badge ton="ko">{e.jours_retard} j de retard</Badge> : Number(e.paye) > 0 ? <Badge ton="info">Partielle</Badge> : <Badge ton="attente">À venir</Badge>}</td>
              </tr>))}</tbody>
          </table></div>
        </Modal>
      )}

      {paiement && (
        <Modal titre={creance ? "Enregistrer un encaissement" : "Enregistrer un paiement"} sousTitre={`${paiement.reference} · ${paiement.tiers} · reste ${fmtAr(paiement.reste)}`} onClose={() => setPaiement(null)} onSubmit={payer} err={err} libelleOk="Enregistrer">
          <Champ label="Date"><input type="date" value={paiement.date_mouvement} onChange={majP("date_mouvement")} required /></Champ>
          <Champ label="Montant (Ar)" aide="Un paiement partiel est possible"><input type="number" min="0.01" step="0.01" max={paiement.reste} value={paiement.montant} onChange={majP("montant")} required /></Champ>
          <ModeEtCompte modes={ref.modes} comptes={ref.comptes} valeurs={paiement} onChange={(changes) => setPaiement((x) => ({ ...x, ...changes }))} />
          {(() => {
            const mode = ref.modes.find((m) => String(m.id_mode) === String(paiement.id_mode))?.libelle_mode;
            const { label, aide, requis } = champReference(mode, creance);
            return <Champ label={label} aide={aide} full><input value={paiement.reference_paiement} onChange={majP("reference_paiement")} maxLength={80} required={requis} /></Champ>;
          })()}
          <Champ label="Catégorie" full><select value={paiement.id_categorie} onChange={majP("id_categorie")} required><option value="">Choisir…</option>{ref.categories.filter((c) => c.nature === (creance ? "RECETTE" : "DEPENSE") && c.actif && (paiement.location ? c.locative || c.reservee_reglement : !c.locative && (!c.exige_bon_commande || paiement.id_commande))).map((c) => <option key={c.id_categorie} value={c.id_categorie}>{c.libelle_categorie}</option>)}</select></Champ>
          <div className="full"><div className="bandeau info" style={{ marginBottom: 0 }}><Icone nom="info" />Le paiement est créé en attente : le reste n'est réduit qu'après sa validation.</div></div>
        </Modal>
      )}
    </>
  );
}
