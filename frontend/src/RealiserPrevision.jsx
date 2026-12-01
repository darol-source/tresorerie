import { useState } from "react";
import { api, qs } from "./api";
import { Alerte, Champ, Chargement, Modal, useChargement, useUI } from "./ui.jsx";
import { fmtAr, fmtDate } from "./format.js";
import { QuestionReste } from "./ChoixPrevision.jsx";

const LIMITE = 500;
const centimes = (n) => Math.round(Number(n) * 100);

// Relie une prévision à l'opération validée qui l'a réalisée : elle sort alors du solde prévisionnel.
export default function RealiserPrevision({ prevision: p, onClose, onFait }) {
  const ui = useUI();
  const encaissement = p.type_prevision === "ENCAISSEMENT";
  const type = encaissement ? "encaissement" : "décaissement";
  const [choix, setChoix] = useState("");
  const [solder, setSolder] = useState(null); // paiement inférieur : soldée, ou il reste un montant
  const [err, setErr] = useState("");
  const [occupe, setOccupe] = useState(false);

  const { donnees, chargement, erreur } = useChargement(async () => {
    const [operations, realisees] = await Promise.all([
      api(`/mouvements${qs({ type_mouvement: p.type_prevision, statut: "VALIDE", limit: LIMITE })}`),
      api("/previsions?statut=REALISE"),
    ]);
    const prises = new Set(realisees.map((r) => r.id_mouvement)); // une opération ne réalise qu'une prévision
    const ecartMontant = (m) => Math.abs(centimes(m.montant) - centimes(p.montant));
    const ecartDate = (m) => Math.abs(Date.parse(m.date_mouvement) - Date.parse(p.date_prevue));
    return {
      libres: operations.filter((m) => !prises.has(m.id_mouvement))
        .sort((a, b) => ecartMontant(a) - ecartMontant(b) || ecartDate(a) - ecartDate(b)),
      tronquee: operations.length >= LIMITE,
    };
  }, [p.id_prevision]);

  const libres = donnees?.libres || [];
  const mv = libres.find((m) => String(m.id_mouvement) === choix);
  const ecart = mv ? (centimes(mv.montant) - centimes(p.montant)) / 100 : 0;

  const realiser = async (e) => {
    e.preventDefault(); setErr("");
    if (!mv) { setErr("Choisissez l'opération qui réalise cette prévision"); return; }
    if (ecart < 0 && solder === null) { setErr("Indiquez ce que devient la différence"); return; }
    setOccupe(true);
    try {
      await api(`/previsions/${p.id_prevision}/realiser`, { method: "POST", body: { id_mouvement: mv.id_mouvement, solder: ecart < 0 ? solder : true } });
      ui.succes("Prévision réalisée"); onFait();
    } catch (ex) { setErr(ex.message); setOccupe(false); }
  };

  return (
    <Modal titre="Réaliser la prévision" sousTitre={`${p.libelle} · ${fmtAr(p.montant)} prévus le ${fmtDate(p.date_prevue)}`}
      onClose={onClose} err={err || erreur} occupe={occupe || chargement}
      onSubmit={chargement || libres.length ? realiser : undefined}
      libelleOk={ecart > 0 ? "Réaliser malgré l'écart" : "Réaliser"}>
      {chargement ? <div className="full"><Chargement lignes={2} /></div> : libres.length ? <>
        <Champ label="Opération validée" full
          aide={`Les montants les plus proches sont proposés en premier.${donnees.tronquee ? ` Recherche limitée aux ${LIMITE} opérations les plus récentes.` : ""}`}>
          <select value={choix} onChange={(e) => { setChoix(e.target.value); setSolder(null); setErr(""); }} autoFocus>
            <option value="">Choisir un {type}…</option>
            {libres.map((m) => <option key={m.id_mouvement} value={m.id_mouvement}>{fmtDate(m.date_mouvement)} · {m.libelle} · {fmtAr(m.montant)} ({m.reference})</option>)}
          </select>
        </Champ>
        {ecart !== 0 && <div className="full">
          <Alerte><span><b>Montant différent :</b> l'opération est de {fmtAr(mv.montant)}, soit {fmtAr(Math.abs(ecart))} {ecart > 0 ? "de plus" : "de moins"} que prévu.</span></Alerte>
          <QuestionReste nom="reste-realiser" prevu={p.montant} paye={mv.montant} valeur={solder} onChange={(v) => { setSolder(v); setErr(""); }} />
        </div>}
      </> : !erreur && (
        <p className="full texte-doux">Aucun {type} validé n'est disponible. Saisissez l'opération et faites-la valider, puis revenez réaliser la prévision.</p>
      )}
    </Modal>
  );
}
