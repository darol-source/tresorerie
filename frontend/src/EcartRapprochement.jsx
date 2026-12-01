import { useEffect } from "react";
import { api, qs } from "./api";
import { Champ, useChargement } from "./ui.jsx";
import { fmtAr, fmtDate } from "./format.js";

// Catégories « Écart de rapprochement : excédent / manquant » (même préfixe côté serveur : services/ecarts.py).
export const estCategorieEcart = (c) => !!c && c.libelle_categorie.startsWith("Écart de rapprochement : ");

const libelle = (p) => `${p.compte_libelle} au ${fmtDate(p.date_rapprochement)} : ${p.type_mouvement === "ENCAISSEMENT" ? "excédent" : "manquant"} de ${fmtAr(p.montant)}`;

// Les champs de l'opération imposés par l'écart choisi.
export const valeursEcart = (p) => ({
  id_rapprochement: p.id_rapprochement, date_mouvement: p.date_mouvement, montant: String(p.montant), libelle: p.libelle,
  id_compte: String(p.id_compte), id_mode: p.id_mode ? String(p.id_mode) : "", reference_paiement: p.reference_paiement, id_client: "", id_fournisseur: "",
});

// Liste des écarts constatés au rapprochement et pas encore régularisés. S'il n'y en a qu'un, il est choisi d'office.
export default function ChoixEcart({ type, idMouvement, valeur, onChoisir }) {
  const { donnees, erreur } = useChargement(() => api(`/rapprochements/ecarts${qs({ type_mouvement: type, id_mouvement: idMouvement })}`), [type, idMouvement]);
  const ecarts = (donnees || []).filter((p) => p.type_mouvement === type && p.compte_actif !== false);
  const choisi = ecarts.find((p) => p.id_rapprochement === valeur);
  useEffect(() => { if (!valeur && ecarts.length === 1) onChoisir(ecarts[0]); }, [donnees]); // eslint-disable-line react-hooks/exhaustive-deps

  let aide;
  if (erreur) aide = <span className="texte-ko">{erreur}</span>;
  else if (donnees && !ecarts.length) aide = <span className="texte-ko">Aucun {type === "ENCAISSEMENT" ? "excédent" : "manquant"} à régulariser. Faites d'abord un rapprochement dans <a href="#/rapprochement">Contrôle, onglet Rapprochement</a>.</span>;
  else if (choisi) aide = "Montant, date et compte sont repris du rapprochement et ne se modifient pas.";
  return (
    <Champ label="Écart à régulariser" aide={aide} full>
      <select value={choisi ? choisi.id_rapprochement : ""} required
        onChange={(e) => onChoisir(ecarts.find((p) => String(p.id_rapprochement) === e.target.value) || null)}>
        <option value="">Choisir…</option>{ecarts.map((p) => <option key={p.id_rapprochement} value={p.id_rapprochement}>{libelle(p)}</option>)}
      </select>
    </Champ>
  );
}
