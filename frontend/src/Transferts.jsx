import { useCallback, useEffect, useState } from "react";
import { api } from "./api";
import { useAuth } from "./auth.jsx";
import { Alerte, Badge, Carte, Champ, Chargement, Modal, PageTete, Vide, useChargement, useUI } from "./ui.jsx";
import { Icone } from "./icones.jsx";
import { aujourdhui, fmtAr, fmtDate, lendemain } from "./format.js";
import { STATUT_MV } from "./libelles.js";
import { AucunResultat, Filtres, Pagination, Th, useListe, useOptions, useCherche } from "./liste.jsx";

const vide = () => ({ id_compte_source: "", id_compte_destination: "", montant: "", date_transfert: aujourdhui(), motif: "" });

export default function Transferts({ ouvrir, onOuvert, cherche, onCherche }) {
  const { peut } = useAuth();
  const ui = useUI();
  const { donnees: etatCloture } = useChargement(() => api("/clotures/etat"), []);
  const verrou = etatCloture?.verrou; // dernière date verrouillée par une clôture de période
  const { donnees, chargement, erreur, recharger } = useChargement(() => api("/transferts"), []);
  const [comptes, setComptes] = useState([]);
  const [form, setForm] = useState(null);
  const [err, setErr] = useState("");
  useEffect(() => { if (ouvrir) { setErr(""); setForm(vide()); onOuvert(); } }, [ouvrir]); // eslint-disable-line react-hooks/exhaustive-deps
  const chargerComptes = useCallback(() => api("/comptes?actifs_seulement=true").then(setComptes).catch((e) => ui.erreur(e.message)), []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { chargerComptes(); }, [chargerComptes]);

  const sources = useOptions(donnees, (t) => [t.source_libelle, t.source_libelle]);
  const destinations = useOptions(donnees, (t) => [t.destination_libelle, t.destination_libelle]);
  const tousComptes = [...new Map([...sources, ...destinations])].sort((a, b) => a[1].localeCompare(b[1], "fr"));
  const liste = useListe(donnees, {
    texte: (t) => [t.reference, t.motif, t.source_libelle, t.destination_libelle, Number(t.montant)],
    filtres: { compte: (t, v) => t.source_libelle === v || t.destination_libelle === v, statut: (t, v) => t.statut === v },
    date: (t) => t.date_transfert,
    tris: { date: (t) => t.date_transfert, reference: (t) => t.reference, source: (t) => t.source_libelle, destination: (t) => t.destination_libelle, montant: (t) => Number(t.montant) },
    tri: ["date", "desc"],
  });

  useCherche(cherche, (q) => liste.chercher(q), onCherche);
  if (erreur) return <Alerte ton="ko">{erreur}</Alerte>;
  if (chargement && !donnees) return <Chargement />;
  const source = comptes.find((c) => String(c.id_compte) === String(form?.id_compte_source));
  const maj = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  const enregistrer = async (e) => {
    e.preventDefault(); setErr("");
    try {
      await api("/transferts", { method: "POST", body: { ...form, montant: String(form.montant), id_compte_source: +form.id_compte_source, id_compte_destination: +form.id_compte_destination, motif: form.motif || null } });
      ui.succes("Transfert effectué"); setForm(null); recharger(); chargerComptes();
    } catch (ex) { setErr(ex.message); }
  };

  const annuler = async (t) => {
    const motif = await ui.saisir({ titre: `Annuler le transfert ${t.reference}`, libelle: "Motif", min: 3, libelleOk: "Annuler le transfert", danger: true,
      message: `${fmtAr(t.montant)} seront remis sur « ${t.source_libelle} » et retirés de « ${t.destination_libelle} ».` });
    if (!motif) return;
    try { await api(`/transferts/${t.id_transfert}/annuler`, { method: "POST", body: { motif } }); ui.succes("Transfert annulé"); recharger(); chargerComptes(); }
    catch (ex) { ui.erreur(ex.message); }
  };

  const rows = donnees || [];
  return (
    <>
      <PageTete titre="Transferts de fonds" sousTitre="Un transfert interne répartit l'argent entre les comptes sans changer le total de la trésorerie."
        actions={peut("saisir") && <button className="btn btn-primaire" onClick={() => { setErr(""); setForm(vide()); }}><Icone nom="plus" />Nouveau transfert</button>} />
      <Carte plat>
        {rows.length > 0 && <Filtres liste={liste} recherche="Référence, motif, compte, montant" periode={{ libelle: "Période" }} champs={[
          { nom: "compte", libelle: "Compte (source ou destination)", options: tousComptes },
          { nom: "statut", libelle: "Statut", options: [["VALIDE", "Validé"], ["ANNULE", "Annulé"]] },
        ]} />}
        {rows.length && !liste.nombre ? <AucunResultat liste={liste} /> : rows.length ? (
          <div className="table-defile"><table className="tableau">
            <thead><tr><Th liste={liste} col="date">Date</Th><Th liste={liste} col="reference">Référence</Th><Th liste={liste} col="source">De</Th><Th liste={liste} col="destination">Vers</Th><th>Motif</th><Th liste={liste} col="montant" num>Montant</Th><th>Statut</th><th /></tr></thead>
            <tbody>{liste.visibles.map((t) => (
              <tr key={t.id_transfert}>
                <td>{fmtDate(t.date_transfert)}</td><td>{t.reference}</td><td>{t.source_libelle}</td><td>{t.destination_libelle}</td>
                <td>{t.motif || <span className="texte-doux">—</span>}{t.motif_annulation && <span className="sous">Annulé : {t.motif_annulation}</span>}</td>
                <td className="num">{fmtAr(t.montant)}</td>
                <td><Badge ton={STATUT_MV[t.statut][1]}>{STATUT_MV[t.statut][0]}</Badge></td>
                <td className="actions">{t.statut === "VALIDE" && peut("valider") && <button className="btn btn-lien ko btn-sm" onClick={() => annuler(t)}>Annuler</button>}</td>
              </tr>
            ))}</tbody>
          </table></div>
        ) : <Vide icone="transferts" titre="Aucun transfert" texte="Déplacez de l'argent d'une caisse vers une banque, par exemple." />}
        <Pagination liste={liste} />
      </Carte>

      {form && (
        <Modal titre="Nouveau transfert" onClose={() => setForm(null)} onSubmit={enregistrer} err={err}>
          <Champ label="Compte source" full>
            <select value={form.id_compte_source} onChange={maj("id_compte_source")} required><option value="">Choisir…</option>
              {comptes.map((c) => <option key={c.id_compte} value={c.id_compte}>{c.libelle_compte} — {fmtAr(c.solde_actuel)}</option>)}</select>
          </Champ>
          <Champ label="Compte destinataire" full>
            <select value={form.id_compte_destination} onChange={maj("id_compte_destination")} required><option value="">Choisir…</option>
              {comptes.filter((c) => String(c.id_compte) !== String(form.id_compte_source)).map((c) => <option key={c.id_compte} value={c.id_compte}>{c.libelle_compte}</option>)}</select>
          </Champ>
          <Champ label="Montant (Ar)" aide={source ? `Disponible : ${fmtAr(source.solde_actuel)}` : undefined}>
            <input type="number" min="0.01" step="0.01" max={source ? source.solde_actuel : undefined} value={form.montant} onChange={maj("montant")} required />
          </Champ>
          <Champ label="Date" aide={verrou ? `Périodes clôturées jusqu'au ${fmtDate(verrou)}` : undefined}><input type="date" value={form.date_transfert} min={verrou ? lendemain(verrou) : undefined} onChange={maj("date_transfert")} required /></Champ>
          <Champ label="Motif (facultatif)" full><input value={form.motif} onChange={maj("motif")} maxLength={255} /></Champ>
        </Modal>
      )}
    </>
  );
}
