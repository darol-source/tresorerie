import { useEffect, useRef, useState } from "react";
import { api, qs } from "./api";
import { useAuth } from "./auth.jsx";
import { Alerte, Badge, Carte, Champ, Chargement, Kpi, MenuActions, Modal, PageTete, Segment, Vide, useChargement, useUI } from "./ui.jsx";
import { Icone } from "./icones.jsx";
import { aujourdhui, fmtAr, fmtDate } from "./format.js";
import { STATUT_COMMANDE, champReference } from "./libelles.js";
import ModeEtCompte from "./ModeEtCompte.jsx";
import FactureDepuisBon from "./FactureDepuisBon.jsx";
import { ApercuPdf, ChoixDocument, ResultatLecture, TAILLE_MAX, champsLus, joindreBon, lireBon, provenance } from "./ImportBon.jsx";
import DocumentJoint from "./DocumentJoint.jsx";
import { AucunResultat, Filtres, PERIODES_A_VENIR, Pagination, Th, useListe, useOptions, useCherche } from "./liste.jsx";

const vide = (sens) => ({ type_commande: "BON_COMMANDE", sens, numero_document: "", date_commande: aujourdhui(), date_paiement_prevue: aujourdhui(), montant: "", description: "", tiers: "", id_categorie: "" });

// Devis et bons de commande : leur part non encore facturée alimente automatiquement les prévisions de trésorerie.
export default function Commandes({ cote, ouvrir, onOuvert, cherche, onCherche }) {
  const { peut } = useAuth();
  const ui = useUI();
  const sens = cote === "achats" ? "FOURNISSEUR" : "CLIENT";
  const { donnees: rows, chargement, erreur, recharger } = useChargement(() => api(`/commandes${qs({ sens })}`), [sens]);
  const { donnees: cats } = useChargement(() => api("/categories"), []);
  // catégories qui exigent un bon de commande : achats (bon fournisseur) ou ventes (bon client). S'il n'y en a qu'une, elle est choisie d'office
  const categoriesBon = (cats || []).filter((c) => c.actif && !c.reservee_reglement && c.exige_bon_commande && !c.locative && c.nature === (sens === "CLIENT" ? "RECETTE" : "DEPENSE"));
  const { donnees: comptes } = useChargement(() => api("/comptes?actifs_seulement=true"), []);
  const { donnees: modes } = useChargement(() => api("/modes-paiement"), []);
  const [enc, setEnc] = useState(null); // règlement d'un bon de commande en une seule fois
  const [tiers, setTiers] = useState([]);
  const [form, setForm] = useState(null);
  const [fact, setFact] = useState(null);
  const [err, setErr] = useState("");
  const [lecture, setLecture] = useState(false);   // un PDF est en cours de lecture
  const [occupe, setOccupe] = useState(false);     // enregistrement en cours
  const [voir, setVoir] = useState(null);          // commande dont on consulte le document
  const demande = useRef(0);                        // ignore la réponse d'une lecture abandonnée
  const nouveau = () => { demande.current += 1; setLecture(false); setErr(""); setForm(vide(sens)); };
  const fermer = () => { demande.current += 1; setLecture(false); setForm(null); };
  useEffect(() => { if (ouvrir) { nouveau(); onOuvert(); } }, [ouvrir]); // eslint-disable-line react-hooks/exhaustive-deps
  const apercu = form?.apercu;
  useEffect(() => () => { if (apercu) URL.revokeObjectURL(apercu); }, [apercu]);

  const client = sens === "CLIENT";
  const cleTiers = client ? "id_client" : "id_fournisseur";
  const nomTiers = client ? "nom_client" : "nom_fournisseur";
  useEffect(() => { api(client ? "/clients" : "/fournisseurs").then(setTiers).catch((e) => ui.erreur(e.message)); }, [sens]); // eslint-disable-line react-hooks/exhaustive-deps

  const retardDe = (c) => c.statut === "OUVERTE" && c.type_commande === "BON_COMMANDE" && Number(c.reste_a_facturer) > 0 && c.date_paiement_prevue < aujourdhui();
  const nomsTiers = useOptions(rows, (c) => [c.tiers_nom, c.tiers_nom]);
  const liste = useListe(rows, {
    texte: (c) => [c.numero_document, c.reference, c.tiers_nom, c.description, c.categorie_libelle, Number(c.montant)],
    filtres: {
      etat: (c, v) => (v === "TOUTES" ? true : v === "EN_RETARD" ? retardDe(c) : v === "ANNULEE" ? c.statut === "ANNULEE" : c.statut === "OUVERTE"),
      type: (c, v) => c.type_commande === v,
      tiers: (c, v) => c.tiers_nom === v,
    },
    defauts: { etat: "OUVERTE" },
    date: (c) => c.date_paiement_prevue,
    tris: { document: (c) => c.numero_document || c.reference, tiers: (c) => c.tiers_nom, date: (c) => c.date_paiement_prevue, montant: (c) => Number(c.montant), facture: (c) => Number(c.montant_facture), reste: (c) => Number(c.reste_a_facturer) },
    tri: ["date", "asc"],
  });
  useCherche(cherche, (q) => liste.chercher(q, { etat: "TOUTES" }), onCherche);
  const ouvertes = (rows || []).filter((c) => c.statut === "OUVERTE");
  const aFacturer = ouvertes.filter((c) => c.type_commande === "BON_COMMANDE").reduce((s, c) => s + Number(c.reste_a_facturer), 0);
  const devis = ouvertes.filter((c) => c.type_commande === "DEVIS").reduce((s, c) => s + Number(c.reste_a_facturer), 0);

  const importer = async (fichier) => {
    setErr("");
    if (fichier.size > TAILLE_MAX) { setErr("Fichier trop volumineux (5 Mo maximum)"); return; }
    const numero = ++demande.current;
    setLecture(true);
    try {
      const lu = await lireBon(sens, fichier);
      if (numero !== demande.current) return;
      // on repart d'un formulaire vide : aucune valeur d'un document précédent ne doit rester
      setForm((f) => f && { ...vide(sens), id_categorie: f.id_categorie, ...champsLus(lu), fichier, lu, apercu: URL.createObjectURL(fichier) });
    } catch (ex) { if (numero === demande.current) setErr(ex.message); } finally { if (numero === demande.current) setLecture(false); }
  };
  const creerTiers = async () => {
    setErr("");
    try {
      const t = await api(client ? "/clients" : "/fournisseurs", { method: "POST", body: { [nomTiers]: form.lu.tiers_nom } });
      setTiers((x) => [...x, t]);
      setForm((f) => f && { ...f, tiers: String(t[cleTiers]) });
      ui.succes(client ? "Client créé" : "Fournisseur créé");
    } catch (ex) { setErr(ex.message); }
  };
  const joindre = async (c, fichier) => {
    try { await joindreBon(c.id_commande, fichier); ui.succes("Document joint"); recharger(); } catch (ex) { ui.erreur(ex.message); }
  };
  const aJoindre = useRef(null);                    // commande qui attend le document choisi
  const champJoindre = useRef(null);

  const creer = async (e) => {
    e.preventDefault(); setErr("");
    if (lecture || occupe) return;
    setOccupe(true);
    try {
      const r = await api("/commandes", { method: "POST", body: {
        type_commande: form.type_commande, sens, numero_document: form.numero_document.trim() || null,
        date_commande: form.date_commande, date_paiement_prevue: form.date_paiement_prevue, montant: String(form.montant),
        description: form.description.trim() || null, id_categorie: categoriesBon.length === 1 ? categoriesBon[0].id_categorie : +form.id_categorie, [cleTiers]: +form.tiers } });
      ui.succes(form.type_commande === "DEVIS" ? "Devis enregistré" : "Bon de commande enregistré"); if (r?.avertissement) ui.info(r.avertissement);
      if (form.fichier) {
        try { await joindreBon(r.id_commande, form.fichier); }
        catch (ex) { ui.erreur(`La commande est enregistrée, mais le document n'a pas été joint (${ex.message}). Utilisez « Joindre le PDF » dans le menu de la ligne.`); }
      }
      fermer(); recharger();
    } catch (ex) { setErr(ex.message); } finally { setOccupe(false); }
  };
  const confirmer = async (c) => {
    const ok = await ui.confirmer({ titre: "Confirmer ce devis ?", message: `${c.numero_document || c.reference} — ${c.tiers_nom}. Il deviendra un bon de commande et entrera dans les prévisions.`, libelleOk: "Confirmer" });
    if (!ok) return;
    try { const r = await api(`/commandes/${c.id_commande}/confirmer`, { method: "POST" }); ui.succes("Devis confirmé en bon de commande"); if (r?.avertissement) ui.info(r.avertissement); recharger(); } catch (ex) { ui.erreur(ex.message); }
  };
  const annuler = async (c) => {
    const motif = await ui.saisir({ titre: `Annuler ${c.numero_document || c.reference}`, libelle: "Motif", min: 3, libelleOk: "Annuler la commande", danger: true });
    if (!motif) return;
    try { await api(`/commandes/${c.id_commande}/annuler`, { method: "POST", body: { motif } }); ui.succes("Commande annulée"); recharger(); } catch (ex) { ui.erreur(ex.message); }
  };
  const encaisser = async (e) => {
    e.preventDefault(); setErr("");
    try {
      await api(`/commandes/${enc.commande.id_commande}/${client ? "encaisser" : "decaisser"}`, { method: "POST", body: {
        id_compte: +enc.id_compte, id_mode: +enc.id_mode, id_categorie: enc.id_categorie ? +enc.id_categorie : null,
        reference_paiement: (enc.reference_paiement || "").trim() || null, date_mouvement: enc.date_mouvement } });
      ui.succes(client ? "Recette enregistrée : elle doit être validée pour solder le bon de commande" : "Dépense enregistrée : elle doit être validée pour solder le bon de commande"); setEnc(null); recharger();
    } catch (ex) { setErr(ex.message); }
  };
  const majE = (k) => (e) => setEnc({ ...enc, [k]: e.target.value });
  const maj = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  return (
    <>
      <PageTete titre={client ? "Devis et commandes clients" : "Commandes fournisseurs"} sousTitre="Les bons de commande, et les devis si vous le choisissez, alimentent les prévisions : seule la part non encore facturée est comptée."
        actions={peut("saisir") && <button className="btn btn-primaire" onClick={nouveau}><Icone nom="plus" />Nouvelle commande</button>} />

      {erreur && <Alerte ton="ko">{erreur}</Alerte>}

      <div className="kpis">
        <Kpi libelle={client ? "Bons de commande à facturer" : "Bons de commande à régler"} valeur={fmtAr(aFacturer)} icone="factures" ton="brand" note="Compté dans les prévisions" />
        <Kpi libelle="Devis en attente" valeur={fmtAr(devis)} icone="previsions" note="Non compté, sauf si demandé dans les prévisions" />
      </div>

      <p className="texte-doux" style={{ margin: "0 0 14px" }}>{client
        ? "Le client règle son bon de commande en une seule fois (Encaisser) ou le paie par mois grâce à une créance créée depuis le bon (Créer la créance), au plus tard à la date de paiement prévue."
        : "Un achat se règle en une seule fois (Décaisser) ou par une dette créée depuis le bon de commande (Créer la dette), au plus tard à la date de paiement prévue."}</p>

      <Carte plat>
        <Filtres liste={liste} recherche="N° de document, tiers, montant" periode={{ libelle: "Paiement prévu", choix: PERIODES_A_VENIR }} champs={[
          { nom: "etat", libelle: "État", tous: null, options: [["OUVERTE", "Ouvertes"], ["EN_RETARD", "En retard"], ["ANNULEE", "Annulées"], ["TOUTES", "Toutes"]] },
          { nom: "type", libelle: "Type", options: [["BON_COMMANDE", "Bons de commande"], ["DEVIS", "Devis"]] },
          { nom: "tiers", libelle: client ? "Client" : "Fournisseur", options: nomsTiers },
        ]} />
        {chargement && !rows ? <div className="carte-corps"><Chargement /></div> : liste.total && !liste.nombre ? <AucunResultat liste={liste} /> : liste.total ? (
          <div className="table-defile"><table className="tableau">
            <thead><tr><Th liste={liste} col="document">Document</Th><Th liste={liste} col="tiers">{client ? "Client" : "Fournisseur"}</Th><th>Type</th><Th liste={liste} col="date">Paiement prévu</Th><Th liste={liste} col="montant" num>Montant</Th><Th liste={liste} col="facture" num>Facturé</Th><Th liste={liste} col="reste" num>Reste</Th><th>État</th><th /></tr></thead>
            <tbody>{liste.visibles.map((c) => {
              let [lib, ton] = STATUT_COMMANDE[c.statut_facturation] || [c.statut_facturation, "info"];
              const ouverte = c.statut === "OUVERTE";
              if (c.statut_facturation === "A_FACTURER") [lib, ton] = c.recette_enregistree ? [client ? "Recette à valider" : "Paiement à valider", "info"] : ["À régler", "attente"];
              if (!client && c.statut_facturation === "ENCAISSEE") [lib, ton] = ["Payée", "ok"];
              const retard = retardDe(c);
              return (
                <tr key={c.id_commande}>
                  <td><b>{c.numero_document || c.reference}</b>{c.a_document && <span className="texte-doux" title="PDF joint"> <Icone nom="trombone" taille={15} /></span>}<span className="sous">{c.numero_document ? c.reference : fmtDate(c.date_commande)}</span></td>
                  <td>{c.tiers_nom}{c.categorie_libelle && <span className="sous">{c.categorie_libelle}</span>}</td>
                  <td><Badge ton={c.type_commande === "DEVIS" ? "attente" : "brand"}>{c.type_commande === "DEVIS" ? "Devis" : "Bon de commande"}</Badge></td>
                  <td>{fmtDate(c.date_paiement_prevue)}</td>
                  <td className="num">{fmtAr(c.montant)}</td>
                  <td className="num">{fmtAr(c.montant_facture)}</td>
                  <td className="num"><b>{fmtAr(c.reste_a_facturer)}</b></td>
                  <td><Badge ton={ton}>{lib}</Badge>{retard && <> <Badge ton="ko">En retard</Badge></>}</td>
                  <td className="actions"><MenuActions actions={[
                    c.a_document && { libelle: "Voir le document", onClick: () => setVoir(c) },
                    !c.a_document && ouverte && peut("saisir") && { libelle: "Joindre le PDF", onClick: () => { aJoindre.current = c; champJoindre.current.click(); } },
                    ouverte && c.type_commande === "DEVIS" && peut("valider") && { libelle: "Confirmer le devis", onClick: () => confirmer(c) },
                    ouverte && c.type_commande === "BON_COMMANDE" && Number(c.reste_a_facturer) > 0 && peut("saisir") && !c.recette_enregistree && Number(c.montant_facture) === 0 &&
                      { libelle: client ? "Encaisser" : "Décaisser", onClick: () => { setErr(""); setEnc({ commande: c, id_compte: "", id_mode: "", id_categorie: c.id_categorie || "", reference_paiement: "", date_mouvement: aujourdhui() }); } },
                    ouverte && c.type_commande === "BON_COMMANDE" && Number(c.reste_a_facturer) > 0 && peut("saisir") && !c.recette_enregistree && Number(c.montant_facture) === 0 &&
                      { libelle: client ? "Créer la créance" : "Créer la dette", onClick: () => setFact(c) },
                    ouverte && peut("valider") && { libelle: "Annuler la commande", danger: true, onClick: () => annuler(c) },
                  ]} /></td>
                </tr>
              );
            })}</tbody>
          </table></div>
        ) : <Vide icone="factures" titre="Aucune commande" texte="Enregistrez un devis ou un bon de commande pour qu'il apparaisse dans les prévisions." />}
        <Pagination liste={liste} />
      </Carte>

      {form && (
        <Modal titre="Nouvelle commande" taille={form.apercu ? "xl" : "sm"} onClose={fermer} onSubmit={creer} err={err} occupe={lecture || occupe} sansChamps
          libelleOk={form.lu ? "J'ai vérifié, enregistrer" : "Enregistrer"}>
          <div className={form.apercu ? "import-grille" : undefined}>
          <div className="fields">
          <ChoixDocument nom={form.fichier?.name} occupe={lecture} onFichier={importer} onRetirer={() => setForm({ ...form, fichier: null, lu: null, apercu: null })} />
          {form.lu && <ResultatLecture lu={form.lu} />}
          <div className="full"><Segment valeur={form.type_commande} onChange={(v) => setForm({ ...form, type_commande: v })} options={[["BON_COMMANDE", "Bon de commande"], ["DEVIS", "Devis"]]} /></div>
          <Champ label={client ? "Client" : "Fournisseur"} aide={form.lu?.tiers_nom ? `Dans le document : ${form.lu.tiers_nom}` : provenance(form.lu, null)} full>
            <select value={form.tiers} onChange={maj("tiers")} required><option value="">{tiers.some((t) => t.actif) ? "Choisir…" : "Aucun enregistré"}</option>
              {tiers.filter((t) => t.actif).map((t) => <option key={t[cleTiers]} value={t[cleTiers]}>{t[nomTiers]}</option>)}</select>
          </Champ>
          {form.lu?.tiers_nom && !form.tiers && (
            <div className="full">{peut("gerer")
              ? <button type="button" className="btn btn-secondaire btn-sm" onClick={creerTiers}><Icone nom="plus" taille={15} />Créer le {client ? "client" : "fournisseur"} « {form.lu.tiers_nom} »</button>
              : <span className="texte-doux">« {form.lu.tiers_nom} » n'est pas enregistré : demandez au directeur général ou au responsable financier de le créer.</span>}</div>
          )}
          {categoriesBon.length === 1 ? (
            <Champ label="Catégorie" aide={client ? "Un bon de commande client est toujours une vente" : "Un bon de commande fournisseur est toujours un achat"} full><input value={categoriesBon[0].libelle_categorie} readOnly /></Champ>
          ) : (
            <Champ label={client ? "Catégorie de vente" : "Catégorie d'achat"} aide={categoriesBon.length ? undefined : `Aucune catégorie ${client ? "de vente" : "d'achat"} : cochez « Exige un bon de commande » sur votre catégorie ${client ? "Ventes" : "Achats"} (page Catégories)`} full>
              <select value={form.id_categorie} onChange={maj("id_categorie")} required><option value="">Choisir…</option>
                {categoriesBon.map((c) => <option key={c.id_categorie} value={c.id_categorie}>{c.libelle_categorie}</option>)}</select>
            </Champ>
          )}
          <Champ label="N° du document (facultatif)" aide={provenance(form.lu, form.lu?.numero_document)} full><input value={form.numero_document} onChange={maj("numero_document")} maxLength={60} placeholder={form.type_commande === "DEVIS" ? "N° du devis" : "N° du bon de commande"} /></Champ>
          <Champ label="Date de la commande" aide={provenance(form.lu, form.lu?.date_commande)}><input type="date" value={form.date_commande} onChange={maj("date_commande")} required /></Champ>
          <Champ label="Paiement prévu le" aide={provenance(form.lu, form.lu?.date_paiement_prevue, "Date à laquelle l'argent doit entrer ou sortir")}><input type="date" value={form.date_paiement_prevue} min={form.date_commande} onChange={maj("date_paiement_prevue")} required /></Champ>
          <Champ label="Montant (Ar)" aide={provenance(form.lu, form.lu?.montant)} full><input type="number" min="0.01" step="0.01" value={form.montant} onChange={maj("montant")} required /></Champ>
          <Champ label="Description (facultative)" full><input value={form.description} onChange={maj("description")} maxLength={255} /></Champ>
          </div>
          {form.apercu && <ApercuPdf adresse={form.apercu} />}
          </div>
        </Modal>
      )}

      <input ref={champJoindre} type="file" accept="application/pdf,.pdf" hidden aria-label="Document à joindre à la commande"
        onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f && aJoindre.current) joindre(aJoindre.current, f); }} />
      {voir && <DocumentJoint chemin={`/commandes/${voir.id_commande}/document`} numero={voir.numero_document || voir.reference}
        sousTitre={`${voir.tiers_nom} · ${fmtAr(voir.montant)}`} onClose={() => setVoir(null)} />}

      {enc && (
        <Modal titre={`${client ? "Encaisser" : "Décaisser"} ${enc.commande.numero_document || enc.commande.reference}`} sousTitre={`${client ? "Le client règle" : "Vous réglez"} ${fmtAr(enc.commande.reste_a_facturer)} en une seule fois. ${client ? "La recette" : "La dépense"} sera à valider ; le bon de commande sera soldé après validation.`}
          taille="sm" onClose={() => setEnc(null)} onSubmit={encaisser} err={err} libelleOk={client ? "Enregistrer l'encaissement" : "Enregistrer le paiement"}>
          <ModeEtCompte modes={modes || []} comptes={comptes || []} valeurs={enc} onChange={(changes) => setEnc((x) => ({ ...x, ...changes }))} />
          {(() => {
            const mode = (modes || []).find((m) => String(m.id_mode) === String(enc.id_mode))?.libelle_mode;
            const { label, aide, requis } = champReference(mode, client);
            return <Champ label={label} aide={aide} full><input value={enc.reference_paiement} onChange={majE("reference_paiement")} maxLength={80} required={requis} /></Champ>;
          })()}
          {!enc.commande.id_categorie && <Champ label="Catégorie" full><select value={enc.id_categorie} onChange={majE("id_categorie")} required><option value="">Choisir…</option>{(cats || []).filter((x) => x.actif && x.exige_bon_commande && !x.locative && !x.reservee_reglement && x.nature === (client ? "RECETTE" : "DEPENSE")).map((x) => <option key={x.id_categorie} value={x.id_categorie}>{x.libelle_categorie}</option>)}</select></Champ>}
          <Champ label={client ? "Date de l'encaissement" : "Date du paiement"} full><input type="date" value={enc.date_mouvement} onChange={majE("date_mouvement")} required /></Champ>
        </Modal>
      )}

      {fact && <FactureDepuisBon client={client} commande={fact} onClose={() => setFact(null)} onCreee={() => { setFact(null); recharger(); }} />}
    </>
  );
}
