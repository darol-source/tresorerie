import { useState } from "react";
import { api } from "./api";
import { Champ, Modal, useUI } from "./ui.jsx";
import { fmtAr } from "./format.js";
import { TAILLE_MAX } from "./ImportBon.jsx";

export const joindreFacture = (idFacture, fichier) => {
  const form = new FormData(); form.append("fichier", fichier);
  return api(`/factures/${idFacture}/document`, { method: "POST", form });
};

// La facture est déjà créée : un échec d'envoi du document ne doit pas faire croire le contraire.
export async function joindreApresCreation(facture, fichier, ui) {
  if (!fichier) return;
  try { await joindreFacture(facture.id_facture, fichier); }
  catch (ex) { ui.erreur(`La facture est enregistrée, mais le document n'a pas été joint (${ex.message}). Utilisez « Renseigner la facture réelle » dans le menu de la ligne.`); }
}

// Les deux champs facultatifs de la facture réelle.
export function ChampsReelle({ numero, onNumero, onFichier, avecDocument = true }) {
  const [trop, setTrop] = useState(false);
  return (
    <>
      <Champ label="N° de la facture réelle (facultatif)" aide="Celui écrit sur la facture ; vous pourrez le saisir plus tard" full>
        <input value={numero} onChange={(e) => onNumero(e.target.value)} maxLength={60} />
      </Champ>
      {avecDocument && (
        <Champ label="Document de la facture (facultatif)" full
          aide={trop ? <span className="texte-ko">Fichier trop volumineux (5 Mo maximum) : il n'est pas retenu.</span> : "PDF, JPG ou PNG, 5 Mo maximum"}>
          <input type="file" accept=".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png" onChange={(e) => {
            const f = e.target.files?.[0] || null, gros = !!f && f.size > TAILLE_MAX;
            setTrop(gros); if (gros) e.target.value = ""; onFichier(gros ? null : f);
          }} />
        </Champ>
      )}
    </>
  );
}

// Saisir ou corriger la facture réelle d'une créance ou d'une dette déjà enregistrée.
export default function ModalFactureReelle({ facture, onClose, onEnregistre }) {
  const ui = useUI();
  const [numero, setNumero] = useState(facture.numero_reel || "");
  const [fichier, setFichier] = useState(null);
  const [err, setErr] = useState("");
  const [occupe, setOccupe] = useState(false);
  const enregistrer = async (e) => {
    e.preventDefault(); setErr(""); setOccupe(true);
    try {
      await api(`/factures/${facture.id_facture}/numero-reel`, { method: "PUT", body: { numero_reel: numero.trim() || null } });
      if (fichier) await joindreFacture(facture.id_facture, fichier);
      ui.succes("Facture réelle enregistrée"); onEnregistre();
    } catch (ex) { setErr(ex.message); setOccupe(false); }
  };
  return (
    <Modal titre="Facture réelle" sousTitre={`${facture.reference} · ${facture.tiers_nom} · ${fmtAr(facture.montant)}`} taille="sm" onClose={onClose} onSubmit={enregistrer} err={err} occupe={occupe}>
      <ChampsReelle numero={numero} onNumero={setNumero} onFichier={setFichier} avecDocument={!facture.a_document} />
      {facture.a_document && <div className="full texte-doux">Un document est déjà joint : il ne se remplace pas.</div>}
    </Modal>
  );
}
