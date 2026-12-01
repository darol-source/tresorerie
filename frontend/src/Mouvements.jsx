import { useCallback, useEffect, useState } from "react";
import { api, qs, telecharger } from "./api";
import { useAuth } from "./auth.jsx";
import { Badge, Carte, Champ, Chargement, Modal, PageTete, Segment, Vide, useChargement, useUI } from "./ui.jsx";
import { Icone } from "./icones.jsx";
import { aujourdhui, fmtAr, fmtDate, fmtDateHeure, lendemain } from "./format.js";
import { STATUT_MV, TYPE_MV, champReference } from "./libelles.js";
import { peutValider } from "./droits.js";
import { useActionsMouvement } from "./actionsMouvement.js";
import HistoriqueElement from "./Historique.jsx";
import { Filtres, Th, ligneCliquable, useCherche } from "./liste.jsx";
import ModeEtCompte, { modesDuCompte } from "./ModeEtCompte.jsx";
import ChoixEcart, { estCategorieEcart, valeursEcart } from "./EcartRapprochement.jsx";
import ChoixPrevision from "./ChoixPrevision.jsx";
import ChoixReglement, { cleReglement, valeursReglement } from "./ChoixReglement.jsx";
import PrevisionPayee from "./PrevisionPayee.jsx";
import Justificatif, { AIDE_MANQUANT, joindrePiece } from "./Justificatif.jsx";

const PAGE = 50;
const SANS_FILTRE = { q: "", type_mouvement: "", statut: "", id_compte: "", id_categorie: "", sans_justificatif: "", date_debut: "", date_fin: "" };
const vide = () => ({ id: null, type_mouvement: "ENCAISSEMENT", date_mouvement: aujourdhui(), libelle: "", montant: "", id_compte: "", id_categorie: "", id_mode: "", reference_paiement: "", id_client: "", id_fournisseur: "", id_facture: null, id_rapprochement: null, reponse_prevision: null, solder_prevision: null, fichier: null });

export default function Mouvements({ ouvrir, onOuvert, cherche, onCherche }) {
  const { user, peut } = useAuth();
  const ui = useUI();
  const { donnees: etatCloture } = useChargement(() => api("/clotures/etat"), []);
  const verrou = etatCloture?.verrou; // dernière date verrouillée par une clôture de période
  const [filtre, setFiltre] = useState(SANS_FILTRE);
  const [tri, setTri] = useState(["date", "desc"]); // le tri est fait par le serveur : il porte sur toutes les opérations, pas seulement la page affichée
  const [version, setVersion] = useState(0);
  const [rows, setRows] = useState([]);
  const [chargement, setChargement] = useState(true);
  const [encore, setEncore] = useState(false);
  const [ref, setRef] = useState({ comptes: [], categories: [], modes: [], clients: [], fournisseurs: [] });
  const [form, setForm] = useState(null);
  const [err, setErr] = useState("");
  useEffect(() => { if (ouvrir) { setErr(""); setForm(vide()); onOuvert(); } }, [ouvrir]); // eslint-disable-line react-hooks/exhaustive-deps
  const [occupe, setOccupe] = useState(false);
  useCherche(cherche, (q) => { setFiltre({ ...SANS_FILTRE, q }); setVersion((v) => v + 1); }, onCherche);
  const [detail, setDetail] = useState(null);

  const charger = useCallback(async (suite = false) => {
    setChargement(true);
    try {
      const skip = suite ? rows.length : 0;
      const lot = await api(`/mouvements${qs({ ...filtre, tri: tri[0], ordre: tri[1], skip, limit: PAGE })}`);
      setRows(suite ? [...rows, ...lot] : lot);
      setEncore(lot.length === PAGE);
    } catch (e) { ui.erreur(e.message); }
    finally { setChargement(false); }
  }, [filtre, tri]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { const t = setTimeout(() => charger(false), 250); return () => clearTimeout(t); }, [charger]);
  useEffect(() => {
    const categoriesAJour = () => api("/rapprochements/ecarts").catch(() => {}).then(() => api("/categories")); // crée les catégories d'écart manquantes
    Promise.all([api("/comptes?actifs_seulement=true"), categoriesAJour(), api("/modes-paiement"), api("/clients"), api("/fournisseurs")])
      .then(([comptes, categories, modes, clients, fournisseurs]) => setRef({ comptes, categories, modes, clients: clients.filter((x) => x.actif), fournisseurs: fournisseurs.filter((x) => x.actif) }))
      .catch((e) => ui.erreur(e.message));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const { valider, annuler } = useActionsMouvement(() => { charger(false); setDetail(null); });
  const maj = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const nature = form?.type_mouvement === "ENCAISSEMENT" ? "RECETTE" : "DEPENSE";
  const regularise = peut("saisir") && peut("gerer"); // directeur général et responsable financier
  const ecart = !!form && estCategorieEcart(ref.categories.find((c) => String(c.id_categorie) === String(form.id_categorie)));
  const compteEcart = ecart && form.id_rapprochement ? ref.comptes.find((c) => String(c.id_compte) === String(form.id_compte)) : null;
  // quitter la catégorie d'écart (ou changer de type) abandonne l'écart choisi et sa référence automatique
  const sansEcart = (f) => ({ ...f, id_rapprochement: null, reference_paiement: f.id_rapprochement ? "" : f.reference_paiement });
  // vente ou achat : un bon de commande à choisir ; une opération déjà liée (modification) garde son lien
  const surBon = !!form && !form.lienFixe && !!ref.categories.find((c) => String(c.id_categorie) === String(form.id_categorie))?.exige_bon_commande;
  const surContrat = surBon && !!ref.categories.find((c) => String(c.id_categorie) === String(form.id_categorie))?.locative;
  const sansReglement = (f) => (f.lienFixe || (!f.id_commande && !f.id_facture) ? f
    : { ...f, id_commande: null, id_facture: null, montant: "", id_client: "", id_fournisseur: "", libelle: f.libelle === f.libelleAuto ? "" : f.libelle });
  const changerCategorie = (e) => {
    const id_categorie = e.target.value;
    setForm((f) => ({ ...sansReglement(sansEcart(f)), id_categorie }));
  };
  const choisirReglement = (p) => setForm((f) => {
    if (!f || !p) return f && sansReglement(f);
    const saisi = f.libelle && f.libelle !== f.libelleAuto; // un libellé personnel est gardé
    return { ...f, ...valeursReglement(p), libelle: saisi ? f.libelle : p.libelle };
  });
  const choisirEcart = (p) => setForm((f) => {
    if (!f || !p) return f && sansEcart(f);
    const saisi = f.libelle && !f.libelle.startsWith("Régularisation de l'écart"); // un libellé personnel est gardé
    return { ...f, ...valeursEcart(p), libelle: saisi ? f.libelle : p.libelle };
  });

  const ouvrirEdition = (m) => {
    setErr(""); setDetail(null);
    setForm({ id: m.id_mouvement, type_mouvement: m.type_mouvement, date_mouvement: m.date_mouvement, libelle: m.libelle, montant: String(m.montant),
      id_compte: String(m.id_compte), id_categorie: String(m.id_categorie), id_mode: String(m.id_mode), reference_paiement: m.reference_paiement || "",
      id_client: m.id_client ? String(m.id_client) : "", id_fournisseur: m.id_fournisseur ? String(m.id_fournisseur) : "", id_facture: m.id_facture, id_commande: m.id_commande, lienFixe: !!(m.id_facture || m.id_commande), id_rapprochement: m.id_rapprochement || null, reponse_prevision: null, solder_prevision: null, fichier: null });
  };

  const enregistrer = async (e) => {
    e.preventDefault(); setErr(""); setOccupe(true);
    const corps = {
      date_mouvement: form.date_mouvement, libelle: form.libelle, montant: String(form.montant), type_mouvement: form.type_mouvement,
      id_compte: +form.id_compte, id_categorie: +form.id_categorie, id_mode: +form.id_mode,
      id_client: form.type_mouvement === "ENCAISSEMENT" && form.id_client ? +form.id_client : null,
      id_fournisseur: form.type_mouvement === "DECAISSEMENT" && form.id_fournisseur ? +form.id_fournisseur : null,
      id_facture: form.id_facture || null,
      id_commande: form.id_commande || null,
      id_rapprochement: ecart ? form.id_rapprochement : null,
      reference_paiement: (form.reference_paiement || "").trim() || null,
      reponse_prevision: form.reponse_prevision, solder_prevision: !!form.solder_prevision,
    };
    try {
      const r = form.id ? await api(`/mouvements/${form.id}`, { method: "PUT", body: corps }) : await api("/mouvements", { method: "POST", body: corps });
      ui.succes(form.id ? "Opération modifiée" : `Opération ${r.reference} enregistrée en attente de validation`);
      if (form.fichier) { // l'opération est déjà enregistrée : un échec d'envoi ne doit pas pousser à la ressaisir
        try { await joindrePiece(r.id_mouvement, form.fichier); }
        catch (ex) { ui.erreur(`Le justificatif n'a pas été joint (${ex.message}). Ouvrez l'opération ${r.reference} pour l'ajouter.`); }
      }
      setForm(null); charger(false);
    } catch (ex) { setErr(ex.message); }
    finally { setOccupe(false); }
  };

  const exporter = (format) => telecharger(`/rapports/mouvements/export${qs({ ...filtre, format })}`, `mouvements.${format}`).catch((e) => ui.erreur(e.message));
  const peutAnnuler = (m) => m.statut !== "ANNULE" && (peut("valider") || (m.statut === "BROUILLON" && m.id_utilisateur === user.id_utilisateur));
  const liste = {
    valeurs: filtre, version, tri, actifs: Object.values(filtre).filter(Boolean).length,
    regler: (changes) => setFiltre((v) => ({ ...v, ...changes })),
    effacer: () => { setFiltre(SANS_FILTRE); setVersion((v) => v + 1); },
    trier: (col) => setTri((t) => [col, t[0] === col ? (t[1] === "asc" ? "desc" : "asc") : col === "libelle" ? "asc" : "desc"]),
  };
  const compte = chargement ? "Recherche…" : `${rows.length} opération${rows.length > 1 ? "s" : ""} affichée${rows.length > 1 ? "s" : ""}${encore ? " (il y en a d'autres : « Afficher plus » en bas)" : ""}`;

  return (
    <>
      <PageTete titre="Recettes et dépenses" sousTitre="Toute opération est saisie en attente, puis validée par un responsable."
        actions={<>
          <div className="groupe-btn">
            {["xlsx", "pdf", "csv"].map((x) => <button key={x} className="btn btn-secondaire btn-sm" onClick={() => exporter(x)}>{x.toUpperCase()}</button>)}
          </div>
          {peut("saisir") && <button className="btn btn-primaire" onClick={() => { setErr(""); setForm(vide()); }}><Icone nom="plus" />Nouvelle opération</button>}
        </>} />

      <Carte plat>
        <Filtres liste={liste} recherche="Libellé, référence, réf. paiement" compte={compte} periode={{ libelle: "Période" }} champs={[
          { nom: "type_mouvement", libelle: "Type", options: [["ENCAISSEMENT", "Recettes"], ["DECAISSEMENT", "Dépenses"]] },
          { nom: "statut", libelle: "Statut", options: [["BROUILLON", "En attente"], ["VALIDE", "Validé"], ["ANNULE", "Annulé"]] },
          { nom: "id_compte", libelle: "Compte", options: ref.comptes.map((c) => [String(c.id_compte), c.libelle_compte]) },
          { nom: "id_categorie", libelle: "Catégorie", tous: "Toutes", options: ref.categories.map((c) => [String(c.id_categorie), c.libelle_categorie]) },
          { nom: "sans_justificatif", libelle: "Justificatif", options: [["true", "Manquant"]] },
        ]} />
        {chargement && !rows.length ? <div className="carte-corps"><Chargement /></div> : rows.length ? (
          <div className="table-defile"><table className="tableau">
            <thead><tr><Th liste={liste} col="date">Date</Th><Th liste={liste} col="libelle">Libellé</Th><th>Catégorie</th><th>Compte</th><th>Réf. paiement</th><Th liste={liste} col="montant" num>Montant</Th><th>Statut</th><th /></tr></thead>
            <tbody>
              {rows.map((m) => {
                const [lib, ton] = STATUT_MV[m.statut];
                return (
                  <tr key={m.id_mouvement} {...ligneCliquable(() => setDetail(m))}>
                    <td>{fmtDate(m.date_mouvement)}</td>
                    <td>{m.libelle}<span className="sous">{m.reference}</span>{!m.justificatif && m.statut !== "ANNULE" && <span className="sous texte-ko">Justificatif manquant</span>}</td>
                    <td>{m.categorie_libelle}</td><td>{m.compte_libelle}</td>
                    <td>{m.reference_paiement || <span className="texte-doux">—</span>}</td>
                    <td className={`num ${m.type_mouvement === "ENCAISSEMENT" ? "texte-ok" : "texte-ko"}`}>{m.type_mouvement === "ENCAISSEMENT" ? "+" : "−"}{fmtAr(m.montant)}</td>
                    <td><Badge ton={ton}>{lib}</Badge></td>
                    <td className="actions" onClick={(e) => e.stopPropagation()}>
                      {m.justificatif && m.justificatif !== "RAPPROCHEMENT" && <span className="texte-doux" title="Justificatif joint"><Icone nom="trombone" taille={15} /></span>}{" "}
                      {m.statut === "BROUILLON" && peutValider(user, m) && <button className="btn btn-lien btn-sm" onClick={() => valider(m)} disabled={!m.justificatif} title={m.justificatif ? undefined : AIDE_MANQUANT}>Valider</button>}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table></div>
        ) : liste.actifs ? <Vide icone="recherche" titre="Aucun résultat" texte="Aucune opération ne correspond à la recherche et aux filtres." action={<button className="btn btn-secondaire" onClick={liste.effacer}>Effacer les filtres</button>} />
          : <Vide icone="mouvements" titre="Aucune opération" texte="Enregistrez une première recette ou dépense." />}
        {encore && <div className="pied-liste"><button className="btn btn-secondaire" onClick={() => charger(true)} disabled={chargement}>Afficher plus</button></div>}
      </Carte>

      {detail && (
        <Modal titre={detail.libelle} sousTitre={detail.reference} onClose={() => setDetail(null)} sansChamps
          pied={<>
            {detail.statut === "BROUILLON" && peut("saisir") && <button className="btn btn-secondaire" onClick={() => ouvrirEdition(detail)}><Icone nom="crayon" taille={16} />Modifier</button>}
            {peutAnnuler(detail) && <button className="btn btn-secondaire" onClick={() => annuler(detail, detail.statut === "BROUILLON" ? "Refuser" : "Annuler")}>{detail.statut === "BROUILLON" ? "Refuser" : "Annuler l'opération"}</button>}
            {detail.statut === "BROUILLON" && peutValider(user, detail) && <button className="btn btn-primaire" onClick={() => valider(detail)} disabled={!detail.justificatif} title={detail.justificatif ? undefined : AIDE_MANQUANT}>Valider</button>}
          </>}>
          <dl className="def">
            <dt>Type</dt><dd>{TYPE_MV[detail.type_mouvement]}</dd>
            <dt>Montant</dt><dd className={detail.type_mouvement === "ENCAISSEMENT" ? "texte-ok" : "texte-ko"}>{fmtAr(detail.montant)}</dd>
            <dt>Date</dt><dd>{fmtDate(detail.date_mouvement)}</dd>
            <dt>Compte</dt><dd>{detail.compte_libelle}</dd>
            <dt>Catégorie</dt><dd>{detail.categorie_libelle}</dd>
            <dt>Mode de paiement</dt><dd>{detail.mode_libelle}</dd>
            <dt>Référence du paiement</dt><dd>{detail.reference_paiement || "Non renseignée"}</dd>
            <dt>Statut</dt><dd><Badge ton={STATUT_MV[detail.statut][1]}>{STATUT_MV[detail.statut][0]}</Badge></dd>
            <dt>Saisi par</dt><dd>{detail.utilisateur_nom}, le {fmtDateHeure(detail.date_creation)}</dd>
            {detail.date_validation && <><dt>Validé le</dt><dd>{fmtDateHeure(detail.date_validation)}</dd></>}
            {detail.motif_annulation && <><dt>Motif d'annulation</dt><dd>{detail.motif_annulation}</dd></>}
            {detail.id_facture && <><dt>Facture liée</dt><dd>Paiement d'une facture</dd></>}
            {detail.prevision_liee && <><dt>Prévision payée</dt><dd><PrevisionPayee m={detail} /></dd></>}
            <dt>Pièce justificative</dt>
            <dd><Justificatif mouvement={detail} onJoint={(r) => { setDetail(r); charger(false); }} /></dd>
          </dl>
          {peut("auditer") && <><h4 style={{ margin: "18px 0 8px" }}>Historique</h4><HistoriqueElement entite="MOUVEMENT" id={detail.id_mouvement} /></>}
        </Modal>
      )}

      {form && (
        <Modal titre={form.id ? "Modifier l'opération" : "Nouvelle opération"} sousTitre="Elle sera enregistrée en attente de validation." onClose={() => setForm(null)} onSubmit={enregistrer} err={err} occupe={occupe}>
          <div className="full"><Segment valeur={form.type_mouvement} onChange={(v) => setForm({ ...sansReglement(sansEcart(form)), type_mouvement: v, id_categorie: "" })} options={[["ENCAISSEMENT", "Recette"], ["DECAISSEMENT", "Dépense"]]} /></div>
          <Champ label="Date" aide={verrou ? `Périodes clôturées jusqu'au ${fmtDate(verrou)}` : undefined}><input type="date" value={form.date_mouvement} min={verrou ? lendemain(verrou) : undefined} onChange={maj("date_mouvement")} readOnly={!!compteEcart} required /></Champ>
          <Champ label="Montant (Ar)"><input type="number" min="0.01" step="0.01" max={surBon && form.id_facture ? form.resteMax : undefined} value={form.montant} onChange={maj("montant")} readOnly={!!compteEcart || !!form.id_commande} required /></Champ>
          <Champ label="Libellé" full><input value={form.libelle} onChange={maj("libelle")} required maxLength={255} /></Champ>
          <Champ label="Catégorie" full><select value={form.id_categorie} onChange={changerCategorie} required><option value="">Choisir…</option>{ref.categories.filter((c) => c.nature === nature && c.actif && (regularise || !estCategorieEcart(c)) && (!c.reservee_reglement || (form.lienFixe && form.id_facture))).map((c) => <option key={c.id_categorie} value={c.id_categorie}>{c.libelle_categorie}</option>)}</select></Champ>
          {surBon && <ChoixReglement type={form.type_mouvement} categorie={form.id_categorie} location={surContrat} idMouvement={form.id} valeur={cleReglement(form)} onChoisir={choisirReglement} />}
          {ecart && <ChoixEcart type={form.type_mouvement} idMouvement={form.id} valeur={form.id_rapprochement} onChoisir={choisirEcart} />}
          <ModeEtCompte modes={compteEcart ? modesDuCompte(ref.modes, compteEcart) : ref.modes} comptes={compteEcart ? [compteEcart] : ref.comptes} valeurs={form} onChange={(changes) => setForm((x) => ({ ...x, ...changes }))} />
          {(() => {
            const mode = ref.modes.find((m) => String(m.id_mode) === String(form.id_mode))?.libelle_mode;
            const { label, aide, requis } = champReference(mode, form.type_mouvement === "ENCAISSEMENT");
            return <Champ label={label} aide={aide} full><input value={form.reference_paiement} onChange={maj("reference_paiement")} maxLength={80} required={requis} /></Champ>;
          })()}
          {ecart ? null : surBon ? (form.id_commande || form.id_facture) && <div className="full texte-doux">{form.type_mouvement === "ENCAISSEMENT" ? "Client" : "Fournisseur"} repris du {surContrat ? "contrat" : "bon"} : <b>{form.tiersNom}</b></div>
            : form.id_facture || form.id_commande ? <div className="full texte-doux">Cette opération est liée à {form.id_facture ? "une facture" : "un bon de commande"} : le tiers ne peut pas être modifié.</div> : form.type_mouvement === "ENCAISSEMENT"
            ? <Champ label="Client (facultatif)"><select value={form.id_client} onChange={maj("id_client")}><option value="">Aucun</option>{ref.clients.map((c) => <option key={c.id_client} value={c.id_client}>{c.nom_client}</option>)}</select></Champ>
            : <Champ label="Fournisseur (facultatif)"><select value={form.id_fournisseur} onChange={maj("id_fournisseur")}><option value="">Aucun</option>{ref.fournisseurs.map((c) => <option key={c.id_fournisseur} value={c.id_fournisseur}>{c.nom_fournisseur}</option>)}</select></Champ>}
          {!ecart && !surBon && !form.id_facture && !form.id_commande && <ChoixPrevision key={form.id || "nouvelle"} type={form.type_mouvement} categorie={form.id_categorie} montant={form.montant} date={form.date_mouvement}
            idMouvement={form.id} reponse={form.reponse_prevision} solder={form.solder_prevision}
            onChange={(c) => setForm((f) => f && { ...f, ...(typeof c === "function" ? c(f) : c) })} />}
          <Champ label="Pièce justificative" aide="Obligatoire pour la validation ; vous pouvez la joindre plus tard. PDF, JPG ou PNG, 5 Mo maximum" full>
            <input type="file" accept=".pdf,.jpg,.jpeg,.png" onChange={(e) => setForm({ ...form, fichier: e.target.files[0] || null })} />
          </Champ>
        </Modal>
      )}
    </>
  );
}
