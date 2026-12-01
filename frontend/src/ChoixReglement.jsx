import { api, qs } from "./api";
import { Champ, useChargement } from "./ui.jsx";
import { fmtAr, fmtDate } from "./format.js";

export const cleReglement = (r) => (r.id_commande ? `C${r.id_commande}` : r.id_facture ? `F${r.id_facture}` : "");

// Les champs de l'opération repris du bon ou de la facture choisie.
export const valeursReglement = (p) => ({
  id_commande: p.id_commande, id_facture: p.id_facture, montant: String(Number(p.montant)), resteMax: Number(p.reste),
  tiersNom: p.tiers_nom, id_client: p.id_client ? String(p.id_client) : "", id_fournisseur: p.id_fournisseur ? String(p.id_fournisseur) : "",
  reponse_prevision: null, solder_prevision: null, libelleAuto: p.libelle,
});

// Vente ou achat : le bon de commande enregistré que l'opération règle.
export default function ChoixReglement({ type, categorie, location, idMouvement, valeur, onChoisir }) {
  const { donnees, erreur } = useChargement(() => api(`/mouvements/reglements${qs({ type_mouvement: type, id_categorie: categorie, id_mouvement: idMouvement })}`), [type, categorie, idMouvement]);
  const liste = donnees || [];
  const choisi = liste.find((p) => cleReglement(p) === valeur);
  const vente = type === "ENCAISSEMENT";
  const bons = liste.filter((p) => p.genre === "BON"), factures = liste.filter((p) => p.genre === "FACTURE");

  let aide;
  if (erreur) aide = <span className="texte-ko">{erreur}</span>;
  else if (location && donnees && !liste.some((p) => !p.sans_contrat)) aide = <span className="texte-ko">{liste.length ? "Le contrat signé doit d'abord être joint" : "Aucun contrat de location à encaisser. Enregistrez-le"} dans <a href="#/locations">Location</a>.</span>;
  else if (donnees && !liste.length) aide = <span className="texte-ko">Aucun bon de commande à {vente ? "encaisser" : "régler"} dans cette catégorie. Enregistrez-le (ou confirmez le devis) dans <a href={vente ? "#/commandes" : "#/commandes-achats"}>{vente ? "Ventes" : "Achats"}</a>.</span>;
  else if (choisi && location) aide = choisi.genre === "BON" ? "Le contrat se règle en une fois : son montant est repris et ne se modifie pas." : `Loyer ou paiement partiel, jusqu'à ${fmtAr(choisi.reste)}.`;
  else if (choisi) aide = choisi.genre === "BON" ? "Le bon se règle en une fois : son montant est repris et ne se modifie pas." : `Paiement partiel possible, jusqu'à ${fmtAr(choisi.reste)}.`;
  return (
    <Champ label={location ? "Contrat de location à encaisser" : "Bon de commande à régler"} aide={aide} full>
      <select value={choisi ? valeur : ""} required onChange={(e) => onChoisir(liste.find((p) => cleReglement(p) === e.target.value) || null)}>
        <option value="">{donnees ? "Choisir…" : "Chargement…"}</option>
        {bons.length > 0 && <optgroup label={location ? "Contrats à encaisser en une fois" : "Bons à régler en une fois"}>{bons.map((p) => <option key={cleReglement(p)} value={cleReglement(p)} disabled={p.sans_contrat}>{`${p.numero} · ${p.tiers_nom} · ${fmtAr(p.reste)}${p.sans_contrat ? " · contrat à joindre" : ""}`}</option>)}</optgroup>}
        {factures.length > 0 && <optgroup label={location ? "Contrats payés par créance" : vente ? "Bons payés par créance" : "Bons payés par dette"}>{factures.map((p) => <option key={cleReglement(p)} value={cleReglement(p)} disabled={p.sans_contrat}>{`${p.bon} · ${p.tiers_nom} · reste ${fmtAr(p.reste)} · échéance ${fmtDate(p.date_prevue)}${p.sans_contrat ? " · contrat à joindre" : ""}`}</option>)}</optgroup>}
      </select>
    </Champ>
  );
}
