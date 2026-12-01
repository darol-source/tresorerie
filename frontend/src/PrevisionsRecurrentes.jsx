import { useState } from "react";
import { api } from "./api";
import { useAuth } from "./auth.jsx";
import { Badge, Carte, Champ, Modal, Segment, Vide, useChargement, useUI } from "./ui.jsx";
import { Icone } from "./icones.jsx";
import { aujourdhui, fmtAr, fmtDate } from "./format.js";
import { AucunResultat, Filtres, Pagination, Th, useListe } from "./liste.jsx";

const FREQUENCE = { MENSUEL: "Chaque mois", TRIMESTRIEL: "Chaque trimestre", ANNUEL: "Chaque année" };
const vide = () => ({ id: null, type_prevision: "DECAISSEMENT", libelle: "", montant: "", id_categorie: "", frequence: "MENSUEL", jour_du_mois: 28, date_debut: aujourdhui(), date_fin: "" });

// Charges ou recettes qui reviennent (salaires, loyer, abonnements) : on saisit la règle une fois,
// l'application crée les prévisions des 12 prochains mois et en ajoute à mesure que le temps passe.
export default function PrevisionsRecurrentes({ onChange }) {
  const { peut } = useAuth();
  const ui = useUI();
  const { donnees: regles, recharger } = useChargement(() => api("/previsions-recurrentes"), []);
  const { donnees: cats } = useChargement(() => api("/categories"), []);
  const [form, setForm] = useState(null);
  const [err, setErr] = useState("");

  const liste = useListe(regles, {
    texte: (r) => [r.libelle, r.categorie_libelle, Number(r.montant)],
    filtres: { type: (r, v) => r.type_prevision === v, etat: (r, v) => r.actif === (v === "active") },
    tris: { libelle: (r) => r.libelle, date: (r) => r.prochaine_date, montant: (r) => Number(r.montant) },
    tri: ["date", "asc"],
  });
  const maj = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const apres = () => { recharger(); onChange?.(); };

  const enregistrer = async (e) => {
    e.preventDefault(); setErr("");
    const corps = { type_prevision: form.type_prevision, libelle: form.libelle.trim(), montant: String(form.montant), frequence: form.frequence, id_categorie: form.id_categorie ? +form.id_categorie : null,
      jour_du_mois: +form.jour_du_mois, date_debut: form.date_debut, date_fin: form.date_fin || null };
    try {
      await api(form.id ? `/previsions-recurrentes/${form.id}` : "/previsions-recurrentes", { method: form.id ? "PUT" : "POST", body: corps });
      ui.succes(form.id ? "Prévision récurrente modifiée" : "Prévision récurrente créée : les 12 prochains mois sont programmés"); setForm(null); apres();
    } catch (ex) { setErr(ex.message); }
  };
  const arreter = async (r) => {
    const ok = await ui.confirmer({ titre: "Arrêter cette récurrence ?", message: `${r.libelle} : les ${r.nb_a_venir} prévision(s) à venir seront annulées. Le passé et ce qui est déjà réalisé sont conservés.`, libelleOk: "Arrêter", danger: true });
    if (!ok) return;
    try { await api(`/previsions-recurrentes/${r.id_recurrence}/arreter`, { method: "POST" }); ui.succes("Récurrence arrêtée"); apres(); } catch (ex) { ui.erreur(ex.message); }
  };
  const editer = (r) => { setErr(""); setForm({ id: r.id_recurrence, type_prevision: r.type_prevision, libelle: r.libelle, montant: r.montant, id_categorie: r.id_categorie || "", frequence: r.frequence, jour_du_mois: r.jour_du_mois, date_debut: r.date_debut, date_fin: r.date_fin || "" }); };

  const total = (regles || []).length;
  return (
    <>
      <Carte titre="Prévisions récurrentes" sousTitre="Salaires, loyer, abonnements : saisis une fois, programmés chaque mois"
        actions={peut("gerer") && <button className="btn btn-secondaire btn-sm" onClick={() => { setErr(""); setForm(vide()); }}><Icone nom="plus" taille={15} />Nouvelle récurrence</button>} plat>
        {total > 0 && <Filtres liste={liste} recherche="Libellé, catégorie, montant" champs={[
          { nom: "type", libelle: "Type", options: [["ENCAISSEMENT", "Encaissements"], ["DECAISSEMENT", "Décaissements"]] },
          { nom: "etat", libelle: "État", options: [["active", "Actives"], ["arretee", "Arrêtées"]] },
        ]} />}
        {total && !liste.nombre ? <AucunResultat liste={liste} /> : total ? (
          <div className="table-defile"><table className="tableau">
            <thead><tr><Th liste={liste} col="libelle">Libellé</Th><th>Type</th><th>Rythme</th><Th liste={liste} col="date">Prochaine date</Th><Th liste={liste} col="montant" num>Montant</Th><th>État</th><th /></tr></thead>
            <tbody>{liste.visibles.map((r) => (
              <tr key={r.id_recurrence}>
                <td>{r.libelle}{r.categorie_libelle && <> <Badge ton="info">{r.categorie_libelle}</Badge></>}<span className="sous">{`depuis le ${fmtDate(r.date_debut)}${r.date_fin ? ` jusqu'au ${fmtDate(r.date_fin)}` : ""}`}</span></td>
                <td><Badge ton={r.type_prevision === "ENCAISSEMENT" ? "ok" : "ko"}>{r.type_prevision === "ENCAISSEMENT" ? "Encaissement" : "Décaissement"}</Badge></td>
                <td>{FREQUENCE[r.frequence]}, le {r.jour_du_mois}</td>
                <td>{r.prochaine_date ? fmtDate(r.prochaine_date) : "—"}<span className="sous">{r.actif ? `${r.nb_a_venir} à venir` : ""}</span></td>
                <td className="num">{fmtAr(r.montant)}</td>
                <td>{r.actif ? <Badge ton="ok">Active</Badge> : <Badge ton="attente">Arrêtée</Badge>}</td>
                <td className="actions">{r.actif && peut("gerer") && <>
                  <button className="btn btn-lien btn-sm" onClick={() => editer(r)}>Modifier</button>
                  <button className="btn btn-lien ko btn-sm" onClick={() => arreter(r)}>Arrêter</button></>}</td>
              </tr>
            ))}</tbody>
          </table></div>
        ) : <Vide icone="previsions" titre="Aucune récurrence" texte="Programmez par exemple les salaires du personnel une seule fois au lieu de les saisir chaque mois." />}
        <Pagination liste={liste} />
      </Carte>

      {form && (
        <Modal titre={form.id ? "Modifier la récurrence" : "Nouvelle prévision récurrente"} taille="sm" onClose={() => setForm(null)} onSubmit={enregistrer} err={err}
          sousTitre={form.id ? "Montant et libellé s'appliquent aux mois à venir. Changer le jour, le rythme ou les dates recalcule les mois à venir." : undefined}>
          <div className="full"><Segment valeur={form.type_prevision} onChange={(v) => setForm({ ...form, type_prevision: v, id_categorie: "" })} options={[["DECAISSEMENT", "Décaissement prévu"], ["ENCAISSEMENT", "Encaissement attendu"]]} /></div>
          <Champ label="Libellé" full><input value={form.libelle} onChange={maj("libelle")} required maxLength={255} autoFocus placeholder="Ex. : Salaires du personnel" /></Champ>
          <Champ label="Catégorie (facultative)" aide="Alimente le budget de cette catégorie" full>
            <select value={form.id_categorie} onChange={maj("id_categorie")}><option value="">Aucune</option>
              {(cats || []).filter((c) => c.actif && !c.reservee_reglement && c.nature === (form.type_prevision === "ENCAISSEMENT" ? "RECETTE" : "DEPENSE")).map((c) => <option key={c.id_categorie} value={c.id_categorie}>{c.libelle_categorie}</option>)}</select>
          </Champ>
          <Champ label="Montant (Ar)"><input type="number" min="0.01" step="0.01" value={form.montant} onChange={maj("montant")} required /></Champ>
          <Champ label="Rythme"><select value={form.frequence} onChange={maj("frequence")}>{Object.entries(FREQUENCE).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Champ>
          <Champ label="Jour du mois" aide="Le 31 devient le dernier jour des mois plus courts"><input type="number" min="1" max="31" value={form.jour_du_mois} onChange={maj("jour_du_mois")} required /></Champ>
          <Champ label="À partir du"><input type="date" value={form.date_debut} onChange={maj("date_debut")} required /></Champ>
          <Champ label="Jusqu'au (facultatif)" full><input type="date" value={form.date_fin} min={form.date_debut} onChange={maj("date_fin")} /></Champ>
        </Modal>
      )}
    </>
  );
}
