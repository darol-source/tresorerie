import { useState } from "react";
import { api } from "./api";
import { useAuth } from "./auth.jsx";
import { Alerte, Badge, Carte, Champ, Chargement, MenuActions, Modal, PageTete, Vide, useChargement, useUI } from "./ui.jsx";
import { Icone } from "./icones.jsx";
import { AucunResultat, Filtres, Pagination, Th, useListe, useCherche } from "./liste.jsx";

const CONFIG = {
  client: { chemin: "/clients", nom: "nom_client", id: "id_client", singulier: "client", autre: "fournisseur", lien: "id_fournisseur_lie", creerAutre: "creer-fournisseur" },
  fournisseur: { chemin: "/fournisseurs", nom: "nom_fournisseur", id: "id_fournisseur", singulier: "fournisseur", autre: "client", lien: "id_client_lie", creerAutre: "creer-client" },
};
const vide = () => ({ id: null, nom: "", telephone: "", email: "", adresse: "", aussi: false });

export default function Tiers({ cote, cherche, onCherche }) {
  const { peut } = useAuth();
  const ui = useUI();
  const type = cote === "achats" ? "fournisseur" : "client";
  const c = CONFIG[type];
  const { donnees, chargement, erreur, recharger } = useChargement(() => api(c.chemin), [type]);
  const [form, setForm] = useState(null);
  const [err, setErr] = useState("");
  const rows = donnees || [];
  const liste = useListe(donnees, {
    texte: (r) => [r[c.nom], r.telephone, r.email, r.adresse],
    filtres: {
      statut: (r, v) => r.actif === (v === "actif"),
      contact: (r, v) => (v === "sans_email" ? !r.email : v === "sans_tel" ? !r.telephone : !!r[c.lien]),
    },
    tris: { nom: (r) => r[c.nom], email: (r) => r.email, statut: (r) => (r.actif ? "Actif" : "Inactif") },
    tri: ["nom", "asc"],
  });

  useCherche(cherche, (q) => liste.chercher(q), onCherche);
  const enregistrer = async (e) => {
    e.preventDefault(); setErr("");
    const body = { [c.nom]: form.nom, telephone: form.telephone || null, email: form.email || null, adresse: form.adresse || null };
    try {
      if (form.id) await api(`${c.chemin}/${form.id}`, { method: "PUT", body });
      else {
        const cree = await api(c.chemin, { method: "POST", body });
        if (form.aussi) {
          try { await api(`${c.chemin}/${cree[c.id]}/${c.creerAutre}`, { method: "POST" }); }
          catch (ex) { ui.erreur(`${c.singulier[0].toUpperCase() + c.singulier.slice(1)} créé, mais la fiche ${c.autre} n'a pas pu l'être : ${ex.message}`); setForm(null); recharger(); return; }
        }
      }
      ui.succes(form.id ? "Modifications enregistrées" : form.aussi ? `${c.singulier[0].toUpperCase() + c.singulier.slice(1)} et ${c.autre} créés` : `${c.singulier[0].toUpperCase() + c.singulier.slice(1)} créé`); setForm(null); recharger();
    } catch (ex) { setErr(ex.message); }
  };

  const desactiver = async (r) => {
    const ok = await ui.confirmer({ titre: `Désactiver « ${r[c.nom]} » ?`, libelleOk: "Désactiver", danger: true, message: "Il ne pourra plus être choisi pour de nouvelles factures. L'historique est conservé." });
    if (!ok) return;
    try { await api(`${c.chemin}/${r[c.id]}/desactiver`, { method: "PUT" }); ui.succes("Désactivé"); recharger(); } catch (ex) { ui.erreur(ex.message); }
  };

  const aussiAutre = async (r) => {
    try { await api(`${c.chemin}/${r[c.id]}/${c.creerAutre}`, { method: "POST" }); ui.succes(`Fiche ${c.autre} créée et reliée`); recharger(); } catch (ex) { ui.erreur(ex.message); }
  };
  const delier = async (r) => {
    const ok = await ui.confirmer({ titre: `Délier « ${r[c.nom]} » ?`, libelleOk: "Délier", message: `Les deux fiches (client et fournisseur) sont conservées avec leur historique ; elles ne seront simplement plus reliées.` });
    if (!ok) return;
    const idClient = type === "client" ? r.id_client : r.id_client_lie;
    try { await api(`/clients/${idClient}/delier-fournisseur`, { method: "PUT" }); ui.succes("Lien supprimé"); recharger(); } catch (ex) { ui.erreur(ex.message); }
  };

  const sansEmail = type === "client" ? rows.filter((r) => r.actif && !r.email).length : 0;

  return (
    <>
      <PageTete titre={type === "client" ? "Clients" : "Fournisseurs"} sousTitre="Tiers associés aux factures, aux recettes et aux dépenses. Un tiers peut être à la fois client et fournisseur."
        actions={peut("gerer") && <button className="btn btn-primaire" onClick={() => { setErr(""); setForm(vide()); }}><Icone nom="plus" />Nouveau {c.singulier}</button>} />
      {sansEmail > 0 && <Alerte ton="info">{sansEmail} client(s) sans adresse e-mail : ils ne recevront pas de rappels automatiques.</Alerte>}
      {erreur && <Alerte ton="ko">{erreur}</Alerte>}
      <Carte plat>
        {rows.length > 0 && <Filtres liste={liste} recherche="Nom, téléphone, e-mail, adresse" champs={[
          { nom: "statut", libelle: "Statut", options: [["actif", "Actifs"], ["inactif", "Inactifs"]] },
          { nom: "contact", libelle: "Particularité", tous: "Toutes", options: [["sans_email", "Sans e-mail"], ["sans_tel", "Sans téléphone"], ["lie", `Aussi ${c.autre}`]] },
        ]} />}
        {chargement && !donnees ? <div className="carte-corps"><Chargement /></div> : rows.length && !liste.nombre ? <AucunResultat liste={liste} /> : rows.length ? (
          <div className="table-defile"><table className="tableau">
            <thead><tr><Th liste={liste} col="nom">Nom</Th><th>Téléphone</th><Th liste={liste} col="email">E-mail</Th><th>Adresse</th><Th liste={liste} col="statut">Statut</Th><th /></tr></thead>
            <tbody>{liste.visibles.map((r) => (
              <tr key={r[c.id]} style={{ opacity: r.actif ? 1 : 0.55 }}>
                <td><b>{r[c.nom]}</b>{r[c.lien] && <> <Badge ton="info">Aussi {c.autre}</Badge></>}</td><td>{r.telephone || <span className="texte-doux">—</span>}</td>
                <td>{r.email || (type === "client" ? <Badge ton="attente">Non renseigné</Badge> : <span className="texte-doux">—</span>)}</td>
                <td>{r.adresse || <span className="texte-doux">—</span>}</td>
                <td><Badge ton={r.actif ? "ok" : "neutre"}>{r.actif ? "Actif" : "Inactif"}</Badge></td>
                <td className="actions">{peut("gerer") && r.actif && <>
                  <button className="btn btn-lien btn-sm" onClick={() => { setErr(""); setForm({ id: r[c.id], nom: r[c.nom], telephone: r.telephone || "", email: r.email || "", adresse: r.adresse || "" }); }}>Modifier</button>
                  <MenuActions actions={[
                    r[c.lien] ? { libelle: "Délier les deux fiches", onClick: () => delier(r) } : { libelle: `Créer aussi la fiche ${c.autre}`, onClick: () => aussiAutre(r) },
                    { libelle: "Désactiver", danger: true, onClick: () => desactiver(r) },
                  ]} /></>}</td>
              </tr>
            ))}</tbody>
          </table></div>
        ) : <Vide icone="tiers" titre={`Aucun ${c.singulier}`} />}
        <Pagination liste={liste} />
      </Carte>

      {form && (
        <Modal titre={form.id ? `Modifier le ${c.singulier}` : `Nouveau ${c.singulier}`} onClose={() => setForm(null)} onSubmit={enregistrer} err={err}>
          <Champ label="Nom" full><input value={form.nom} onChange={(e) => setForm({ ...form, nom: e.target.value })} required autoFocus /></Champ>
          <Champ label="Téléphone"><input value={form.telephone} onChange={(e) => setForm({ ...form, telephone: e.target.value })} /></Champ>
          <Champ label="E-mail" aide={type === "client" ? "Nécessaire pour les rappels de paiement" : undefined}><input type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></Champ>
          <Champ label="Adresse" full><input value={form.adresse} onChange={(e) => setForm({ ...form, adresse: e.target.value })} /></Champ>
          {!form.id && <label className="full" style={{ display: "flex", alignItems: "flex-start", gap: 8 }}>
            <input type="checkbox" checked={!!form.aussi} onChange={(e) => setForm({ ...form, aussi: e.target.checked })} style={{ marginTop: 3 }} />
            <span><b>Est aussi {c.autre}</b><span className="sous">Crée en même temps la fiche {c.autre} avec les mêmes coordonnées et relie les deux. Les créances restent sur le client, les dettes sur le fournisseur.</span></span></label>}
        </Modal>
      )}
    </>
  );
}
