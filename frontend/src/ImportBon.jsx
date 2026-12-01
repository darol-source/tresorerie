import { api } from "./api";
import { Icone } from "./icones.jsx";
import { fmtAr } from "./format.js";

export const TAILLE_MAX = 5 * 1024 * 1024;

export const lireBon = (sens, fichier) => {
  const form = new FormData(); form.append("fichier", fichier);
  return api(`/commandes/lire-document?sens=${sens}`, { method: "POST", form });
};
export const joindreBon = (idCommande, fichier) => {
  const form = new FormData(); form.append("fichier", fichier);
  return api(`/commandes/${idCommande}/document`, { method: "POST", form });
};

// Ce qui a été lu remplace la saisie ; ce qui manque reste vide pour être saisi à la main.
export const champsLus = (lu) => ({
  ...(lu.type_commande ? { type_commande: lu.type_commande } : {}),
  numero_document: lu.numero_document || "", date_commande: lu.date_commande || "", date_paiement_prevue: lu.date_paiement_prevue || "",
  montant: lu.montant ? String(Number(lu.montant)) : "", description: lu.description || "", tiers: lu.id_tiers ? String(lu.id_tiers) : "",
});

export const provenance = (lu, valeur, autre) => (!lu ? autre : valeur ? "Lu dans le document" : "Absent du document : à saisir");

export function ChoixDocument({ nom, occupe, onFichier, onRetirer }) {
  return (
    <div className="full import-zone">
      <label className={`btn btn-secondaire${occupe ? " inactif" : ""}`}>
        <Icone nom="trombone" taille={16} />{nom ? "Choisir un autre PDF" : "Importer le PDF"}
        <input type="file" accept="application/pdf,.pdf" className="fichier-cache" disabled={occupe} aria-label="Importer le PDF du bon de commande"
          onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) onFichier(f); }} />
      </label>
      {occupe ? <span className="texte-doux" role="status">Lecture du document…</span>
        : nom ? <><span className="import-nom" title={nom}>{nom}</span><button type="button" className="btn btn-lien btn-sm" onClick={onRetirer}>Retirer</button></>
          : <span className="texte-doux">Facultatif : le formulaire se remplit à partir du bon ou du devis.</span>}
    </div>
  );
}

export function ResultatLecture({ lu }) {
  return (
    <div className="full" aria-live="polite">
      {lu.deja_enregistree && <div className="bandeau ko">Ce numéro de document est déjà enregistré (commande {lu.deja_enregistree}). Vérifiez avant de continuer.</div>}
      <div className="bandeau info"><div>
        <b>Comparez chaque valeur avec le document avant d'enregistrer.</b>
        {lu.montant_ht && <p>Montant retenu : le total toutes taxes comprises (hors taxes {fmtAr(lu.montant_ht)}{lu.taxes ? `, taxes ${fmtAr(lu.taxes)}` : ""}).</p>}
        {lu.alertes.length > 0 && <ul className="import-alertes">{lu.alertes.map((a) => <li key={a}>{a}</li>)}</ul>}
      </div></div>
    </div>
  );
}

export function ApercuPdf({ adresse }) {
  return (
    <div className="import-apercu">
      <iframe src={adresse} title="Document importé" />
      <a href={adresse} target="_blank" rel="noreferrer">Ouvrir le document dans un nouvel onglet</a>
    </div>
  );
}
