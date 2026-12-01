import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import App, { PAGES, SECTIONS } from "../App.jsx";
import { UIProvider } from "../ui.jsx";

/* ---------------------------------------------------------------- données simulées */
const u = (role, id = 1) => ({ id_utilisateur: id, nom: "Admin", prenom: "Super", email: "a@b.mg", actif: true, id_role: 1, role_libelle: role });
const mv = (id, type, statut, montant) => ({
  id_mouvement: id, reference: `REF-${id}`, date_mouvement: "2026-11-09", libelle: `Opération ${id}`, montant, type_mouvement: type, statut,
  piece_justificative: "p.pdf", justificatif: "PIECE", id_compte: 1, id_categorie: 1, id_mode: 1, id_utilisateur: 1, id_client: null, id_fournisseur: null, id_validateur: null,
  id_facture: null, date_validation: null, motif_annulation: null, date_creation: "2026-11-09T08:00:00", compte_libelle: "Caisse principale",
  categorie_libelle: "Ventes", mode_libelle: "ESPECES", utilisateur_nom: "Super Admin",
});
const comptes = [
  { id_compte: 1, libelle_compte: "Caisse principale", type_compte: "CAISSE", numero_compte: null, banque: null, devise: "MGA", solde_initial: 5000000, seuil_minimum: 500000, date_ouverture: "2026-01-01", actif: true, solde_actuel: 6200000, solde_faible: false },
  { id_compte: 2, libelle_compte: "Compte BNI", type_compte: "BANQUE", numero_compte: "123", banque: "BNI", devise: "MGA", solde_initial: 800000, seuil_minimum: 1000000, date_ouverture: "2026-01-01", actif: true, solde_actuel: 300000, solde_faible: true },
];
const facture = { id_facture: 1, reference: "FAC-C-1", type_facture: "CREANCE", date_facture: "2026-10-01", date_echeance: "2026-10-15", montant: 1000000, description: null, annulee: false, id_client: 1, id_fournisseur: null, tiers_nom: "Client Alpha", montant_paye: 400000, reste: 600000, statut_paiement: "PARTIELLE", jours_retard: 25, en_retard: true };
const bloc = { total_facture: 1000000, total_paye: 400000, reste: 600000, taux: 40, nombre_en_retard: 1, montant_en_retard: 600000, tiers: [] };
const rapprochement = { id_rapprochement: 1, id_compte: 1, compte_libelle: "Caisse principale", date_rapprochement: "2026-11-09", solde_reference: 6199500, solde_comptable: 6200000, ecart: -500, statut: "EN_COURS", commentaire: null, anomalie: true };

const DONNEES = {
  "GET /dashboard": { solde_total: 6500000, total_recettes: 2000000, total_depenses: 700000, variation_nette: 1300000, taux_depenses: 35, recettes_jour: 0, depenses_jour: 0, recettes_mois: 2000000, depenses_mois: 700000,
    soldes_comptes: [{ id_compte: 1, libelle: "Caisse principale", type: "CAISSE", solde: 6200000, seuil_minimum: 500000, solde_faible: false }, { id_compte: 2, libelle: "Compte BNI", type: "BANQUE", solde: 300000, seuil_minimum: 1000000, solde_faible: true }],
    recettes_par_categorie: [{ categorie: "Ventes", montant: 2000000, pourcentage: 100 }], depenses_par_categorie: [{ categorie: "Achats", montant: 700000, pourcentage: 100 }],
    evolution: [{ mois: "2026-10", recettes: 1000000, depenses: 300000, solde: 5700000 }, { mois: "2026-11", recettes: 1000000, depenses: 400000, solde: 6500000 }],
    dernieres_transactions: [mv(1, "ENCAISSEMENT", "VALIDE", 2000000)], operations_en_attente: 2, total_creances: 600000, total_dettes: 0, position_nette: 600000, alertes: ["Solde faible sur le compte Compte BNI"] },
  "GET /dashboard/decisionnel": { date: "2026-11-12", devise: "MGA", comptes_exclus_devise: [],
    indicateurs: { solde_total: 6500000, solde_il_y_a_30j: 6000000, seuil_total: 1500000, marge: 5000000, depense_mensuelle: 700000, autonomie_mois: 9.3, recettes_mois: 2000000, depenses_mois: 700000, resultat_mois: 1300000, recettes_mois_prec: 1000000, depenses_mois_prec: 400000, resultat_mois_prec: 600000 },
    tendance: [{ date: "2026-10-13", solde: 6000000 }, { date: "2026-11-12", solde: 6500000 }],
    projection: { horizon: 90, seuil: 1500000, bas: { date: "2026-12-01", montant: 5000000 }, bas_prudent: { date: "2026-12-01", montant: 4000000 }, premier_risque: null, solde_30j: 7000000, solde_30j_prudent: 6000000,
      points: [{ date: "2026-11-18", attendu: 6800000, prudent: 6200000, encaissements: 600000, decaissements: 300000 }] },
    comptes: [{ id_compte: 1, libelle: "Caisse principale", type: "CAISSE", solde: 6200000, seuil_minimum: 500000 }, { id_compte: 2, libelle: "Compte BNI", type: "BANQUE", solde: 300000, seuil_minimum: 1000000 }],
    decisions: [{ niveau: "attention", titre: "Relancer 600 000 Ar de créances en retard", detail: "1 client(s).", page: "factures", action: "Voir les créances" }],
    mois: [{ mois: "2026-10", recettes: 1000000, depenses: 300000, solde: 5700000 }, { mois: "2026-11", recettes: 1000000, depenses: 400000, solde: 6500000 }],
    rythme: [{ jour: 1, recettes: 0, depenses: 100000, recettes_prec: 0, depenses_prec: 50000 }],
    periode: { cle: "mois", debut: "2026-11-01", fin: "2026-11-12", debut_prec: "2026-10-01", fin_prec: "2026-10-12" },
    categories: { depenses: [{ categorie: "Achats", montant: 700000, precedent: 400000 }], recettes: [{ categorie: "Ventes", montant: 2000000, precedent: 1000000 }] },
    tiers: { clients: [{ nom: "Client Alpha", montant: 2000000, part: 100 }], fournisseurs: [] },
    creances: { reste: 600000, en_retard: 600000, taux: 40, nombre_tiers_en_retard: 1, anciennete: [{ tranche: "1 à 30 j", montant: 600000 }], retards: [{ tiers: "Client Alpha", montant: 600000, jours: 12 }] },
    dettes: { reste: 0, en_retard: 0, taux: null, nombre_tiers_en_retard: 0, anciennete: [], retards: [] },
    budgets: [{ libelle: "Achats", budget: 500000, reel: 700000, engage: 700000, etat: "DEPASSE", risque: false, taux: 140, taux_engage: 140, temps_ecoule: 40, fin: "2026-11-30" }],
    dernieres_transactions: [mv(1, "ENCAISSEMENT", "VALIDE", 2000000)] },
  "GET /previsions/doublons": [],
  "GET /mouvements": [mv(1, "ENCAISSEMENT", "VALIDE", 2000000), mv(2, "DECAISSEMENT", "BROUILLON", 700000), mv(3, "DECAISSEMENT", "BROUILLON", 100000)],
  "GET /comptes": comptes,
  "GET /categories": [{ id_categorie: 1, libelle_categorie: "Ventes", nature: "RECETTE", description: null, actif: true }, { id_categorie: 2, libelle_categorie: "Achats", nature: "DEPENSE", description: "Marchandises", actif: true }, { id_categorie: 3, libelle_categorie: "Écart de rapprochement : manquant", nature: "DEPENSE", description: null, actif: true }],
  "GET /modes-paiement": [{ id_mode: 1, libelle_mode: "ESPECES" }],
  "GET /clients": [{ id_client: 1, nom_client: "Client Alpha", telephone: null, email: null, adresse: null, actif: true }],
  "GET /fournisseurs": [{ id_fournisseur: 1, nom_fournisseur: "Fournisseur Beta", telephone: "034", email: "f@x.mg", adresse: null, actif: true }],
  "GET /transferts": [{ id_transfert: 1, reference: "TRF-1", date_transfert: "2026-11-09", montant: 1000000, motif: "Dépôt en banque", statut: "VALIDE", id_compte_source: 1, id_compte_destination: 2, id_utilisateur: 1, motif_annulation: null, source_libelle: "Caisse principale", destination_libelle: "Compte BNI" }],
  "GET /factures": [facture],
  "GET /factures/synthese": { creances: bloc, dettes: { ...bloc, total_facture: 0, total_paye: 0, reste: 0, taux: null, nombre_en_retard: 0, montant_en_retard: 0 }, position_nette: 600000 },
  "GET /budgets": [{ id_budget: 1, id_categorie: 2, categorie_libelle: "Achats", montant_previsionnel: 1000000, periode: "MENSUEL", date_debut: "2026-11-01", date_fin: "2026-11-30", actif: true, depenses_reelles: 1200000, budget_restant: -200000, taux_consommation: 120, depassement: 200000, ecart: -200000, etat: "DEPASSE" }],
  "GET /previsions/solde": { solde_actuel: 6500000, seuil_total: 1500000, jusqua: "2026-12-09", granularite: "mois", locations: { total: 200000, lignes: [{ date: "2026-12-06", montant: 200000, nature: "LOYER", numero: "CTR-2026-009", client: "Client Alpha", objet: "Chariot", projet: false, comptee: true, en_retard: false, sans_contrat: false }] }, total_encaissements: 1100000, total_decaissements: 300000, solde_previsionnel: 7300000, periodes: [{ periode: "2026-11", encaissements: 1100000, decaissements: 300000, solde_previsionnel: 7300000, risque: null }, { periode: "2026-12", encaissements: 0, decaissements: 9000000, solde_previsionnel: -1700000, risque: "NEGATIF" }], periodes_a_risque: 1 },
  "GET /previsions": [{ id_prevision: 1, type_prevision: "ENCAISSEMENT", date_prevue: "2026-11-20", montant: 500000, libelle: "Vente attendue", id_categorie: null, id_compte: null, statut: "PREVU", id_mouvement: null }],
  "GET /previsions-recurrentes": [{ id_recurrence: 1, libelle: "Salaires du personnel", type_prevision: "DECAISSEMENT", montant: 900000, id_categorie: null, categorie_libelle: null, frequence: "MENSUEL",
    jour_du_mois: 28, date_debut: "2026-01-01", date_fin: null, actif: true, nb_a_venir: 12, prochaine_date: "2026-12-28" }],
  "GET /previsions/realisation": { debut: "2026-11-01", fin: "2026-11-30", recettes: { prevu: 500000, reel: 250000, ecart: -250000, taux_realisation: 50 }, depenses: { prevu: 0, reel: 700000, ecart: 700000, taux_realisation: null } },
  "GET /rapprochements": [rapprochement],
  "GET /rapprochements/ecarts": [{ id_rapprochement: 1, id_compte: 1, compte_libelle: "Caisse principale", compte_actif: true, date_rapprochement: "2026-11-09", date_mouvement: "2026-11-09", ecart: -5000, montant: 5000,
    type_mouvement: "DECAISSEMENT", id_categorie: 3, id_mode: 1, libelle: "Régularisation de l'écart du rapprochement n°1 (Caisse principale)", reference_paiement: "AJUST-R1", commentaire: null }],
  "GET /a-traiter": { total: 3, groupes: [
    { cle: "dettes", titre: "Dettes à payer", aide: "En retard ou à échéance sous 7 jours.", page: "factures-achats", compte: true, nombre: 3, montant: 90000, elements: [{ titre: "Fournisseur Bêta", detail: "FAC-D-1 · à échéance", montant: 90000, date: "2026-11-12", cherche: "FAC-D-1", retard: false }] },
  ] },
  "GET /recherche": [{ type: "Créance", titre: "Client Alpha", detail: "FAC-C-1", page: "factures", cherche: "FAC-C-1", montant: 1000000, date: "2026-11-20" }],
  "GET /rapprochements/1": { rapprochement, lignes_releve: [], releve_non_rapproche: [{ date: "2026-11-09", libelle: "Frais inconnus", montant: -1234 }], operations_non_rapprochees: [{ type: "MOUVEMENT", id: 1, date: "2026-11-09", reference: "REF-1", libelle: "Opération 1", montant: 2000000 }], nombre_non_rapprochees: 2 },
  "GET /rapports/comparaison": { aujourdhui: "2026-11-12", solde_actuel: 6300000, seuil: 1000000, recettes: { prevu: 1000000, reel: 800000, taux: 80 }, depenses: { prevu: 0, reel: 0, taux: null },
    lignes: [{ mois: "2026-10", etat: "CLOS", reel_recettes: 800000, reel_depenses: 200000, prevu_recettes: 1000000, prevu_depenses: 0, solde_reel: 5000000, solde_prevu: 5400000, solde_avenir: null },
      { mois: "2026-11", etat: "EN_COURS", reel_recettes: 100000, reel_depenses: 0, prevu_recettes: 500000, prevu_depenses: 0, solde_reel: null, solde_prevu: null, solde_avenir: 6500000 },
      { mois: "2026-12", etat: "A_VENIR", reel_recettes: null, reel_depenses: null, prevu_recettes: 300000, prevu_depenses: 100000, solde_reel: null, solde_prevu: null, solde_avenir: 6700000 }] },
  "GET /rapports/periode": { debut: "2026-11-01", fin: "2026-11-12", solde_initial: 5000000, total_recettes: 2000000, total_depenses: 700000, solde_final: 6300000, variation_tresorerie: 1300000, periode_precedente: {}, variation_recettes_pct: 10, variation_depenses_pct: null, recettes_par_categorie: [{ categorie: "Ventes", montant: 2000000, pourcentage: 100 }], depenses_par_categorie: [] },
  "GET /rappels/config": { smtp_configure: true, automatique: false, heure: 8, calendrier: [-3, 0, 1, 7, 15], mode_test: true, adresse_test: "moi@exemple.mg", expediteur: "compta@societe.mg", societe: "Ma société" },
  "GET /rappels/historique": [{ id_rappel: 1, id_facture: 1, facture_reference: "FAC-C-1", client_nom: "Client Alpha", type_rappel: "AUTO", etape: 1, destinataire: "c@x.mg", envoye_a: "moi@exemple.mg", objet: "x", statut: "ENVOYE", erreur: null, date_envoi: "2026-11-09T08:00:00" }],
  "GET /rappels/apercu": { a_envoyer: [{ id_facture: 1, reference: "FAC-C-1", client: "Client Alpha", email: "c@x.mg", envoye_a: "moi@exemple.mg", etape: 1, objet: "x", texte: "y" }], ignores: [{ id_facture: 2, reference: "FAC-C-2", client: "Sans Mail", raison: "Client sans adresse e-mail valide" }] },
  "GET /utilisateurs": [u("ADMINISTRATEUR", 1), { ...u("CAISSIER", 2), nom: "Rakoto", prenom: "Jean", id_role: 4, email: "j@x.mg" }],
  "GET /roles": [{ id_role: 1, libelle_role: "ADMINISTRATEUR", description: "" }, { id_role: 4, libelle_role: "CAISSIER", description: "" }],
  "GET /notifications": [{ id_notification: 1, type_notification: "SOLDE_FAIBLE", message: "Solde faible sur le compte Compte BNI", lu: false, date_creation: "2026-11-09T08:00:00" }],
  "GET /notifications/compteur": { non_lues: 1 },
  "GET /journal": [
    { id_journal: 2, date_action: "2026-11-09T09:10:00", id_utilisateur: 1, utilisateur_nom: "Super Admin", adresse_ip: "127.0.0.1", action: "MOUVEMENT_VALIDE", entite: "MOUVEMENT", id_entite: 1, reference: "REF-1",
      description: "Validation de l'opération REF-1 — recette de 2 000 000 Ar", details: { modifications: { statut: { avant: "BROUILLON", apres: "VALIDE" } } } },
    { id_journal: 1, date_action: "2026-11-09T09:00:00", id_utilisateur: null, utilisateur_nom: "inconnu@x.mg", adresse_ip: "10.0.0.5", action: "CONNEXION_ECHEC", entite: null, id_entite: null, reference: null, description: "Échec de connexion pour « inconnu@x.mg »", details: null },
  ],
  "GET /journal/filtres": { utilisateurs: [{ id: 1, nom: "Super Admin" }], actions: ["CONNEXION_ECHEC", "MOUVEMENT_VALIDE"] },
  "GET /commandes": [{ id_commande: 1, reference: "CMD-1", type_commande: "BON_COMMANDE", sens: "CLIENT", numero_document: "BC-2026-001", date_commande: "2026-11-01", date_paiement_prevue: "2026-12-01",
    montant: 500000, description: null, id_categorie: 1, categorie_libelle: "Ventes", statut: "OUVERTE", motif_annulation: null, id_client: 1, id_fournisseur: null, tiers_nom: "Client Alpha",
    montant_facture: 0, reste_a_facturer: 500000, statut_facturation: "A_FACTURER", montant_encaisse: 0, recette_enregistree: false, avertissement: null }],
  "GET /clotures": [{ id_cloture: 1, date_fin: "2026-09-30", commentaire: "Clôture de septembre", actif: true, utilisateur_nom: "Super Admin", date_creation: "2026-10-02T08:00:00",
    motif_reouverture: null, date_reouverture: null, soldes: [{ compte: "Caisse principale", solde: 5000000 }] }],
  "GET /clotures/etat": { verrou: "2026-09-30" },
  "GET /agent/statut": { actif: true, modele: "qwen2.5:7b", local: true, fournisseur: "ollama", detail: "" },
  "POST /agent/chat": { reponse: "Votre trésorerie est saine.", propositions: [{ token: "jeton", action: "client", description: "Créer le client Société Test" }],
                        liens: [{ page: "factures", libelle: "Ouvrir Créances et dettes" }] },
  "POST /agent/executer": { message: "Client Société Test créé." },
  "POST /mouvements": mv(9, "ENCAISSEMENT", "BROUILLON", 5000),
  "POST /mouvements/3/valider": mv(3, "DECAISSEMENT", "VALIDE", 100000),
  "POST /mouvements/2/annuler": mv(2, "DECAISSEMENT", "ANNULE", 700000),
};

/* ---------------------------------------------------------------- environnement */
let appels, erreursReact;

const CONTRATS = [{ id_commande: 50, reference: "LOC-1", type_commande: "BON_COMMANDE", sens: "CLIENT", numero_document: "CTR-2026-001", date_commande: "2026-11-01", date_paiement_prevue: "2027-10-05",
  montant: 1200000, description: "Groupe électrogène", id_categorie: 4, categorie_libelle: "Locatif", statut: "OUVERTE", motif_annulation: null, id_client: 1, id_fournisseur: null, tiers_nom: "Client Alpha",
  montant_facture: 0, reste_a_facturer: 1200000, statut_facturation: "A_FACTURER", montant_encaisse: 0, recette_enregistree: false, a_document: false,
  location: { date_debut: "2026-11-01", date_fin: "2027-10-31", mode: "UNE_FOIS", nb_mensualites: null, date_premiere_echeance: null } }];

function installer(role) {
  appels = [];
  DONNEES["GET /auth/me"] = u(role);
  vi.stubGlobal("fetch", vi.fn(async (url, opts = {}) => {
    const chemin = String(url).replace(/^\/api/, "").split("?")[0];
    const cle = `${opts.method || "GET"} ${chemin}`;
    appels.push({ cle, corps: opts.body ? JSON.parse(opts.body) : null });
    if (!(cle in DONNEES)) return { ok: false, status: 404, json: async () => ({ detail: `Non simulé : ${cle}` }) };
    let data = DONNEES[cle];
    if (cle === "GET /commandes") {                                   // les locations ont leur propre liste
      const location = new URLSearchParams(String(url).split("?")[1] || "").get("location") === "true";
      data = location ? CONTRATS : data;
    }
    if (cle === "GET /mouvements" || cle === "GET /previsions") {      // la fausse API honore le filtre de statut
      const statut = new URLSearchParams(String(url).split("?")[1] || "").get("statut");
      if (statut) data = data.filter((m) => m.statut === statut);
    }
    return { ok: true, status: 200, json: async () => data };
  }));
}

// le titre de la barre du haut est celui de la section qui contient l'écran
const enTete = (page) => SECTIONS.find((s) => s.pages.includes(page))?.titre || PAGES[page].titre;

async function ouvrir(page = "dashboard", role = "DIRECTEUR_GENERAL") {
  installer(role);
  localStorage.setItem("token", "t");
  window.location.hash = `#/${page}`;
  render(<UIProvider><App /></UIProvider>);
  await screen.findByRole("heading", { level: 1, name: enTete(page) });
}
const aller = async (page) => {
  window.location.hash = `#/${page}`;
  await screen.findByRole("heading", { level: 1, name: enTete(page) });
  await waitFor(() => expect(document.querySelectorAll(".contenu .sk").length).toBe(0));
};

beforeEach(() => {
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  window.scrollTo = () => {};
  erreursReact = [];
  vi.spyOn(console, "error").mockImplementation((...a) => { erreursReact.push(a.map(String).join(" ")); });
  vi.spyOn(console, "warn").mockImplementation(() => {});
});
afterEach(() => { cleanup(); localStorage.clear(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });

const graves = () => erreursReact.filter((m) => /unique "key"|The above error occurred|validateDOMNesting|Invalid DOM|Cannot read|is not a function|is not defined/.test(m));

/* ---------------------------------------------------------------- tests */
// Écrans permis à chaque rôle, écrits en dur : ils doivent suivre backend/app/deps.py, pas droits.js que ces tests contrôlent.
const FINANCIERS = ["a-traiter", "dashboard", "assistant", "rapports", "mouvements", "transferts", "factures", "commandes", "locations", "comptes", "categories", "tiers", "budgets", "previsions", "rapprochement", "clotures", "factures-achats", "commandes-achats", "tiers-achats", "notifications"];
const ECRANS = {
  ADMINISTRATEUR: ["journal", "utilisateurs", "notifications"],          // gère l'application, aucun accès à l'argent
  DIRECTEUR_GENERAL: [...FINANCIERS, "validations", "rappels", "journal"],
  RESPONSABLE_FINANCIER: [...FINANCIERS, "rappels", "journal"],
  CAISSIER: FINANCIERS,
  COMPTABLE: [...FINANCIERS, "journal"],
};
const ACCUEIL = (role) => (role === "ADMINISTRATEUR" ? "utilisateurs" : "dashboard");

describe("navigation : chaque écran s'affiche avec des données réalistes", () => {
  const ATTENDU = {
    "a-traiter": "Dettes à payer", dashboard: "Solde total de trésorerie", assistant: "Comment puis-je vous aider", rapports: "Recettes par catégorie", mouvements: "Opération 2", validations: "Opérations à valider",
    transferts: "Dépôt en banque", factures: "Client Alpha", commandes: "BC-2026-001", locations: "CTR-2026-001", comptes: "Caisse principale", categories: "Nouvelle catégorie", tiers: "Client Alpha", budgets: "Dépassé",
    previsions: "Solde négatif", rapprochement: "Caisse principale", clotures: "Clôture de septembre", rappels: "Mode test actif", utilisateurs: "Rakoto", "factures-achats": "Dettes fournisseurs", "commandes-achats": "Commandes fournisseurs", "tiers-achats": "Nouveau fournisseur", notifications: "Solde faible sur le compte Compte BNI", journal: "Validation de l'opération REF-1",
  };
  const parcourir = async (role) => {
    await ouvrir(ACCUEIL(role), role);
    for (const page of ECRANS[role]) {
      await aller(page);
      await waitFor(() => expect(document.body.textContent, page).toContain(ATTENDU[page]));
      expect(document.body.textContent).not.toContain("erreur d'affichage");
    }
    expect(graves()).toEqual([]);
    expect(appels.filter((a) => a.cle.startsWith("GET") && !(a.cle in DONNEES)).map((a) => a.cle)).toEqual([]); // aucun appel imprévu
  };
  it("le directeur général parcourt ses écrans sans erreur d'affichage", () => parcourir("DIRECTEUR_GENERAL"));
  it("l'administrateur parcourt ses écrans sans erreur d'affichage", () => parcourir("ADMINISTRATEUR"));
  it("chaque écran de l'application est couvert par ces deux parcours", () => {
    expect([...new Set([...ECRANS.DIRECTEUR_GENERAL, ...ECRANS.ADMINISTRATEUR])].sort()).toEqual(Object.keys(PAGES).sort());
  });
});

describe("rapports : réel et prévisions", () => {
  it("l'onglet compare le solde réel et les prévisions", async () => {
    await ouvrir("rapports", "DIRECTEUR_GENERAL");
    fireEvent.click(await screen.findByRole("tab", { name: "Réel et prévisions" }));
    await waitFor(() => expect(document.body.textContent).toContain("Solde réel, solde prévu et solde à venir"));
    expect(document.body.textContent).toContain("Écart de solde par mois");
    fireEvent.click(screen.getByRole("button", { name: "Voir les chiffres : Écart de solde par mois" }));
    expect(document.body.textContent).toContain("-400");
    expect(graves()).toEqual([]);
  });
});

describe("listes : recherche, filtres, tri, pagination", () => {
  const lignes = () => [...document.querySelectorAll(".contenu table tbody tr")];
  const avec = async (donnees, page, verifier) => {
    const garde = {};
    for (const k of Object.keys(donnees)) { garde[k] = DONNEES[k]; DONNEES[k] = donnees[k]; }
    try { await ouvrir(page, "DIRECTEUR_GENERAL"); await verifier(); } finally { Object.assign(DONNEES, garde); }
  };
  it("cherche sans accents ni majuscules, filtre, trie et efface", async () => {
    const t = (id, motif, montant, source, statut) => ({ id_transfert: id, reference: `TRF-${id}`, date_transfert: `2026-11-0${id}`, montant, motif, statut,
      id_compte_source: 1, id_compte_destination: 2, motif_annulation: null, source_libelle: source, destination_libelle: "Compte BNI" });
    await avec({ "GET /transferts": [t(1, "Dépôt hebdomadaire", 1500000, "Caisse principale", "VALIDE"), t(2, "Appoint", 200000, "Mvola", "VALIDE"), t(3, "Erreur", 900000, "Mvola", "ANNULE")] }, "transferts", async () => {
      await waitFor(() => expect(lignes().length).toBe(3));
      const chercher = screen.getByLabelText("Rechercher");
      fireEvent.change(chercher, { target: { value: "DEPOT" } });
      expect(lignes().length).toBe(1);
      fireEvent.change(chercher, { target: { value: "1 500 000" } });
      expect(lignes().length).toBe(1);
      fireEvent.change(chercher, { target: { value: "introuvable" } });
      expect(screen.getByText("Aucun résultat")).toBeTruthy();
      fireEvent.click(screen.getAllByRole("button", { name: /Effacer les filtres/ })[0]);
      expect(lignes().length).toBe(3);
      fireEvent.change(screen.getByLabelText("Statut"), { target: { value: "VALIDE" } });
      expect(document.body.textContent).toContain("2 résultats sur 3");
      fireEvent.click(screen.getByRole("button", { name: /^Montant/ }));
      expect(lignes()[0].textContent).toContain("TRF-2");
      fireEvent.click(screen.getByRole("button", { name: /^Montant/ }));
      expect(lignes()[0].textContent).toContain("TRF-1");
      expect(document.querySelector("th[aria-sort=descending]").textContent).toContain("Montant");
    });
  });
  it("découpe en pages et revient à la première quand on filtre", async () => {
    const beaucoup = Array.from({ length: 60 }, (_, i) => ({ id_client: i + 1, nom_client: `Client ${String(i + 1).padStart(2, "0")}`, telephone: null, email: null, adresse: null, actif: true }));
    await avec({ "GET /clients": beaucoup }, "tiers", async () => {
      await waitFor(() => expect(lignes().length).toBe(25));
      fireEvent.click(screen.getByRole("button", { name: "Suivant" }));
      expect(lignes()[0].textContent).toContain("Client 26");
      fireEvent.change(screen.getByLabelText("Rechercher"), { target: { value: "client 5" } });
      expect(lignes()[0].textContent).toContain("Client 05");
      expect(screen.queryByRole("button", { name: "Suivant" })).toBeNull();
    });
  });
  it("envoie au serveur le tri et la période des opérations", async () => {
    await ouvrir("mouvements", "DIRECTEUR_GENERAL");
    await screen.findByText("Opération 1");
    const urls = [];
    const origine = window.fetch;
    vi.stubGlobal("fetch", (u, o) => { urls.push(String(u)); return origine(u, o); });
    fireEvent.click(screen.getByRole("button", { name: /^Montant/ }));
    fireEvent.change(screen.getByLabelText("Période"), { target: { value: "mois" } });
    await waitFor(() => expect(urls.some((u) => u.includes("tri=montant") && u.includes("ordre=desc") && u.includes("date_debut="))).toBe(true));
    fireEvent.change(screen.getByLabelText("Période"), { target: { value: "perso" } });
    expect(screen.getByLabelText("Du")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Du"), { target: { value: "2030-01-01" } });
    expect(screen.getByRole("alert").textContent).toContain("après la date de fin");
    fireEvent.click(screen.getByRole("button", { name: /Effacer les filtres/ }));
    expect(screen.queryByLabelText("Du")).toBeNull();
  });
  it("ouvre une opération au clavier", async () => {
    await ouvrir("mouvements", "DIRECTEUR_GENERAL");
    fireEvent.keyDown((await screen.findByText("Opération 1")).closest("tr"), { key: "Enter" });
    expect(await screen.findByRole("dialog")).toBeTruthy();
  });
});

describe("mode de paiement et compte", () => {
  it("place le mode avant le compte, filtre les comptes et choisit le seul possible", async () => {
    const garde = DONNEES["GET /modes-paiement"];
    DONNEES["GET /modes-paiement"] = ["ESPECES", "VIREMENT", "MOBILE_MONEY"].map((l, i) => ({ id_mode: i + 1, libelle_mode: l }));
    try {
      await ouvrir("mouvements", "DIRECTEUR_GENERAL");
      await screen.findByText("Opération 1");
      fireEvent.click(screen.getByRole("button", { name: /Nouvelle opération/ }));
      const boite = screen.getByRole("dialog");
      const champ = (nom) => [...boite.querySelectorAll("label.champ")].find((l) => l.querySelector(":scope > span").textContent.startsWith(nom)).querySelector("select, input");
      const mode = champ("Mode de paiement"), compte = champ("Compte");
      expect(!!(mode.compareDocumentPosition(compte) & Node.DOCUMENT_POSITION_FOLLOWING)).toBe(true);
      expect(compte.disabled).toBe(true);
      const proposes = () => [...compte.options].map((o) => o.textContent);
      await waitFor(() => expect(mode.options.length).toBe(4));
      fireEvent.change(mode, { target: { value: "2" } });                       // virement
      expect(compte.value).toBe("2");
      expect(proposes()).toEqual(["Choisir…", "Compte BNI"]);
      fireEvent.change(mode, { target: { value: "1" } });                       // espèces : le compte suit
      expect(compte.value).toBe("1");
      expect(proposes()).toEqual(["Choisir…", "Caisse principale"]);
      fireEvent.change(mode, { target: { value: "3" } });                       // aucun compte Mobile Money
      expect(compte.value).toBe("");
      expect(boite.textContent).toContain("Aucun compte Mobile Money actif");
    } finally { DONNEES["GET /modes-paiement"] = garde; }
  });
});

describe("assistant : défilement", () => {
  it("garde la liste des messages enfant direct du cadre, condition pour qu'elle défile seule", async () => {
    await ouvrir("assistant", "DIRECTEUR_GENERAL");
    await screen.findByRole("log", { name: "Conversation" });
    expect(document.querySelector(".assistant-page > .chat > .chat-fil")).toBeTruthy();
    expect(document.querySelector(".assistant-page > .chat > .chat-saisie")).toBeTruthy();
  });
});

describe("créance ou dette depuis un bon de commande", () => {
  const bon = DONNEES["GET /commandes"][0];
  const avecBons = async (bons, page, verifier) => {
    const garde = DONNEES["GET /commandes"];
    DONNEES["GET /commandes"] = bons;
    DONNEES["POST /factures"] = facture;
    try { await ouvrir(page, "DIRECTEUR_GENERAL"); await verifier(); } finally { DONNEES["GET /commandes"] = garde; delete DONNEES["POST /factures"]; }
  };
  const autres = [
    { ...bon, id_commande: 2, numero_document: "DEVIS-2", type_commande: "DEVIS" },
    { ...bon, id_commande: 3, numero_document: "BC-FACTURE", montant_facture: 500000, reste_a_facturer: 0 },
    { ...bon, id_commande: 4, numero_document: "BC-REGLEMENT", recette_enregistree: true },
    { ...bon, id_commande: 5, numero_document: "BC-ANNULE", statut: "ANNULEE" },
  ];
  it("ouvre un formulaire sur place, ne propose que les bons à facturer et crée la créance", () => avecBons([{ ...bon, date_paiement_prevue: "2099-12-01" }, ...autres], "factures", async () => {
    fireEvent.click(await screen.findByRole("button", { name: /Créer depuis un bon de commande/ }));
    expect(window.location.hash).toBe("#/factures");
    const d = within(screen.getByRole("dialog"));
    const choix = await d.findByRole("combobox");
    await waitFor(() => expect(choix.options.length).toBe(2));
    expect(choix.options[1].textContent).toContain("BC-2026-001");
    expect(d.getByRole("button", { name: "Créer la créance" }).disabled).toBe(true);   // rien tant qu'aucun bon n'est choisi
    fireEvent.change(choix, { target: { value: "1" } });
    expect(d.getByText("Client Alpha")).toBeTruthy();
    fireEvent.click(d.getByRole("button", { name: "Créer la créance" }));
    await waitFor(() => expect(appels.find((a) => a.cle === "POST /factures")?.corps).toMatchObject({
      type_facture: "CREANCE", id_commande: 1, id_client: 1, montant: "500000", date_echeance: "2099-12-01", mode_reglement: "UNE_FOIS" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  }));
  it("date la facture au plus tard au paiement prévu quand celui-ci est dépassé", () => avecBons([{ ...bon, date_paiement_prevue: "2020-01-15" }], "factures", async () => {
    fireEvent.click(await screen.findByRole("button", { name: /Créer depuis un bon de commande/ }));
    const d = within(screen.getByRole("dialog"));
    const choix = await d.findByRole("combobox");
    await waitFor(() => expect(choix.options.length).toBe(2));
    fireEvent.change(choix, { target: { value: "1" } });
    expect(d.getByText(/date de paiement prévue est dépassée/)).toBeTruthy();
    fireEvent.click(d.getByRole("button", { name: "Créer la créance" }));
    await waitFor(() => expect(appels.find((a) => a.cle === "POST /factures")?.corps).toMatchObject({ date_facture: "2020-01-15", date_echeance: "2020-01-15" }));
  }));
  it("explique quoi faire quand aucun bon n'est à facturer", () => avecBons(autres, "factures", async () => {
    fireEvent.click(await screen.findByRole("button", { name: /Créer depuis un bon de commande/ }));
    const d = within(screen.getByRole("dialog"));
    await d.findByText(/Aucun bon de commande client à facturer/);
    expect(d.getByRole("button", { name: "Créer la créance" }).disabled).toBe(true);
  }));
});

describe("droits par rôle", () => {
  for (const [role, permis] of Object.entries(ECRANS)) {
    it(`${role} : le menu ne propose que ses écrans, et une adresse interdite ramène à l'accueil`, async () => {
      await ouvrir(ACCUEIL(role), role);
      const menu = within(screen.getByRole("navigation", { name: "Navigation principale" }));
      const liens = menu.getAllByRole("button").map((b) => b.textContent.replace(/\d+$/, ""));
      const sections = SECTIONS.filter((s) => s.pages.some((p) => permis.includes(p)));
      expect(liens.sort()).toEqual(sections.map((s) => s.titre).sort());
      for (const s of sections) {   // dans chaque section : les onglets des seuls écrans permis
        const attendus = s.pages.filter((p) => permis.includes(p));
        await aller(attendus[0]);
        const onglets = [...document.querySelectorAll(".onglets-section [role=tab]")].map((o) => o.textContent);
        expect(onglets).toEqual(attendus.length > 1 ? attendus.map((p) => PAGES[p].titre) : []);
      }
      // l'assistant s'ouvre par la barre du haut, comme les notifications
      expect(!!screen.queryByRole("button", { name: "Assistant" })).toBe(permis.includes("assistant"));
      for (const interdit of Object.keys(PAGES).filter((p) => !permis.includes(p))) {
        window.location.hash = `#/${interdit}`;
        await waitFor(() => expect(screen.getByRole("heading", { level: 1 }).textContent).toBe(enTete(ACCUEIL(role))));
        window.location.hash = "#/notifications";
        await screen.findByRole("heading", { level: 1, name: PAGES.notifications.titre });
      }
    });
  }
  it("le caissier ne voit ni Utilisateurs ni Validations, et ne peut pas valider", async () => {
    await ouvrir("mouvements", "CAISSIER");
    expect(screen.queryByRole("button", { name: /Utilisateurs/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /À traiter/ }));
    await screen.findByRole("heading", { level: 1, name: "À traiter" });
    expect(screen.queryByRole("tab", { name: "Validations" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Contrôle" }));
    await screen.findByRole("tab", { name: "Clôtures" });
    expect(screen.queryByRole("tab", { name: "Journal d'activité" })).toBeNull();
    await aller("mouvements");
    await waitFor(() => screen.getByText("Opération 2"));
    expect(screen.getByRole("button", { name: /Nouvelle opération/ })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Valider" })).toBeNull();
  });
  it("le comptable ne peut pas saisir", async () => {
    await ouvrir("mouvements", "COMPTABLE");
    await waitFor(() => screen.getByText("Opération 2"));
    expect(screen.queryByRole("button", { name: /Nouvelle opération/ })).toBeNull();
  });
  it("seul le directeur général valide, quel que soit le montant", async () => {
    for (const role of ["RESPONSABLE_FINANCIER", "CAISSIER", "COMPTABLE"]) {
      await ouvrir("mouvements", role);
      await screen.findByText("Opération 2");
      expect(screen.queryByRole("button", { name: "Valider" })).toBeNull();
      cleanup();
    }
    await ouvrir("validations", "DIRECTEUR_GENERAL");
    await screen.findByText("Opération 2");
    for (const nom of ["Opération 2", "Opération 3"]) {                    // au-dessus puis au-dessous de 500 000 Ar
      expect(within(screen.getByText(nom).closest("tr")).getByRole("button", { name: "Valider" })).toBeTruthy();
    }
  });
});

describe("écart de rapprochement dans le formulaire des recettes et dépenses", () => {
  const formulaire = async (role) => {
    await ouvrir("mouvements", role);
    await screen.findByText("Opération 2");
    fireEvent.click(screen.getByRole("button", { name: /Nouvelle opération/ }));
    const d = within(await screen.findByRole("dialog"));
    fireEvent.click(d.getByRole("button", { name: "Dépense" }));
    return d;
  };
  it("propose l'écart, remplit le formulaire et envoie le rapprochement choisi", async () => {
    DONNEES["POST /mouvements"] = mv(9, "DECAISSEMENT", "BROUILLON", 5000);
    try {
      const d = await formulaire("DIRECTEUR_GENERAL");
      await waitFor(() => d.getByRole("option", { name: "Écart de rapprochement : manquant" }));
      fireEvent.change(d.getByLabelText(/^Catégorie/), { target: { value: "3" } });
      await d.findByRole("option", { name: /Caisse principale au 09\/11\/2026 : manquant de 5\s000 Ar/ });
      await waitFor(() => expect(d.getByLabelText(/^Montant/).value).toBe("5000"));          // un seul écart : choisi d'office
      expect(d.getByLabelText(/^Montant/).readOnly).toBe(true);
      expect(d.getByLabelText(/^Date/).value).toBe("2026-11-09");
      expect(d.getByLabelText(/^Compte/).value).toBe("1");
      expect(d.queryByLabelText(/^Fournisseur/)).toBeNull();
      fireEvent.submit(d.getByLabelText(/^Montant/).closest("form"));
      await waitFor(() => expect(appels.some((a) => a.cle === "POST /mouvements")).toBe(true));
      const envoi = appels.find((a) => a.cle === "POST /mouvements");
      expect(envoi.corps).toMatchObject({ id_rapprochement: 1, montant: "5000", id_compte: 1, id_mode: 1, id_categorie: 3, reference_paiement: "AJUST-R1" });
    } finally { delete DONNEES["POST /mouvements"]; }
  });
  it("le caissier ne voit pas la catégorie d'écart", async () => {
    const d = await formulaire("CAISSIER");
    await waitFor(() => d.getByRole("option", { name: "Achats" }));
    expect(d.queryByRole("option", { name: /Écart de rapprochement/ })).toBeNull();
  });
});

describe("« À traiter » et recherche globale", () => {
  it("la pastille compte les actions et une ligne ouvre la liste filtrée", async () => {
    await ouvrir("a-traiter", "CAISSIER");
    await screen.findByText("Fournisseur Bêta");
    await waitFor(() => expect(document.querySelector(".nav-badge").textContent).toBe("3"));
    fireEvent.click(screen.getByText("Fournisseur Bêta").closest("tr"));
    await screen.findByRole("heading", { level: 1, name: "Achats" });
    await waitFor(() => expect(screen.getByRole("textbox", { name: "Rechercher" }).value).toBe("FAC-D-1"));
  });
  it("la recherche de la barre du haut ouvre l'écran du résultat, filtré", async () => {
    await ouvrir("dashboard");
    const champ = screen.getByRole("textbox", { name: "Recherche globale" });
    fireEvent.change(champ, { target: { value: "alpha" } });
    await screen.findByRole("list", { name: "Résultats de la recherche" });
    fireEvent.keyDown(champ, { key: "Enter" });
    await screen.findByRole("heading", { level: 1, name: "Ventes" });
    await waitFor(() => expect(screen.getByRole("textbox", { name: "Rechercher" }).value).toBe("FAC-C-1"));
    expect(champ.value).toBe("");
  });
  it("l'administrateur n'a ni recherche ni « À traiter »", async () => {
    await ouvrir("utilisateurs", "ADMINISTRATEUR");
    expect(screen.queryByRole("textbox", { name: "Recherche globale" })).toBeNull();
    expect(screen.queryByRole("button", { name: /À traiter/ })).toBeNull();
  });
});

describe("tableau de bord décisionnel", () => {
  it("montre les indicateurs, les décisions et mène à l'écran concerné", async () => {
    await ouvrir("dashboard");
    await screen.findByText("Décisions à prendre");
    expect(screen.getByText("Autonomie sans nouvelle recette").parentElement.textContent).toContain("9,3 mois");
    expect(screen.getByText(/Manque 700\s000 Ar pour atteindre le seuil/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /^Voir les créances : Relancer/ }));
    await waitFor(() => expect(window.location.hash).toBe("#/factures"));
  });
  it("chaque graphique donne ses chiffres en tableau", async () => {
    await ouvrir("dashboard");
    fireEvent.click(await screen.findByRole("button", { name: "Voir les chiffres : Solde à venir" }));
    const carte = screen.getByText("Solde à venir").closest("section");
    expect(within(carte).getByRole("columnheader", { name: "Prudent" })).toBeTruthy();
    expect(carte.querySelector("tbody").textContent).toContain("18/11");
  });
  it("les quatre vues s'affichent et la période comme l'horizon relancent le calcul", async () => {
    await ouvrir("dashboard");
    fireEvent.click(await screen.findByRole("button", { name: "6 mois" }));
    await waitFor(() => expect(appels.filter((a) => a.cle === "GET /dashboard/decisionnel").length > 1).toBe(true));
    for (const [vue, attendu] of [["Recettes et dépenses", "Ce qui a changé dans les dépenses"], ["Créances et dettes", "Créances par ancienneté du retard"], ["Suivi des budgets", "Consommation des budgets"]]) {
      fireEvent.click(screen.getByRole("tab", { name: vue }));
      await screen.findByText(attendu);
    }
    expect(screen.getByText(/Dépassé de 200\s000 Ar/)).toBeTruthy();
    expect(graves()).toEqual([]);
  });
});

describe("prévisions payées par une opération", () => {
  const loyer = { id_prevision: 31, libelle: "Loyer du siège", montant: 2000000, date_prevue: "2026-11-05", type_prevision: "DECAISSEMENT", statut: "PREVU", id_categorie: 2 };
  afterEach(() => { delete DONNEES["GET /previsions/correspondances"]; DONNEES["GET /previsions/doublons"] = []; });

  it("la saisie demande quelle prévision est payée et ce que devient la différence", async () => {
    DONNEES["GET /previsions/correspondances"] = { previsions: [loyer], reponse: null, solder: false };
    await ouvrir("mouvements", "CAISSIER");
    fireEvent.click(await screen.findByRole("button", { name: /Nouvelle opération/ }));
    const d = within(screen.getByRole("dialog"));
    fireEvent.click(d.getByRole("button", { name: "Dépense" }));
    expect(d.queryByText(/correspond-elle à une prévision/)).toBe(null);
    fireEvent.change(d.getByLabelText("Montant (Ar)"), { target: { value: "1500000" } });
    fireEvent.change(d.getByLabelText("Catégorie"), { target: { value: [...d.getByLabelText("Catégorie").options][1].value } });
    await d.findByText(/Cette dépense correspond-elle à une prévision/);
    const radios = d.getAllByRole("radio");
    expect(radios.length).toBe(2);
    expect(radios.every((x) => x.required && !x.checked)).toBe(true);
    fireEvent.click(d.getByRole("radio", { name: /Loyer du siège/ }));
    expect(d.getByRole("radio", { name: /Il reste 500\s000 Ar/ })).toBeTruthy();
    fireEvent.click(d.getByRole("radio", { name: /Aucune/ }));
    expect(d.queryByRole("radio", { name: /Il reste/ })).toBe(null);
  });

  it("la page Prévisions propose de confirmer les doublons", async () => {
    DONNEES["GET /previsions/doublons"] = [{ mouvement: mv(41, "DECAISSEMENT", "VALIDE", 2000000), previsions: [loyer] }];
    DONNEES["POST /previsions/doublons/41"] = null;
    await ouvrir("previsions");
    await screen.findByText("Peut-être comptées deux fois (1)");
    fireEvent.click(screen.getByRole("button", { name: "Oui, c'est la même" }));
    await waitFor(() => expect(appels.find((a) => a.cle === "POST /previsions/doublons/41")?.corps).toEqual({ id_prevision: 31, solder: false }));
  });
});

describe("écran de connexion", () => {
  const afficher = async () => {
    installer("DIRECTEUR_GENERAL");
    localStorage.clear(); window.location.hash = "";
    render(<UIProvider><App /></UIProvider>);
    await screen.findByRole("heading", { name: "Connexion" });
    return { email: screen.getByLabelText("Adresse e-mail"), mdp: screen.getByLabelText("Mot de passe"), bouton: screen.getByRole("button", { name: "Se connecter" }) };
  };
  const refuser = (status) => vi.stubGlobal("fetch", vi.fn(async () => ({ ok: false, status, json: async () => ({ detail: "Identifiants incorrects" }) })));

  it("signale les champs vides ou incomplets sans appeler le serveur", async () => {
    const c = await afficher();
    fireEvent.click(c.bouton);
    expect(screen.getByText("Saisissez votre adresse e-mail.")).toBeTruthy();
    expect(screen.getByText("Saisissez votre mot de passe.")).toBeTruthy();
    expect(document.activeElement).toBe(c.email);
    fireEvent.change(c.email, { target: { value: "dg@x" } });
    fireEvent.click(c.bouton);
    expect(screen.getByText(/Adresse incomplète/)).toBeTruthy();
    expect(appels.filter((a) => a.cle === "POST /auth/login").length).toBe(0);
  });
  it("montre puis masque le mot de passe et explique l'oubli", async () => {
    const c = await afficher();
    expect(c.mdp.type).toBe("password");
    fireEvent.click(screen.getByRole("button", { name: "Afficher le mot de passe" }));
    expect(c.mdp.type).toBe("text");
    fireEvent.click(screen.getByRole("button", { name: "Masquer le mot de passe" }));
    expect(c.mdp.type).toBe("password");
    expect(screen.getByText(/Demandez à l'administrateur de le réinitialiser/)).toBeTruthy();
  });
  it("explique un refus, un blocage et une panne", async () => {
    const c = await afficher();
    fireEvent.change(c.email, { target: { value: "dg@x.mg" } });
    fireEvent.change(c.mdp, { target: { value: "faux" } });
    for (const [status, texte] of [[401, "Adresse e-mail ou mot de passe incorrect."], [429, /bloquée pendant 15 minutes/], [500, "Le serveur ne répond pas."]]) {
      refuser(status);
      fireEvent.click(screen.getByRole("button", { name: "Se connecter" }));
      await screen.findByText(texte);
      await waitFor(() => expect(document.activeElement).toBe(c.mdp));
    }
    expect(c.email.value).toBe("dg@x.mg");
    fireEvent.change(c.mdp, { target: { value: "autre" } });
    expect(screen.queryByRole("alert")).toBe(null);
  });
  it("dit pourquoi on revient sur l'écran, une seule fois", async () => {
    sessionStorage.setItem("motif_connexion", "expiree");
    await afficher();
    expect(screen.getByText(/Votre session a expiré/)).toBeTruthy();
    expect(sessionStorage.getItem("motif_connexion")).toBe(null);
  });
});

describe("journal d'activité", () => {
  it("affiche les événements, ouvre le détail avant/après et l'historique d'une opération", async () => {
    await ouvrir("journal", "ADMINISTRATEUR");
    await screen.findByText("Validation de l'opération REF-1 — recette de 2 000 000 Ar");
    expect(within(document.querySelector(".contenu table")).getByText("Connexion refusée")).toBeTruthy();
    fireEvent.click(screen.getByText("Validation de l'opération REF-1 — recette de 2 000 000 Ar").closest("tr"));
    const d = within(await screen.findByRole("dialog"));
    expect(d.getByText("Avant")).toBeTruthy();
    expect(d.getByText("BROUILLON")).toBeTruthy();
    expect(d.getByText("VALIDE")).toBeTruthy();
    cleanup();

    await ouvrir("mouvements");
    fireEvent.click((await screen.findByText("Opération 1")).closest("tr"));
    const fiche = within(await screen.findByRole("dialog"));
    await fiche.findByText("Historique");
    await fiche.findByText(/Validation de l'opération REF-1/);
    expect(appels.some((a) => a.cle === "GET /journal")).toBe(true);
  });
  it("le comptable consulte le journal, le caissier non", async () => {
    await ouvrir("dashboard", "COMPTABLE");
    fireEvent.click(screen.getByRole("button", { name: "Contrôle" }));
    fireEvent.click(await screen.findByRole("tab", { name: "Journal d'activité" }));
    await waitFor(() => expect(window.location.hash).toBe("#/journal"));
  });
});

describe("menu, onglets et bouton « Nouveau »", () => {
  const nouveau = () => screen.getByRole("button", { name: "Nouveau" });
  it("passe d'un onglet à l'autre et sépare ventes et achats", async () => {
    await ouvrir("dashboard");
    fireEvent.click(screen.getByRole("button", { name: "Achats" }));
    await waitFor(() => expect(window.location.hash).toBe("#/commandes-achats"));
    await waitFor(() => expect(appels.some((a) => a.cle === "GET /commandes")).toBe(true));
    fireEvent.click(await screen.findByRole("tab", { name: "Dettes" }));
    await screen.findByRole("button", { name: /Nouvelle dette/ });
    expect(screen.queryByRole("button", { name: /Créer depuis un bon de commande/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Ventes" }));
    fireEvent.click(await screen.findByRole("tab", { name: "Créances" }));
    await screen.findByRole("button", { name: /Créer depuis un bon de commande/ });
    expect(screen.queryByRole("button", { name: /Nouvelle dette/ })).toBeNull();
    expect(screen.getByRole("tab", { name: "Créances" }).getAttribute("aria-selected")).toBe("true");
  });
  for (const [libelle, page] of [["Recette ou dépense", "mouvements"], ["Transfert entre comptes", "transferts"], ["Devis ou commande client", "commandes"],
    ["Commande fournisseur", "commandes-achats"], ["Contrat de location", "locations"], ["Dette hors achat", "factures-achats"]]) {
    it(`« Nouveau » ouvre le formulaire : ${libelle}`, async () => {
      await ouvrir("dashboard");
      fireEvent.click(nouveau());
      fireEvent.click(screen.getByRole("menuitem", { name: libelle }));
      expect(await screen.findByRole("dialog")).toBeTruthy();
      expect(window.location.hash).toBe(`#/${page}`);
    });
  }
  it("fonctionne depuis l'écran lui-même et ne rouvre pas le formulaire au retour", async () => {
    await ouvrir("transferts");
    fireEvent.click(nouveau());
    fireEvent.click(screen.getByRole("menuitem", { name: "Transfert entre comptes" }));
    const d = within(await screen.findByRole("dialog"));
    fireEvent.click(d.getByRole("button", { name: "Annuler" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await aller("comptes");
    await aller("transferts");
    expect(screen.queryByRole("dialog")).toBeNull();
  });
  it("n'est pas proposé au comptable ni à l'administrateur", async () => {
    for (const role of ["COMPTABLE", "ADMINISTRATEUR"]) {
      await ouvrir(ACCUEIL(role), role);
      expect(screen.queryByRole("button", { name: "Nouveau" })).toBeNull();
      cleanup();
    }
  });
});

describe("actions", () => {
  it("saisit une nouvelle opération", async () => {
    await ouvrir("mouvements");
    await waitFor(() => screen.getByText("Opération 1"));
    fireEvent.click(screen.getByRole("button", { name: /Nouvelle opération/ }));
    const d = within(screen.getByRole("dialog"));
    fireEvent.change(d.getByLabelText("Libellé"), { target: { value: "Vente comptoir" } });
    fireEvent.change(d.getByLabelText("Montant (Ar)"), { target: { value: "5000" } });
    fireEvent.change(d.getByLabelText("Catégorie"), { target: { value: "1" } });
    fireEvent.change(d.getByLabelText("Mode de paiement"), { target: { value: "1" } });   // espèces : la seule caisse est choisie d'office
    fireEvent.click(d.getByRole("button", { name: "Enregistrer" }));
    await waitFor(() => expect(appels.some((a) => a.cle === "POST /mouvements")).toBe(true));
    const corps = appels.find((a) => a.cle === "POST /mouvements").corps;
    expect(corps).toMatchObject({ libelle: "Vente comptoir", montant: "5000", type_mouvement: "ENCAISSEMENT", id_compte: 1, id_categorie: 1, id_mode: 1, id_client: null });
  });

  it("valide puis refuse avec motif depuis la file de validation", async () => {
    await ouvrir("validations");
    await waitFor(() => screen.getByText("Opération 3"));
    const ligne3 = screen.getByText("Opération 3").closest("tr");
    fireEvent.click(within(ligne3).getByRole("button", { name: "Valider" }));
    await waitFor(() => expect(appels.some((a) => a.cle === "POST /mouvements/3/valider")).toBe(true));

    const ligne2 = screen.getByText("Opération 2").closest("tr");
    fireEvent.click(within(ligne2).getByRole("button", { name: "Refuser" }));
    const d = within(await screen.findByRole("dialog"));
    fireEvent.click(d.getByRole("button", { name: "Refuser" }));               // motif obligatoire
    expect(d.getByText(/Saisie obligatoire/)).toBeTruthy();
    fireEvent.change(d.getByRole("textbox"), { target: { value: "Doublon de saisie" } });
    fireEvent.click(d.getByRole("button", { name: "Refuser" }));
    await waitFor(() => expect(appels.find((a) => a.cle === "POST /mouvements/2/annuler")?.corps).toEqual({ motif: "Doublon de saisie" }));
  });

  it("bloque la validation sans justificatif et propose de le joindre", async () => {
    const garde = DONNEES["GET /mouvements"];
    DONNEES["GET /mouvements"] = garde.map((m) => (m.id_mouvement === 3 ? { ...m, piece_justificative: null, justificatif: null } : m));
    try {
      await ouvrir("validations");
      await waitFor(() => screen.getByText("Opération 3"));
      const ligne = within(screen.getByText("Opération 3").closest("tr"));
      expect(ligne.getByRole("button", { name: "Valider" }).disabled).toBe(true);
      expect(!!ligne.getByText("Justificatif manquant")).toBe(true);
      expect(!!ligne.getByLabelText("Joindre un justificatif à REF-3")).toBe(true);
    } finally { DONNEES["GET /mouvements"] = garde; }
  });

  it("l'assistant répond, propose une action et l'exécute après confirmation", async () => {
    await ouvrir("assistant");
    await waitFor(() => screen.getByText(/Modèle : qwen2.5:7b/));
    fireEvent.change(screen.getByLabelText("Votre question"), { target: { value: "Quel est mon solde ?" } });
    fireEvent.click(screen.getByRole("button", { name: /Envoyer/ }));
    await screen.findByText("Votre trésorerie est saine.");
    expect(screen.getByRole("button", { name: "Ouvrir Créances et dettes" })).toBeTruthy();  // bouton de navigation sous la réponse
    expect(screen.getByText("Créer le client Société Test")).toBeTruthy();
    expect(appels.some((a) => a.cle === "POST /agent/executer")).toBe(false);   // rien avant confirmation
    fireEvent.click(screen.getByRole("button", { name: "Confirmer" }));
    await screen.findByText("Client Société Test créé.");
    expect(appels.find((a) => a.cle === "POST /agent/executer").corps).toEqual({ token: "jeton" });
    fireEvent.click(screen.getByRole("button", { name: "Ouvrir Créances et dettes" }));  // en dernier : la navigation quitte l'assistant
    expect(window.location.hash).toBe("#/factures");
  });

  it("réalise une prévision avec une opération validée et avertit si le montant diffère", async () => {
    const prevision = { id_prevision: 7, id_recurrence: null, type_prevision: "DECAISSEMENT", date_prevue: "2026-11-10", montant: 2000000, libelle: "Loyer", id_categorie: null, id_compte: null, statut: "PREVU", id_mouvement: null };
    const garde = { p: DONNEES["GET /previsions"], m: DONNEES["GET /mouvements"] };
    DONNEES["GET /previsions"] = [prevision, { ...prevision, id_prevision: 8, libelle: "Ancienne", statut: "REALISE", id_mouvement: 13 }];
    DONNEES["GET /mouvements"] = [mv(11, "DECAISSEMENT", "VALIDE", 1500000), mv(12, "DECAISSEMENT", "VALIDE", 2000000), mv(13, "DECAISSEMENT", "VALIDE", 1900000)];
    DONNEES["POST /previsions/7/realiser"] = { ...prevision, statut: "REALISE", id_mouvement: 11 };
    try {
      await ouvrir("previsions", "CAISSIER");
      fireEvent.click(await screen.findByRole("tab", { name: /Prévisions saisies/ }));
      await screen.findByRole("button", { name: "Réaliser" });
      expect(screen.queryByRole("button", { name: "Annuler" })).toBeNull();        // le caissier réalise mais n'annule pas
      fireEvent.click(screen.getByRole("button", { name: "Réaliser" }));
      const d = within(screen.getByRole("dialog"));
      const liste = await d.findByRole("combobox");
      expect([...liste.options].map((o) => o.value)).toEqual(["", "12", "11"]);    // déjà utilisée écartée, plus proche en tête
      fireEvent.click(d.getByRole("button", { name: "Réaliser" }));
      expect(d.getByText(/Choisissez l'opération/)).toBeTruthy();
      fireEvent.change(liste, { target: { value: "12" } });
      expect(d.queryByText(/Montant différent/)).toBeNull();
      fireEvent.change(liste, { target: { value: "11" } });
      expect(d.getByText(/Montant différent/)).toBeTruthy();
      expect(appels.some((a) => a.cle === "POST /previsions/7/realiser")).toBe(false);
      const reste = d.queryByRole("radio", { name: /soldée/ });
      if (reste) fireEvent.click(reste);
      fireEvent.click(d.getByRole("button", { name: /^Réaliser/ }));
      await waitFor(() => expect(appels.find((a) => a.cle === "POST /previsions/7/realiser")?.corps).toEqual({ id_mouvement: 11, solder: true }));
      await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    } finally { DONNEES["GET /previsions"] = garde.p; DONNEES["GET /mouvements"] = garde.m; delete DONNEES["POST /previsions/7/realiser"]; }
  });

  it("affiche l'écran de connexion sans jeton", async () => {
    installer("ADMINISTRATEUR");
    window.location.hash = "";
    render(<UIProvider><App /></UIProvider>);
    expect(await screen.findByRole("heading", { name: "Connexion" })).toBeTruthy();
  });
});

describe("location", () => {
  it("sans le contrat signé, propose de le joindre et pas d'encaisser", async () => {
    await ouvrir("locations");
    await screen.findByText("CTR-2026-001");
    expect(screen.getAllByText("Contrat à joindre").length).toBeTruthy();
    fireEvent.click(document.querySelector("tbody tr .actions button"));
    expect(screen.getByRole("menuitem", { name: "Joindre le contrat" })).toBeTruthy();
    expect(screen.queryByRole("menuitem", { name: "Encaisser" })).toBeNull();
  });
  it("le caissier ne peut saisir qu'un paiement en une fois", async () => {
    await ouvrir("locations", "CAISSIER");
    fireEvent.click(await screen.findByRole("button", { name: /Nouveau contrat/ }));
    const d = within(await screen.findByRole("dialog"));
    expect(d.queryByRole("button", { name: "Loyers par mois" })).toBeNull();
    expect(d.getByLabelText("Montant total (Ar)")).toBeTruthy();
  });
});

describe("prévisions en onglets", () => {
  const ongletDe = (nom) => fireEvent.click(screen.getByRole("tab", { name: new RegExp(nom) }));
  it("chaque partie a son onglet et les locations sont détaillées", async () => {
    await ouvrir("previsions");
    await screen.findByText("Détail par période");
    expect(screen.queryByText("Vente attendue")).toBeNull();
    ongletDe("Locations attendues");
    expect(await screen.findByText("CTR-2026-009")).toBeTruthy();
    expect(screen.queryByText("Détail par période")).toBeNull();
    ongletDe("Prévisions saisies");
    expect(await screen.findByText("Vente attendue")).toBeTruthy();
    ongletDe("Récurrentes");
    expect(await screen.findByText("Salaires du personnel")).toBeTruthy();
  });
});

describe("bulle de discussion", () => {
  const bulle = () => screen.queryByRole("button", { name: /Discuter avec l'assistant|Réduire la discussion/ });
  it("ouvre la discussion sur l'écran en cours et garde la conversation", async () => {
    await ouvrir("mouvements");
    await waitFor(() => expect(bulle()).toBeTruthy());
    fireEvent.click(bulle());
    const f = within(screen.getByRole("dialog", { name: "Discussion avec l'assistant" }));
    fireEvent.change(f.getByLabelText("Votre question"), { target: { value: "Bonjour la bulle" } });
    fireEvent.click(f.getByRole("button", { name: "Envoyer" }));
    expect(await f.findByText("Bonjour la bulle")).toBeTruthy();
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Argent");
    fireEvent.click(f.getByRole("button", { name: "Fermer la discussion" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    fireEvent.click(bulle());
    fireEvent.click(screen.getByRole("button", { name: "Agrandir" }));
    await waitFor(() => expect(document.querySelector(".assistant-page")).toBeTruthy());
    expect(screen.getByText("Bonjour la bulle")).toBeTruthy();
    expect(bulle()).toBeNull();
  });
  it("n'apparaît pas pour un rôle sans assistant", async () => {
    await ouvrir("notifications", "ADMINISTRATEUR");
    await screen.findByRole("heading", { level: 1, name: "Notifications" });
    expect(bulle()).toBeNull();
  });
});
