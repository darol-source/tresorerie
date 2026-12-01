import { useEffect, useState } from "react";
import { adresseFichier } from "./api";
import { Chargement, Modal } from "./ui.jsx";
import { Icone } from "./icones.jsx";
import { ApercuPdf } from "./ImportBon.jsx";

const EXTENSIONS = { "application/pdf": "pdf", "image/png": "png", "image/jpeg": "jpg" };

// Consultation d'un document justificatif joint (bon de commande, facture réelle).
export default function DocumentJoint({ chemin, numero, sousTitre, onClose }) {
  const [doc, setDoc] = useState(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    let actif = true, url = null;
    adresseFichier(chemin)
      .then((d) => { url = d.url; if (actif) setDoc(d); else URL.revokeObjectURL(d.url); })
      .catch((e) => { if (actif) setErr(e.message); });
    return () => { actif = false; if (url) URL.revokeObjectURL(url); };
  }, [chemin]);
  const fichier = doc && `${numero.replace(/[^\w.-]+/g, "_")}.${EXTENSIONS[doc.type] || "pdf"}`;
  return (
    <Modal titre={`Document ${numero}`} sousTitre={sousTitre} taille="lg" onClose={onClose} err={err} sansChamps
      pied={doc && <a className="btn btn-primaire" href={doc.url} download={fichier}><Icone nom="telecharger" taille={15} />Télécharger</a>}>
      {doc ? <ApercuPdf adresse={doc.url} /> : !err && <Chargement />}
    </Modal>
  );
}
