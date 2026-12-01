import { useState } from "react";
import { api } from "./api";
import { useAuth } from "./auth.jsx";
import { Alerte, Badge, Carte, Champ, Chargement, Modal, Onglets, PageTete, Vide, useChargement, useUI } from "./ui.jsx";
import { Icone } from "./icones.jsx";
import { AucunResultat, Filtres, Pagination, Th, useListe } from "./liste.jsx";

export default function Categories() {
  const { peut } = useAuth();
  const ui = useUI();
  const { donnees, chargement, erreur, recharger } = useChargement(() => api("/categories"), []);
  const [nature, setNature] = useState("RECETTE");
  const [form, setForm] = useState(null);
  const [err, setErr] = useState("");

  const liste = useListe((donnees || []).filter((c) => c.nature === nature), {
    texte: (c) => [c.libelle_categorie, c.description],
    filtres: {
      statut: (c, v) => c.actif === (v === "actif"),
      regle: (c, v) => (v === "bon" ? c.exige_bon_commande : v === "reglement" ? c.reservee_reglement : !c.exige_bon_commande && !c.reservee_reglement),
    },
    tris: { nom: (c) => c.libelle_categorie, statut: (c) => (c.actif ? "Active" : "Inactive") },
    tri: ["nom", "asc"],
  });

  if (erreur) return <Alerte ton="ko">{erreur}</Alerte>;
  if (chargement && !donnees) return <Chargement />;
  const toutes = donnees || [];
  const rows = toutes.filter((c) => c.nature === nature);

  const enregistrer = async (e) => {
    e.preventDefault(); setErr("");
    const body = { libelle_categorie: form.libelle_categorie, nature: form.nature, description: form.description || null, exige_bon_commande: !!form.exige_bon_commande && !form.reservee_reglement, reservee_reglement: !!form.reservee_reglement };
    try {
      if (form.id) await api(`/categories/${form.id}`, { method: "PUT", body });
      else await api("/categories", { method: "POST", body });
      ui.succes(form.id ? "Catégorie modifiée" : "Catégorie créée"); setForm(null); recharger();
    } catch (ex) { setErr(ex.message); }
  };

  const desactiver = async (c) => {
    const ok = await ui.confirmer({ titre: `Désactiver « ${c.libelle_categorie} » ?`, libelleOk: "Désactiver", danger: true,
      message: "Elle ne sera plus proposée pour les nouvelles opérations. Les opérations existantes ne changent pas." });
    if (!ok) return;
    try { await api(`/categories/${c.id_categorie}/desactiver`, { method: "PUT" }); ui.succes("Catégorie désactivée"); recharger(); }
    catch (ex) { ui.erreur(ex.message); }
  };

  return (
    <>
      <PageTete titre="Catégories" sousTitre="Elles classent les recettes et les dépenses et alimentent les budgets et les rapports."
        actions={peut("gerer") && <button className="btn btn-primaire" onClick={() => { setErr(""); setForm({ id: null, libelle_categorie: "", nature, description: "", exige_bon_commande: false, reservee_reglement: false }); }}><Icone nom="plus" />Nouvelle catégorie</button>} />
      <Onglets valeur={nature} onChange={(n) => { setNature(n); liste.effacer(); }} options={[["RECETTE", "Recettes", toutes.filter((c) => c.nature === "RECETTE" && c.actif).length], ["DEPENSE", "Dépenses", toutes.filter((c) => c.nature === "DEPENSE" && c.actif).length]]} />
      <Carte plat>
        {rows.length > 0 && <Filtres liste={liste} recherche="Nom, description" champs={[
          { nom: "statut", libelle: "Statut", options: [["actif", "Actives"], ["inactif", "Inactives"]] },
          { nom: "regle", libelle: "Usage", options: [["libre", "Libre"], ["bon", "Bon de commande exigé"], ["reglement", "Règlement de facture"]] },
        ]} />}
        {rows.length && !liste.nombre ? <AucunResultat liste={liste} /> : rows.length ? (
          <div className="table-defile"><table className="tableau">
            <thead><tr><Th liste={liste} col="nom">Catégorie</Th><th>Description</th><Th liste={liste} col="statut">Statut</Th><th /></tr></thead>
            <tbody>{liste.visibles.map((c) => (
              <tr key={c.id_categorie} style={{ opacity: c.actif ? 1 : 0.55 }}>
                <td><b>{c.libelle_categorie}</b>{c.locative && <> <Badge ton="info">Location · contrat exigé</Badge></>}{c.exige_bon_commande && !c.locative && <> <Badge ton="info">{c.nature === "DEPENSE" ? "Achat" : "Vente"} · bon de commande exigé</Badge></>}{c.reservee_reglement && <> <Badge ton="attente">Règlement de facture</Badge></>}</td><td>{c.description || <span className="texte-doux">—</span>}</td>
                <td><Badge ton={c.actif ? "ok" : "neutre"}>{c.actif ? "Active" : "Inactive"}</Badge></td>
                <td className="actions">{peut("gerer") && c.actif && <>
                  <button className="btn btn-lien btn-sm" onClick={() => { setErr(""); setForm({ id: c.id_categorie, libelle_categorie: c.libelle_categorie, nature: c.nature, description: c.description || "", exige_bon_commande: !!c.exige_bon_commande, reservee_reglement: !!c.reservee_reglement, locative: !!c.locative }); }}>Modifier</button>
                  <button className="btn btn-lien ko btn-sm" onClick={() => desactiver(c)}>Désactiver</button></>}</td>
              </tr>
            ))}</tbody>
          </table></div>
        ) : <Vide icone="categories" titre="Aucune catégorie" texte="Créez-en une pour classer vos opérations." />}
        <Pagination liste={liste} />
      </Carte>

      {form && (
        <Modal titre={form.id ? "Modifier la catégorie" : "Nouvelle catégorie"} taille="sm" onClose={() => setForm(null)} onSubmit={enregistrer} err={err}>
          <Champ label="Nom" full><input value={form.libelle_categorie} onChange={(e) => setForm({ ...form, libelle_categorie: e.target.value })} required autoFocus /></Champ>
          <Champ label="Nature" full>
            <select value={form.nature} onChange={(e) => setForm({ ...form, nature: e.target.value })} disabled={!!form.id}><option value="RECETTE">Recette</option><option value="DEPENSE">Dépense</option></select>
          </Champ>
          <Champ label="Description (facultative)" full><input value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} maxLength={255} /></Champ>
          {form.locative ? <p className="full texte-doux">Catégorie de la section Location : ses recettes exigent un contrat. Seuls son nom et sa description changent.</p> : <>
          <label className="full" style={{ display: "flex", alignItems: "flex-start", gap: 8 }}>
            <input type="checkbox" checked={!!form.reservee_reglement} onChange={(e) => setForm({ ...form, reservee_reglement: e.target.checked, exige_bon_commande: e.target.checked ? false : form.exige_bon_commande })} style={{ marginTop: 3 }} />
            <span><b>Réservée au règlement d'une facture</b><span className="sous">Pour « Encaissement de créance », « Régularisation de dette »… Utilisable seulement avec Encaisser / Payer sur une facture : interdite dans les prévisions et les recettes ou dépenses saisies à la main, car les créances et dettes sont déjà comptées dans les prévisions.</span></span></label>
          {!form.reservee_reglement && <label className="full" style={{ display: "flex", alignItems: "flex-start", gap: 8 }}>
            <input type="checkbox" checked={!!form.exige_bon_commande} onChange={(e) => setForm({ ...form, exige_bon_commande: e.target.checked })} style={{ marginTop: 3 }} />
            <span><b>{form.nature === "DEPENSE" ? "Catégorie d'achat" : "Catégorie de vente"} : exige un bon de commande</b><span className="sous">Pour les achats (matériel…) ou les ventes : seule cette sorte de catégorie peut être choisie sur un bon de commande, et une opération n'y est acceptée que si elle règle une dette ou une créance issue d'un bon, ou le bon lui-même : choisi dans le formulaire de recette ou de dépense, ou via « Décaisser » / « Encaisser » sur le bon. Les dettes directes (électricité, loyer…) utilisent les autres catégories.</span></span></label>}
          </>}
        </Modal>
      )}
    </>
  );
}
