import { api } from "./api";
import { useAuth } from "./auth.jsx";
import { Alerte, Badge, Carte, Chargement, Kpi, PageTete, Vide, useChargement } from "./ui.jsx";
import { fmtAr, fmtDate } from "./format.js";
import { peutValider } from "./droits.js";
import { useActionsMouvement } from "./actionsMouvement.js";
import PrevisionPayee from "./PrevisionPayee.jsx";
import Justificatif, { AIDE_MANQUANT } from "./Justificatif.jsx";
import { AucunResultat, Filtres, Pagination, Th, useListe, useOptions, useCherche } from "./liste.jsx";

export default function Validations({ rafraichir, cherche, onCherche }) {
  const { user } = useAuth();
  const { donnees, chargement, erreur, recharger } = useChargement(() => api("/mouvements?statut=BROUILLON&limit=200"), [], { intervalle: 60000 });
  const { valider, annuler } = useActionsMouvement(() => { recharger(); rafraichir?.(); });

  const comptes = useOptions(donnees, (m) => [m.compte_libelle, m.compte_libelle]);
  const auteurs = useOptions(donnees, (m) => [m.utilisateur_nom, m.utilisateur_nom]);
  const liste = useListe(donnees, {
    texte: (m) => [m.libelle, m.reference, m.categorie_libelle, m.reference_paiement, Number(m.montant)],
    filtres: { justificatif: (m, v) => (v === "manquant") === !m.justificatif, type: (m, v) => m.type_mouvement === v, compte: (m, v) => m.compte_libelle === v, auteur: (m, v) => m.utilisateur_nom === v },
    date: (m) => m.date_mouvement,
    tris: { date: (m) => m.date_mouvement, libelle: (m) => m.libelle, montant: (m) => Number(m.montant), auteur: (m) => m.utilisateur_nom },
    tri: ["date", "desc"],
  });

  useCherche(cherche, (q) => liste.chercher(q), onCherche);
  if (erreur) return <Alerte ton="ko">{erreur}</Alerte>;
  if (chargement && !donnees) return <Chargement />;
  const rows = donnees || [];
  const somme = (t) => rows.filter((m) => m.type_mouvement === t).reduce((s, m) => s + Number(m.montant), 0);

  return (
    <>
      <PageTete titre="Opérations à valider" sousTitre="Une opération en attente ne modifie pas le solde tant qu'elle n'est pas validée. Sans justificatif, elle ne peut pas l'être." />
      <div className="kpis">
        <Kpi libelle="Opérations en attente" valeur={rows.length} icone="validations" ton="attente" />
        <Kpi libelle="Recettes en attente" valeur={fmtAr(somme("ENCAISSEMENT"))} icone="flecheHaut" ton="ok" />
        <Kpi libelle="Dépenses en attente" valeur={fmtAr(somme("DECAISSEMENT"))} icone="flecheBas" ton="ko" />
      </div>

      <Carte plat>
        {rows.length > 0 && <Filtres liste={liste} recherche="Libellé, référence, montant" periode={{ libelle: "Période" }} champs={[
          { nom: "type", libelle: "Type", options: [["ENCAISSEMENT", "Recettes"], ["DECAISSEMENT", "Dépenses"]] },
          { nom: "compte", libelle: "Compte", options: comptes },
          { nom: "auteur", libelle: "Saisi par", options: auteurs },
          { nom: "justificatif", libelle: "Justificatif", options: [["present", "Présent"], ["manquant", "Manquant"]] },
        ]} />}
        {rows.length >= 200 && <div className="carte-corps texte-doux">Les 200 opérations les plus récentes sont affichées.</div>}
        {rows.length && !liste.nombre ? <AucunResultat liste={liste} /> : rows.length ? (
          <div className="table-defile"><table className="tableau">
            <thead><tr><Th liste={liste} col="date">Date</Th><Th liste={liste} col="libelle">Opération</Th><th>Compte</th><Th liste={liste} col="auteur">Saisi par</Th><Th liste={liste} col="montant" num>Montant</Th><th /></tr></thead>
            <tbody>
              {liste.visibles.map((m) => {
                const ok = peutValider(user, m);
                return (
                  <tr key={m.id_mouvement}>
                    <td>{fmtDate(m.date_mouvement)}</td>
                    <td>{m.libelle}<span className="sous">{m.reference} · {m.categorie_libelle}</span>{m.prevision_liee && <span className="sous prevision-payee">Prévision : <PrevisionPayee m={m} /></span>}<span className="sous"><Justificatif mouvement={m} onJoint={() => { recharger(); rafraichir?.(); }} /></span></td>
                    <td>{m.compte_libelle}</td><td>{m.utilisateur_nom}</td>
                    <td className={`num ${m.type_mouvement === "ENCAISSEMENT" ? "texte-ok" : "texte-ko"}`}>{m.type_mouvement === "ENCAISSEMENT" ? "+" : "−"}{fmtAr(m.montant)}</td>
                    <td className="actions">
                      {ok ? <>
                        <button className="btn btn-lien ko btn-sm" onClick={() => annuler(m, "Refuser")}>Refuser</button>{" "}
                        <button className="btn btn-primaire btn-sm" onClick={() => valider(m)} disabled={!m.justificatif} title={m.justificatif ? undefined : AIDE_MANQUANT}>Valider</button>
                      </> : <Badge ton="attente">Réservé au directeur général</Badge>}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table></div>
        ) : <Vide icone="validations" titre="Tout est à jour" texte="Aucune opération n'attend de validation." />}
        <Pagination liste={liste} />
      </Carte>
    </>
  );
}
