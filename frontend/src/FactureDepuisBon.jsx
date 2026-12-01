import { useState } from "react";
import { api, qs } from "./api";
import { useAuth } from "./auth.jsx";
import { Champ, Modal, Segment, useChargement, useUI } from "./ui.jsx";
import { aujourdhui, fmtAr, fmtDate } from "./format.js";
import { ChampsReelle, joindreApresCreation } from "./FactureReelle.jsx";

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

// Un bon se facture tant qu'il est ouvert, sans facture ni règlement direct (mêmes règles que le serveur).
export const facturable = (c) => c.statut === "OUVERTE" && c.type_commande === "BON_COMMANDE" && Number(c.reste_a_facturer) > 0 && Number(c.montant_facture) === 0 && !c.recette_enregistree;
const numero = (c) => c.numero_document || c.reference;

// Une facture ne peut pas être datée après le paiement prévu du bon : si cette date est passée, on propose celle-ci.
const saisieInitiale = (c) => {
  const prevu = c?.date_paiement_prevue;
  const jour = prevu && prevu < aujourdhui() ? prevu : aujourdhui();
  return { id: c ? String(c.id_commande) : "", date_facture: jour, date_echeance: prevu || jour, montant: c ? c.reste_a_facturer : "",
    ...(c?.location?.mode === "PAR_MOIS" ? { mode: "PAR_MOIS", nb: c.location.nb_mensualites, premiere: c.location.date_premiere_echeance } : { mode: "UNE_FOIS", nb: 3, premiere: "" }) };
};

// Création d'une créance (client) ou d'une dette (fournisseur) à partir d'un bon de commande.
// `commande` : bon déjà choisi (écran des commandes) ; sinon le formulaire propose la liste des bons à facturer.
export default function FactureDepuisBon({ client, commande, onClose, onCreee }) {
  const { peut } = useAuth();
  const ui = useUI();
  const { donnees, chargement, erreur } = useChargement(
    () => (commande ? Promise.resolve([commande]) : api(`/commandes${qs({ sens: client ? "CLIENT" : "FOURNISSEUR" })}`)), []);
  const bons = commande ? [commande] : (donnees || []).filter(facturable);
  const [fact, setFact] = useState(() => saisieInitiale(commande));
  const [err, setErr] = useState("");
  const [envoi, setEnvoi] = useState(false);
  const [reelle, setReelle] = useState({ numero: "", fichier: null });
  const bon = bons.find((c) => String(c.id_commande) === fact.id);
  const nom = client ? "créance" : "dette";
  const piece = commande?.location ? "contrat" : "bon";

  const choisir = (e) => { setErr(""); setReelle({ numero: "", fichier: null }); setFact(saisieInitiale(bons.find((c) => String(c.id_commande) === e.target.value))); };
  const maj = (k) => (e) => setFact({ ...fact, [k]: e.target.value });

  const facturer = async (e) => {
    e.preventDefault(); setErr("");
    if (!bon) { setErr("Choisissez un bon de commande"); return; }
    const cle = client ? "id_client" : "id_fournisseur";
    setEnvoi(true);
    try {
      const creee = await api("/factures", { method: "POST", body: {
        numero_reel: reelle.numero.trim() || null,
        type_facture: client ? "CREANCE" : "DETTE", date_facture: fact.date_facture, date_echeance: fact.mode === "PAR_MOIS" ? ajouterMois(fact.premiere, +fact.nb - 1) : fact.date_echeance, montant: String(fact.montant),
        description: `${bon.location ? "Contrat" : "Commande"} ${numero(bon)}`, [cle]: bon[cle], id_commande: bon.id_commande,
        mode_reglement: fact.mode, nb_mensualites: fact.mode === "PAR_MOIS" ? +fact.nb : null, date_premiere_echeance: fact.mode === "PAR_MOIS" ? fact.premiere : null } });
      ui.succes(bon.location ? "Créance créée à partir du contrat" : client ? "Créance créée à partir de la commande" : "Dette créée à partir de la commande");
      await joindreApresCreation(creee, reelle.fichier, ui); onCreee();
    } catch (ex) { setErr(ex.message); setEnvoi(false); }
  };

  const aucun = !chargement && !erreur && !bons.length;
  return (
    <Modal titre={commande ? `${client ? "Créance" : "Dette"} du ${piece} ${numero(commande)}` : `${client ? "Créance" : "Dette"} à partir d'un bon de commande`}
      sousTitre={bon ? `Reste à facturer : ${fmtAr(bon.reste_a_facturer)}. Cette part sort des prévisions ${commande?.location ? "du contrat" : "de la commande"} et y revient via l'échéance de la facture.` : undefined}
      taille="sm" onClose={onClose} onSubmit={facturer} err={err || erreur} occupe={envoi || !bon} libelleOk={client ? "Créer la créance" : "Créer la dette"}>
      {!commande && (
        <Champ label="Bon de commande" full aide={aucun ? <span className="texte-ko">Aucun bon de commande {client ? "client" : "fournisseur"} à facturer. <a href={client ? "#/commandes" : "#/commandes-achats"}>Ouvrir les commandes</a></span> : "Seuls les bons confirmés, sans facture ni règlement, sont proposés"}>
          <select value={fact.id} onChange={choisir} required autoFocus disabled={!bons.length}>
            <option value="">{chargement ? "Chargement…" : "Choisir…"}</option>
            {bons.map((c) => <option key={c.id_commande} value={c.id_commande}>{`${numero(c)} · ${c.tiers_nom} · ${fmtAr(c.reste_a_facturer)}`}</option>)}
          </select>
        </Champ>
      )}
      {bon && <>
        <div className="full texte-doux">{client ? "Client" : "Fournisseur"} : <b>{bon.tiers_nom}</b> · paiement prévu le {fmtDate(bon.date_paiement_prevue)}{bon.categorie_libelle ? ` · ${bon.categorie_libelle}` : ""}</div>
        {bon.date_paiement_prevue < aujourdhui() && <div className="full texte-ko">La date de paiement prévue est dépassée : la facture est datée de ce jour-là, car son échéance ne peut pas aller au-delà. La {nom} apparaîtra en retard.</div>}
        <Champ label="Date de la facture"><input type="date" value={fact.date_facture} max={bon.date_paiement_prevue} onChange={maj("date_facture")} required /></Champ>
        {peut("gerer") && <div className="full"><Segment valeur={fact.mode} onChange={(v) => setFact({ ...fact, mode: v, premiere: v === "PAR_MOIS" && !fact.premiere ? ajouterMois(fact.date_facture, 1) : fact.premiere })}
          options={[["UNE_FOIS", "En une fois"], ["PAR_MOIS", "Par mois"]]} /></div>}
        {fact.mode === "PAR_MOIS" ? <>
          <Champ label="Nombre de mensualités"><input type="number" min="2" max="60" value={fact.nb} onChange={maj("nb")} required /></Champ>
          <Champ label="Première mensualité le"><input type="date" value={fact.premiere} min={fact.date_facture} onChange={maj("premiere")} required /></Champ>
          {(() => {
            const a = planApercu(fact.montant, +fact.nb, fact.premiere);
            if (!a) return null;
            const trop = a.fin > bon.date_paiement_prevue;
            return <div className={`full ${trop ? "texte-ko" : "texte-doux"}`}>{fact.nb} mensualités de {fmtAr(a.base)}{a.derniere !== a.base ? ` (la dernière : ${fmtAr(a.derniere)})` : ""}, du {fmtDate(a.debut)} au {fmtDate(a.fin)}.{trop ? ` La dernière dépasse la date de paiement prévue du {piece} (${fmtDate(bon.date_paiement_prevue)}).` : ""}</div>;
          })()}
        </> : (
          <Champ label="Date d'échéance" aide={`Paiement partiel possible jusqu'à cette date, au plus tard la date de paiement prévue du ${piece}`}><input type="date" value={fact.date_echeance} min={fact.date_facture} max={bon.date_paiement_prevue} onChange={maj("date_echeance")} required /></Champ>
        )}
        <Champ label={client ? "Montant de la créance (Ar)" : "Montant de la dette (Ar)"} aide={client ? `La créance porte sur la totalité du ${piece}` : "La dette porte sur la totalité du bon de commande"} full><input type="number" min="0.01" max={bon.reste_a_facturer} step="0.01" value={fact.montant} readOnly required /></Champ>
        <ChampsReelle key={bon.id_commande} numero={reelle.numero} onNumero={(numero) => setReelle((x) => ({ ...x, numero }))} onFichier={(fichier) => setReelle((x) => ({ ...x, fichier }))} />
      </>}
    </Modal>
  );
}
