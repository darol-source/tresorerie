import { useEffect, useState } from "react";
import { api, qs } from "./api";
import { useAuth } from "./auth.jsx";
import { Alerte, Badge, Carte, Champ, Chargement, Kpi, Modal, Onglets, PageTete, Segment, Vide, useChargement, useUI } from "./ui.jsx";
import { Icone } from "./icones.jsx";
import { aujourdhui, fmtAr, fmtDate } from "./format.js";
import { STATUT_COMMANDE, champReference } from "./libelles.js";

// Plan de mensualités égales : la dernière absorbe l'arrondi (même calcul que le serveur).
const ajouterMois = (iso, k) => {
  const [y, m, d] = iso.split("-").map(Number);
  const t = y * 12 + (m - 1) + k, an = Math.floor(t / 12), mo = t % 12;
  const dernier = new Date(Date.UTC(an, mo + 1, 0)).getUTCDate();
  return `${an}-${String(mo + 1).padStart(2, "0")}-${String(Math.min(d, dernier)).padStart(2, "0")}`;
};
const planApercu = (montant, nb, premiere) => {
  if (!premiere || !(nb >= 2) || !(Number(montant) > 0)) return null;
  const base = Math.floor((Number(montant) / nb) * 100) / 100;
  return { base, derniere: Math.round((Number(montant) - base * (nb - 1)) * 100) / 100, debut: premiere, fin: ajouterMois(premiere, nb - 1) };
};
const vide = (sens) => ({ type_commande: "BON_COMMANDE", sens, numero_document: "", date_commande: aujourdhui(), date_paiement_prevue: aujourdhui(), montant: "", description: "", tiers: "", id_categorie: "" });

// Devis et bons de commande : leur part non encore facturée alimente automatiquement les prévisions de trésorerie.
export default function Commandes() {
  const { peut } = useAuth();
  const ui = useUI();
  const [sens, setSens] = useState("CLIENT");
  const [toutes, setToutes] = useState(false);
  const { donnees: rows, chargement, erreur, recharger } = useChargement(() => api(`/commandes${qs({ sens, statut: toutes ? "" : "OUVERTE" })}`), [sens, toutes]);
  const { donnees: cats } = useChargement(() => api("/categories"), []);
  // catégories qui exigent un bon de commande : achats (bon fournisseur) ou ventes (bon client). S'il n'y en a qu'une, elle est choisie d'office
  const categoriesBon = (cats || []).filter((c) => c.actif && !c.reservee_reglement && c.exige_bon_commande && c.nature === (sens === "CLIENT" ? "RECETTE" : "DEPENSE"));
  const { donnees: comptes } = useChargement(() => api("/comptes?actifs_seulement=true"), []);
  const { donnees: modes } = useChargement(() => api("/modes-paiement"), []);
  const [enc, setEnc] = useState(null); // règlement d'un bon de commande en une seule fois
  const [tiers, setTiers] = useState([]);
  const [form, setForm] = useState(null);
  const [fact, setFact] = useState(null);
  const [err, setErr] = useState("");

  const client = sens === "CLIENT";
  const cleTiers = client ? "id_client" : "id_fournisseur";
  const nomTiers = client ? "nom_client" : "nom_fournisseur";
  useEffect(() => { api(client ? "/clients" : "/fournisseurs").then(setTiers).catch((e) => ui.erreur(e.message)); }, [sens]); // eslint-disable-line react-hooks/exhaustive-deps

  const liste = rows || [];
  const ouvertes = liste.filter((c) => c.statut === "OUVERTE");
  const aFacturer = ouvertes.filter((c) => c.type_commande === "BON_COMMANDE").reduce((s, c) => s + Number(c.reste_a_facturer), 0);
  const devis = ouvertes.filter((c) => c.type_commande === "DEVIS").reduce((s, c) => s + Number(c.reste_a_facturer), 0);

  const creer = async (e) => {
    e.preventDefault(); setErr("");
    try {
      const r = await api("/commandes", { method: "POST", body: {
        type_commande: form.type_commande, sens, numero_document: form.numero_document.trim() || null,
        date_commande: form.date_commande, date_paiement_prevue: form.date_paiement_prevue, montant: String(form.montant),
        description: form.description.trim() || null, id_categorie: categoriesBon.length === 1 ? categoriesBon[0].id_categorie : +form.id_categorie, [cleTiers]: +form.tiers } });
      ui.succes(form.type_commande === "DEVIS" ? "Devis enregistré" : "Bon de commande enregistré"); if (r?.avertissement) ui.info(r.avertissement); setForm(null); recharger();
    } catch (ex) { setErr(ex.message); }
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
  const facturer = async (e) => {
    e.preventDefault(); setErr("");
    const c = fact.commande;
    try {
      await api("/factures", { method: "POST", body: {
        type_facture: client ? "CREANCE" : "DETTE", date_facture: fact.date_facture, date_echeance: fact.mode === "PAR_MOIS" ? ajouterMois(fact.premiere, +fact.nb - 1) : fact.date_echeance, montant: String(fact.montant),
        description: `Commande ${c.numero_document || c.reference}`, [cleTiers]: c[cleTiers], id_commande: c.id_commande,
        mode_reglement: fact.mode, nb_mensualites: fact.mode === "PAR_MOIS" ? +fact.nb : null, date_premiere_echeance: fact.mode === "PAR_MOIS" ? fact.premiere : null } });
      ui.succes(client ? "Créance créée à partir de la commande" : "Dette créée à partir de la commande"); setFact(null); recharger();
    } catch (ex) { setErr(ex.message); }
  };

  const maj = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const majF = (k) => (e) => setFact({ ...fact, [k]: e.target.value });

  return (
    <>
      <PageTete titre="Devis et bons de commande" sousTitre="Les bons de commande, et les devis si vous le choisissez, alimentent les prévisions : seule la part non encore facturée est comptée."
        actions={peut("saisir") && <button className="btn btn-primaire" onClick={() => { setErr(""); setForm(vide(sens)); }}><Icone nom="plus" />Nouvelle commande</button>} />

      <Onglets valeur={sens} onChange={(t) => setSens(t)} options={[["CLIENT", "Commandes clients"], ["FOURNISSEUR", "Commandes fournisseurs"]]} />
      {erreur && <Alerte ton="ko">{erreur}</Alerte>}

      <div className="kpis">
        <Kpi libelle={client ? "Bons de commande à facturer" : "Bons de commande à régler"} valeur={fmtAr(aFacturer)} icone="factures" ton="brand" note="Compté dans les prévisions" />
        <Kpi libelle="Devis en attente" valeur={fmtAr(devis)} icone="previsions" note="Non compté, sauf si demandé dans les prévisions" />
      </div>

      <p className="texte-doux" style={{ margin: "0 0 14px" }}>{client
        ? "Le client règle son bon de commande en une seule fois (Encaisser) ou le paie par mois grâce à une créance créée depuis le bon (Créer la créance), au plus tard à la date de paiement prévue."
        : "Un achat se règle en une seule fois (Décaisser) ou par une dette créée depuis le bon de commande (Créer la dette), au plus tard à la date de paiement prévue."}</p>

      <Carte plat>
        <div className="filtres">
          <label style={{ display: "flex", alignItems: "center", gap: 8 }}><input type="checkbox" checked={toutes} onChange={(e) => setToutes(e.target.checked)} />Afficher aussi les commandes annulées</label>
        </div>
        {chargement && !rows ? <div className="carte-corps"><Chargement /></div> : liste.length ? (
          <div className="table-defile"><table className="tableau">
            <thead><tr><th>Document</th><th>{client ? "Client" : "Fournisseur"}</th><th>Type</th><th>Paiement prévu</th><th className="num">Montant</th><th className="num">Facturé</th><th className="num">Reste</th><th>État</th><th /></tr></thead>
            <tbody>{liste.map((c) => {
              let [lib, ton] = STATUT_COMMANDE[c.statut_facturation] || [c.statut_facturation, "info"];
              const ouverte = c.statut === "OUVERTE";
              if (c.statut_facturation === "A_FACTURER") [lib, ton] = c.recette_enregistree ? [client ? "Recette à valider" : "Paiement à valider", "info"] : ["À régler", "attente"];
              if (!client && c.statut_facturation === "ENCAISSEE") [lib, ton] = ["Payée", "ok"];
              const retard = ouverte && c.type_commande === "BON_COMMANDE" && Number(c.reste_a_facturer) > 0 && c.date_paiement_prevue < aujourdhui();
              return (
                <tr key={c.id_commande}>
                  <td><b>{c.numero_document || c.reference}</b><span className="sous">{c.numero_document ? c.reference : fmtDate(c.date_commande)}</span></td>
                  <td>{c.tiers_nom}{c.categorie_libelle && <span className="sous">{c.categorie_libelle}</span>}</td>
                  <td><Badge ton={c.type_commande === "DEVIS" ? "attente" : "brand"}>{c.type_commande === "DEVIS" ? "Devis" : "Bon de commande"}</Badge></td>
                  <td>{fmtDate(c.date_paiement_prevue)}</td>
                  <td className="num">{fmtAr(c.montant)}</td>
                  <td className="num">{fmtAr(c.montant_facture)}</td>
                  <td className="num"><b>{fmtAr(c.reste_a_facturer)}</b></td>
                  <td><Badge ton={ton}>{lib}</Badge>{retard && <> <Badge ton="ko">En retard</Badge></>}</td>
                  <td className="actions">
                    {ouverte && c.type_commande === "DEVIS" && peut("valider") && <button className="btn btn-lien btn-sm" onClick={() => confirmer(c)}>Confirmer</button>}
                    {ouverte && c.type_commande === "BON_COMMANDE" && Number(c.reste_a_facturer) > 0 && peut("saisir") && <>
                      {!c.recette_enregistree && Number(c.montant_facture) === 0 &&
                        <button className="btn btn-lien btn-sm" onClick={() => { setErr(""); setEnc({ commande: c, id_compte: "", id_mode: "", id_categorie: c.id_categorie || "", reference_paiement: "", date_mouvement: aujourdhui() }); }}>{client ? "Encaisser" : "Décaisser"}</button>}
                      {Number(c.montant_facture) === 0 &&
                        <button className="btn btn-lien btn-sm" onClick={() => { setErr(""); setFact({ commande: c, date_facture: aujourdhui(), date_echeance: c.date_paiement_prevue < aujourdhui() ? aujourdhui() : c.date_paiement_prevue, montant: c.reste_a_facturer, mode: "UNE_FOIS", nb: 3, premiere: "" }); }}>{client ? "Créer la créance" : "Créer la dette"}</button>}</>}
                    {ouverte && peut("valider") && <button className="btn btn-lien ko btn-sm" onClick={() => annuler(c)}>Annuler</button>}
                  </td>
                </tr>
              );
            })}</tbody>
          </table></div>
        ) : <Vide icone="factures" titre="Aucune commande" texte="Enregistrez un devis ou un bon de commande pour qu'il apparaisse dans les prévisions." />}
      </Carte>

      {form && (
        <Modal titre="Nouvelle commande" taille="sm" onClose={() => setForm(null)} onSubmit={creer} err={err}>
          <div className="full"><Segment valeur={form.type_commande} onChange={(v) => setForm({ ...form, type_commande: v })} options={[["BON_COMMANDE", "Bon de commande"], ["DEVIS", "Devis"]]} /></div>
          <Champ label={client ? "Client" : "Fournisseur"} full>
            <select value={form.tiers} onChange={maj("tiers")} required><option value="">{tiers.some((t) => t.actif) ? "Choisir…" : "Aucun enregistré"}</option>
              {tiers.filter((t) => t.actif).map((t) => <option key={t[cleTiers]} value={t[cleTiers]}>{t[nomTiers]}</option>)}</select>
          </Champ>
          {categoriesBon.length === 1 ? (
            <Champ label="Catégorie" aide={client ? "Un bon de commande client est toujours une vente" : "Un bon de commande fournisseur est toujours un achat"} full><input value={categoriesBon[0].libelle_categorie} readOnly /></Champ>
          ) : (
            <Champ label={client ? "Catégorie de vente" : "Catégorie d'achat"} aide={categoriesBon.length ? undefined : `Aucune catégorie ${client ? "de vente" : "d'achat"} : cochez « Exige un bon de commande » sur votre catégorie ${client ? "Ventes" : "Achats"} (page Catégories)`} full>
              <select value={form.id_categorie} onChange={maj("id_categorie")} required><option value="">Choisir…</option>
                {categoriesBon.map((c) => <option key={c.id_categorie} value={c.id_categorie}>{c.libelle_categorie}</option>)}</select>
            </Champ>
          )}
          <Champ label="N° du document (facultatif)" full><input value={form.numero_document} onChange={maj("numero_document")} maxLength={60} placeholder={form.type_commande === "DEVIS" ? "N° du devis" : "N° du bon de commande"} /></Champ>
          <Champ label="Date de la commande"><input type="date" value={form.date_commande} onChange={maj("date_commande")} required /></Champ>
          <Champ label="Paiement prévu le" aide="Date à laquelle l'argent doit entrer ou sortir"><input type="date" value={form.date_paiement_prevue} min={form.date_commande} onChange={maj("date_paiement_prevue")} required /></Champ>
          <Champ label="Montant (Ar)" full><input type="number" min="0.01" step="0.01" value={form.montant} onChange={maj("montant")} required /></Champ>
          <Champ label="Description (facultative)" full><input value={form.description} onChange={maj("description")} maxLength={255} /></Champ>
        </Modal>
      )}

      {enc && (
        <Modal titre={`${client ? "Encaisser" : "Décaisser"} ${enc.commande.numero_document || enc.commande.reference}`} sousTitre={`${client ? "Le client règle" : "Vous réglez"} ${fmtAr(enc.commande.reste_a_facturer)} en une seule fois. ${client ? "La recette" : "La dépense"} sera à valider ; le bon de commande sera soldé après validation.`}
          taille="sm" onClose={() => setEnc(null)} onSubmit={encaisser} err={err} libelleOk={client ? "Enregistrer l'encaissement" : "Enregistrer le paiement"}>
          <Champ label="Compte" full><select value={enc.id_compte} onChange={majE("id_compte")} required><option value="">Choisir…</option>{(comptes || []).map((x) => <option key={x.id_compte} value={x.id_compte}>{x.libelle_compte}</option>)}</select></Champ>
          <Champ label="Mode de paiement" full><select value={enc.id_mode} onChange={majE("id_mode")} required><option value="">Choisir…</option>{(modes || []).map((m) => <option key={m.id_mode} value={m.id_mode}>{m.libelle_mode}</option>)}</select></Champ>
          {(() => {
            const mode = (modes || []).find((m) => String(m.id_mode) === String(enc.id_mode))?.libelle_mode;
            const { label, aide, requis } = champReference(mode, client);
            return <Champ label={label} aide={aide} full><input value={enc.reference_paiement} onChange={majE("reference_paiement")} maxLength={80} required={requis} /></Champ>;
          })()}
          {!enc.commande.id_categorie && <Champ label="Catégorie" full><select value={enc.id_categorie} onChange={majE("id_categorie")} required><option value="">Choisir…</option>{(cats || []).filter((x) => x.actif && x.exige_bon_commande && !x.reservee_reglement && x.nature === (client ? "RECETTE" : "DEPENSE")).map((x) => <option key={x.id_categorie} value={x.id_categorie}>{x.libelle_categorie}</option>)}</select></Champ>}
          <Champ label={client ? "Date de l'encaissement" : "Date du paiement"} full><input type="date" value={enc.date_mouvement} onChange={majE("date_mouvement")} required /></Champ>
        </Modal>
      )}

      {fact && (
        <Modal titre={`${client ? "Créance du bon" : "Dette du bon"} ${fact.commande.numero_document || fact.commande.reference}`} sousTitre={`Reste à facturer : ${fmtAr(fact.commande.reste_a_facturer)}. Cette part sort des prévisions de la commande et y revient via l'échéance de la facture.`}
          taille="sm" onClose={() => setFact(null)} onSubmit={facturer} err={err} libelleOk={client ? "Créer la créance" : "Créer la dette"}>
          <Champ label="Date de la facture"><input type="date" value={fact.date_facture} onChange={majF("date_facture")} required /></Champ>
          {peut("gerer") && <div className="full"><Segment valeur={fact.mode} onChange={(v) => setFact({ ...fact, mode: v, premiere: v === "PAR_MOIS" && !fact.premiere ? ajouterMois(fact.date_facture, 1) : fact.premiere })}
            options={[["UNE_FOIS", "En une fois"], ["PAR_MOIS", "Par mois"]]} /></div>}
          {fact.mode === "PAR_MOIS" ? <>
            <Champ label="Nombre de mensualités"><input type="number" min="2" max="60" value={fact.nb} onChange={majF("nb")} required /></Champ>
            <Champ label="Première mensualité le"><input type="date" value={fact.premiere} min={fact.date_facture} onChange={majF("premiere")} required /></Champ>
            {(() => {
              const a = planApercu(fact.montant, +fact.nb, fact.premiere);
              if (!a) return null;
              const trop = a.fin > fact.commande.date_paiement_prevue;
              return <div className={`full ${trop ? "texte-ko" : "texte-doux"}`}>{fact.nb} mensualités de {fmtAr(a.base)}{a.derniere !== a.base ? ` (la dernière : ${fmtAr(a.derniere)})` : ""}, du {fmtDate(a.debut)} au {fmtDate(a.fin)}.{trop ? ` La dernière dépasse la date de paiement prévue du bon (${fmtDate(fact.commande.date_paiement_prevue)}).` : ""}</div>;
            })()}
          </> : (
            <Champ label="Date d'échéance" aide="Paiement partiel possible jusqu'à cette date, au plus tard la date de paiement prévue du bon"><input type="date" value={fact.date_echeance} min={fact.date_facture} max={fact.commande.date_paiement_prevue} onChange={majF("date_echeance")} required /></Champ>
          )}
          <Champ label={client ? "Montant de la créance (Ar)" : "Montant de la dette (Ar)"} aide={client ? "La créance porte sur la totalité du bon : le client la règle ensuite par mois" : "La dette porte sur la totalité du bon de commande"} full><input type="number" min="0.01" max={fact.commande.reste_a_facturer} step="0.01" value={fact.montant} onChange={majF("montant")} readOnly required /></Champ>
        </Modal>
      )}
    </>
  );
}
