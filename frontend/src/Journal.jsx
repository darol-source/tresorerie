import { useCallback, useEffect, useState } from "react";
import { api, qs, telecharger } from "./api";
import { Alerte, Badge, Carte, Chargement, Modal, PageTete, Vide, useChargement, useUI } from "./ui.jsx";
import { Icone } from "./icones.jsx";
import { fmtAr, fmtDate, fmtDateHeure } from "./format.js";
import { CHAMPS_LIB, ENTITES_LIB, libAction } from "./libelles.js";

const PAGE = 50;
const MONTANTS = new Set(["montant", "solde_initial", "seuil_minimum", "montant_previsionnel", "solde_reference", "solde_comptable", "ecart"]);

function affiche(champ, v) {
  if (v === null || v === undefined || v === "") return "—";
  if (typeof v === "boolean") return v ? "Oui" : "Non";
  if (MONTANTS.has(champ) && !Number.isNaN(Number(v))) return fmtAr(v);
  if (typeof v === "string" && /^\d{4}-\d{2}-\d{2}$/.test(v)) return fmtDate(v);
  return String(v);
}

function Details({ d }) {
  if (!d) return null;
  const lib = (c) => CHAMPS_LIB[c] || c;
  if (d.modifications) {
    return (
      <table className="tableau"><thead><tr><th>Champ</th><th>Avant</th><th>Après</th></tr></thead><tbody>
        {Object.entries(d.modifications).map(([c, v]) => <tr key={c}><td>{lib(c)}</td><td className="texte-ko">{affiche(c, v.avant)}</td><td className="texte-ok">{affiche(c, v.apres)}</td></tr>)}
      </tbody></table>
    );
  }
  const lignes = Object.entries(d.valeurs || d);
  return (
    <table className="tableau"><thead><tr><th>Champ</th><th>Valeur</th></tr></thead><tbody>
      {lignes.map(([c, v]) => <tr key={c}><td>{lib(c)}</td><td>{affiche(c, typeof v === "object" ? JSON.stringify(v) : v)}</td></tr>)}
    </tbody></table>
  );
}

export default function Journal() {
  const ui = useUI();
  const [f, setF] = useState({ q: "", date_debut: "", date_fin: "", id_utilisateur: "", action: "", entite: "" });
  const [lignes, setLignes] = useState([]);
  const [chargement, setChargement] = useState(true);
  const [encore, setEncore] = useState(false);
  const [detail, setDetail] = useState(null);
  const { donnees: filtres } = useChargement(() => api("/journal/filtres"), []);

  const charger = useCallback(async (suite = false) => {
    setChargement(true);
    try {
      const lot = await api(`/journal${qs({ ...f, skip: suite ? lignes.length : 0, limit: PAGE })}`);
      setLignes(suite ? [...lignes, ...lot] : lot);
      setEncore(lot.length === PAGE);
    } catch (e) { ui.erreur(e.message); }
    finally { setChargement(false); }
  }, [f]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { const t = setTimeout(() => charger(false), 250); return () => clearTimeout(t); }, [charger]);

  const maj = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const filtre = Object.values(f).some(Boolean);
  const exporter = (format) => telecharger(`/journal/export${qs({ ...f, format })}`, `journal_activite.${format}`).catch((e) => ui.erreur(e.message));

  return (
    <>
      <PageTete titre="Journal d'activité" sousTitre="Qui a fait quoi, et quand. Le journal est en écriture seule : aucune ligne ne peut être modifiée ni supprimée."
        actions={<div className="groupe-btn">{["xlsx", "pdf", "csv"].map((x) => <button key={x} className="btn btn-secondaire btn-sm" onClick={() => exporter(x)}>{x.toUpperCase()}</button>)}</div>} />
      <Carte plat>
        <div className="filtres">
          <div className="recherche"><Icone nom="recherche" taille={16} /><input placeholder="Rechercher (description, référence)" value={f.q} onChange={maj("q")} aria-label="Rechercher" /></div>
          <select value={f.id_utilisateur} onChange={maj("id_utilisateur")} aria-label="Utilisateur"><option value="">Tous les utilisateurs</option>{(filtres?.utilisateurs || []).map((u) => <option key={u.id} value={u.id}>{u.nom}</option>)}</select>
          <select value={f.action} onChange={maj("action")} aria-label="Action"><option value="">Toutes les actions</option>{(filtres?.actions || []).map((a) => { const [lib] = libAction(a); const e = ENTITES_LIB[a.split("_")[0]]; return <option key={a} value={a}>{e ? `${lib} · ${e}` : lib}</option>; })}</select>
          <select value={f.entite} onChange={maj("entite")} aria-label="Élément"><option value="">Tous les éléments</option>{Object.entries(ENTITES_LIB).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
          <input type="date" value={f.date_debut} onChange={maj("date_debut")} aria-label="Du" title="Du" />
          <input type="date" value={f.date_fin} onChange={maj("date_fin")} aria-label="Au" title="Au" />
          {filtre && <button className="btn btn-lien btn-sm" onClick={() => setF({ q: "", date_debut: "", date_fin: "", id_utilisateur: "", action: "", entite: "" })}>Effacer les filtres</button>}
        </div>
        {chargement && !lignes.length ? <div className="carte-corps"><Chargement /></div> : lignes.length ? (
          <div className="table-defile"><table className="tableau">
            <thead><tr><th>Date et heure</th><th>Utilisateur</th><th>Action</th><th>Élément</th><th>Description</th></tr></thead>
            <tbody>{lignes.map((l) => {
              const [lib, ton] = libAction(l.action);
              return (
                <tr key={l.id_journal} className="cliquable" onClick={() => setDetail(l)}>
                  <td style={{ whiteSpace: "nowrap" }}>{fmtDateHeure(l.date_action)}</td>
                  <td>{l.utilisateur_nom}{l.adresse_ip && <span className="sous">{l.adresse_ip}</span>}</td>
                  <td><Badge ton={ton}>{lib}</Badge></td>
                  <td>{l.entite ? ENTITES_LIB[l.entite] || l.entite : <span className="texte-doux">—</span>}{l.reference && <span className="sous">{l.reference}</span>}</td>
                  <td>{l.description}</td>
                </tr>
              );
            })}</tbody>
          </table></div>
        ) : <Vide icone="historique" titre="Aucun événement" texte={filtre ? "Aucun événement ne correspond à ces filtres." : "Les actions des utilisateurs apparaîtront ici."} />}
        {encore && <div className="pied-liste"><button className="btn btn-secondaire" onClick={() => charger(true)} disabled={chargement}>Afficher plus</button></div>}
      </Carte>

      {detail && (
        <Modal titre={libAction(detail.action)[0]} sousTitre={detail.description} taille="md" onClose={() => setDetail(null)} sansChamps>
          <dl className="def" style={{ marginBottom: 16 }}>
            <dt>Date et heure</dt><dd>{fmtDateHeure(detail.date_action)}</dd>
            <dt>Utilisateur</dt><dd>{detail.utilisateur_nom}</dd>
            {detail.adresse_ip && <><dt>Adresse IP</dt><dd>{detail.adresse_ip}</dd></>}
            {detail.entite && <><dt>Élément</dt><dd>{ENTITES_LIB[detail.entite] || detail.entite}{detail.reference ? ` — ${detail.reference}` : ""}</dd></>}
          </dl>
          <Details d={detail.details} />
        </Modal>
      )}
    </>
  );
}
