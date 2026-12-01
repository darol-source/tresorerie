import { useState } from "react";
import { api } from "./api";
import { useAuth } from "./auth.jsx";
import { useUI } from "./ui.jsx";
import { Icone } from "./icones.jsx";
import { fmtAr } from "./format.js";
import DocumentJoint from "./DocumentJoint.jsx";

const SOURCES = { PIECE: "Pièce jointe", FACTURE: "Document de la facture", COMMANDE: "Document du bon de commande ou du contrat", RAPPROCHEMENT: "Écart de rapprochement régularisé" };
export const AIDE_MANQUANT = "Joignez le justificatif pour pouvoir valider";

// Adresse du document qui justifie une opération (aucun pour un écart de rapprochement).
const chemin = (m) => ({ PIECE: `/mouvements/${m.id_mouvement}/piece`, FACTURE: `/factures/${m.id_facture}/document`, COMMANDE: `/commandes/${m.id_commande}/document` })[m.justificatif];

export const joindrePiece = (idMouvement, fichier) => {
  const form = new FormData(); form.append("fichier", fichier);
  return api(`/mouvements/${idMouvement}/piece`, { method: "POST", form });
};

// État du justificatif d'une opération : le consulter, le joindre, ou le remplacer tant qu'elle est en attente.
export default function Justificatif({ mouvement: m, onJoint }) {
  const { peut } = useAuth();
  const ui = useUI();
  const [voir, setVoir] = useState(false);
  const [envoi, setEnvoi] = useState(false);
  const joindre = async (fichier) => {
    setEnvoi(true);
    try { const r = await joindrePiece(m.id_mouvement, fichier); ui.succes("Justificatif joint"); onJoint?.(r); }
    catch (ex) { ui.erreur(ex.message); }
    finally { setEnvoi(false); }
  };
  const manque = !m.justificatif;
  const ajoutable = peut("saisir") && m.statut !== "ANNULE" && (manque || (m.statut === "BROUILLON" && m.justificatif === "PIECE") || (m.statut === "VALIDE" && !m.piece_justificative));
  return (
    <span className="justificatif">
      {manque ? <span className={m.statut === "ANNULE" ? "texte-doux" : "texte-ko"}>{m.statut === "ANNULE" ? "Aucun justificatif" : "Justificatif manquant"}</span>
        : <span className="texte-doux">{SOURCES[m.justificatif]}</span>}
      {chemin(m) && <button type="button" className="btn btn-lien btn-sm" onClick={() => setVoir(true)} aria-label={`Voir le justificatif de ${m.reference}`}>Voir</button>}
      {ajoutable && (
        <label className={`btn btn-secondaire btn-sm joindre${envoi ? " inactif" : ""}`}>
          <Icone nom="trombone" taille={14} />{envoi ? "Envoi…" : m.justificatif === "PIECE" ? "Remplacer" : "Joindre"}
          <input type="file" className="fichier-cache" accept=".pdf,.jpg,.jpeg,.png" disabled={envoi} aria-label={`Joindre un justificatif à ${m.reference}`}
            onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) joindre(f); }} />
        </label>
      )}
      {voir && <DocumentJoint chemin={chemin(m)} numero={m.reference} sousTitre={`${m.libelle} · ${fmtAr(m.montant)}`} onClose={() => setVoir(false)} />}
    </span>
  );
}
