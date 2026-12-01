import { useEffect, useState } from "react";
import { api, qs } from "./api";
import { useAuth } from "./auth.jsx";
import { Alerte, Badge, Carte, Champ, Modal, PageTete, Vide, useChargement, useUI } from "./ui.jsx";
import { Icone } from "./icones.jsx";
import { fmtAr, fmtDate } from "./format.js";
import { AucunResultat, Filtres, Pagination, Th, useListe } from "./liste.jsx";

const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const finMoisPrecedent = () => { const d = new Date(); d.setDate(0); return iso(d); };

// Clôture de période : une fois un mois contrôlé, ses opérations ne peuvent plus être créées, validées ni annulées.
export default function Clotures() {
  const { peut } = useAuth();
  const ui = useUI();
  const { donnees: liste, chargement, erreur, recharger } = useChargement(() => api("/clotures"), []);
  const [form, setForm] = useState(null);
  const [ap, setAp] = useState(null);
  const [err, setErr] = useState("");

  const actives = (liste || []).filter((c) => c.actif);
  const verrou = actives.length ? actives[0].date_fin : null; // liste triée par date décroissante

  const lignes = useListe(liste, {
    texte: (c) => [fmtDate(c.date_fin), c.utilisateur_nom, c.commentaire, c.motif_reouverture],
    filtres: { etat: (c, v) => c.actif === (v === "cloturee") },
    date: (c) => c.date_fin,
    tris: { date: (c) => c.date_fin, auteur: (c) => c.utilisateur_nom },
    tri: ["date", "desc"],
  });

  useEffect(() => {
    if (!form?.date_fin) return;
    let ok = true;
    api(`/clotures/apercu${qs({ date_fin: form.date_fin })}`).then((r) => ok && setAp(r)).catch(() => ok && setAp(null));
    return () => { ok = false; };
  }, [form?.date_fin]);

  const cloturer = async (e) => {
    e.preventDefault(); setErr("");
    try {
      await api("/clotures", { method: "POST", body: { date_fin: form.date_fin, commentaire: form.commentaire.trim() || null } });
      ui.succes(`Période clôturée jusqu'au ${fmtDate(form.date_fin)}`); setForm(null); setAp(null); recharger();
    } catch (ex) { setErr(ex.message); }
  };
  const rouvrir = async (c) => {
    const motif = await ui.saisir({ titre: `Rouvrir la clôture du ${fmtDate(c.date_fin)}`, libelle: "Motif de la réouverture", min: 3, libelleOk: "Rouvrir la période", danger: true });
    if (!motif) return;
    try { await api(`/clotures/${c.id_cloture}/rouvrir`, { method: "POST", body: { motif } }); ui.succes("Période rouverte"); recharger(); } catch (ex) { ui.erreur(ex.message); }
  };

  return (
    <>
      <PageTete titre="Clôtures de période" sousTitre="Une période clôturée est figée : plus aucune opération ou transfert daté jusque-là ne peut être créé, validé ni annulé."
        actions={peut("valider") && <button className="btn btn-primaire" onClick={() => { setErr(""); setAp(null); setForm({ date_fin: finMoisPrecedent(), commentaire: "" }); }}><Icone nom="plus" />Clôturer une période</button>} />
      {erreur && <Alerte ton="ko">{erreur}</Alerte>}
      <p className="texte-doux" style={{ margin: "0 0 14px" }}>{verrou ? `Période clôturée jusqu'au ${fmtDate(verrou)}.` : "Aucune période clôturée."} Pour corriger une erreur dans une période close, saisissez une écriture datée après la clôture (ou rouvrez la dernière clôture, avec un motif).</p>

      <Carte plat>
        {(liste || []).length > 0 && <Filtres liste={lignes} recherche="Date, auteur, commentaire" periode={{ libelle: "Période" }} champs={[
          { nom: "etat", libelle: "État", options: [["cloturee", "Clôturées"], ["rouverte", "Rouvertes"]] },
        ]} />}
        {chargement && !liste ? <div className="carte-corps">Chargement…</div> : (liste || []).length && !lignes.nombre ? <AucunResultat liste={lignes} /> : (liste || []).length ? (
          <div className="table-defile"><table className="tableau">
            <thead><tr><Th liste={lignes} col="date">Période jusqu'au</Th><Th liste={lignes} col="auteur">Clôturée par</Th><th>Soldes à cette date</th><th>État</th><th /></tr></thead>
            <tbody>{lignes.visibles.map((c) => (
              <tr key={c.id_cloture}>
                <td><b>{fmtDate(c.date_fin)}</b>{c.commentaire && <span className="sous">{c.commentaire}</span>}</td>
                <td>{c.utilisateur_nom}<span className="sous">{new Date(c.date_creation).toLocaleDateString("fr-FR")}</span></td>
                <td>{c.soldes.length ? c.soldes.map((s) => <span className="sous" key={s.compte}>{s.compte} : {fmtAr(s.solde)}</span>) : "—"}</td>
                <td>{c.actif ? <Badge ton="ok">Clôturée</Badge> : <><Badge ton="attente">Rouverte</Badge><span className="sous">{c.motif_reouverture}</span></>}</td>
                <td className="actions">{c.actif && c.date_fin === verrou && peut("valider") && <button className="btn btn-lien ko btn-sm" onClick={() => rouvrir(c)}>Rouvrir</button>}</td>
              </tr>
            ))}</tbody>
          </table></div>
        ) : <Vide icone="historique" titre="Aucune clôture" texte="Clôturez par exemple chaque fin de mois, une fois les opérations validées et la caisse rapprochée." />}
        <Pagination liste={lignes} />
      </Carte>

      {form && (
        <Modal titre="Clôturer une période" sousTitre="Toutes les opérations datées jusqu'à cette date seront verrouillées. Vérifiez d'abord vos rapprochements."
          taille="sm" onClose={() => { setForm(null); setAp(null); }} onSubmit={cloturer} err={err} libelleOk="Clôturer">
          <Champ label="Clôturer jusqu'au (inclus)" full><input type="date" value={form.date_fin} max={iso(new Date())} min={verrou ? undefined : undefined} onChange={(e) => setForm({ ...form, date_fin: e.target.value })} required /></Champ>
          <Champ label="Commentaire (facultatif)" full><input value={form.commentaire} onChange={(e) => setForm({ ...form, commentaire: e.target.value })} maxLength={255} placeholder="Ex. : clôture d'octobre" /></Champ>
          {ap && ap.nb_brouillons > 0 && <div className="full"><Alerte ton="ko">{ap.nb_brouillons} opération(s) encore à valider ou à annuler avant la clôture : {ap.brouillons.slice(0, 3).map((m) => m.reference).join(", ")}{ap.nb_brouillons > 3 ? "…" : ""}</Alerte></div>}
          {ap && <div className="full texte-doux">Soldes à cette date : {ap.soldes.map((s) => `${s.compte} ${fmtAr(s.solde)}`).join(" · ")}</div>}
        </Modal>
      )}
    </>
  );
}
