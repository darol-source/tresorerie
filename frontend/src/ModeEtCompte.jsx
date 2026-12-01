import { Champ } from "./ui.jsx";
import { fmtAr } from "./format.js";
import { TYPE_COMPTE } from "./libelles.js";

// Le mode de paiement détermine le type de compte. Même table côté serveur (backend/app/services/modes.py), qui reste l'autorité.
export const TYPE_COMPTE_PAR_MODE = { ESPECES: "CAISSE", VIREMENT: "BANQUE", CHEQUE: "BANQUE", MOBILE_MONEY: "MOBILE_MONEY" };
const NOM = { CAISSE: "caisse", BANQUE: "compte bancaire", MOBILE_MONEY: "compte Mobile Money" };

export const modesDuCompte = (modes, compte) => modes.filter((m) => [undefined, compte?.type_compte].includes(TYPE_COMPTE_PAR_MODE[m.libelle_mode.toUpperCase()]));
const typeAttendu = (modes, idMode) => TYPE_COMPTE_PAR_MODE[(modes.find((m) => String(m.id_mode) === String(idMode))?.libelle_mode || "").toUpperCase()];
export const comptesCompatibles = (comptes, modes, idMode) => {
  const type = typeAttendu(modes, idMode);
  return type ? comptes.filter((c) => c.type_compte === type) : comptes;
};

// Les deux champs, toujours dans cet ordre : le mode de paiement, puis le compte (rempli tout seul s'il n'y a qu'un choix possible).
// valeurs : { id_mode, id_compte } ; onChange reçoit les champs modifiés.
export default function ModeEtCompte({ modes, comptes, valeurs, onChange }) {
  const type = typeAttendu(modes, valeurs.id_mode);
  const possibles = comptesCompatibles(comptes, modes, valeurs.id_mode);
  const choisi = possibles.find((c) => String(c.id_compte) === String(valeurs.id_compte));

  const changerMode = (e) => {
    const id_mode = e.target.value;
    const liste = comptesCompatibles(comptes, modes, id_mode);
    const garde = liste.some((c) => String(c.id_compte) === String(valeurs.id_compte));
    onChange({ id_mode, id_compte: !id_mode ? "" : garde ? valeurs.id_compte : liste.length === 1 ? String(liste[0].id_compte) : "" });
  };

  let aide;
  if (!valeurs.id_mode) aide = "Choisissez d'abord le mode de paiement";
  else if (!possibles.length) aide = <span className="texte-ko">Aucun {NOM[type] || "compte"} actif : créez-le dans Argent, onglet Comptes.</span>;
  else if (choisi) aide = `Solde actuel : ${fmtAr(choisi.solde_actuel)}`;
  else if (valeurs.id_compte && comptes.length) aide = <span className="texte-ko">Le compte précédent ne convient pas à ce mode ou n'est plus actif : choisissez-en un autre.</span>;
  else if (type) aide = `Seuls les comptes de type « ${TYPE_COMPTE[type]} » sont proposés`;

  return (
    <>
      <Champ label="Mode de paiement" full><select value={valeurs.id_mode} onChange={changerMode} required><option value="">Choisir…</option>{modes.map((m) => <option key={m.id_mode} value={m.id_mode}>{m.libelle_mode}</option>)}</select></Champ>
      <Champ label="Compte" aide={aide} full>
        <select value={choisi ? choisi.id_compte : ""} onChange={(e) => onChange({ id_compte: e.target.value })} disabled={!valeurs.id_mode} required>
          <option value="">Choisir…</option>{possibles.map((c) => <option key={c.id_compte} value={c.id_compte}>{c.libelle_compte}</option>)}
        </select>
      </Champ>
    </>
  );
}
