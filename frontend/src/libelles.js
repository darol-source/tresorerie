export const ROLES_LIB = {
  ADMINISTRATEUR: "Administrateur", DIRECTEUR_GENERAL: "Directeur général", RESPONSABLE_FINANCIER: "Responsable financier",
  CAISSIER: "Caissier", COMPTABLE: "Comptable",
};
export const TYPE_MV = { ENCAISSEMENT: "Recette", DECAISSEMENT: "Dépense" };
export const TYPE_COMPTE = { CAISSE: "Caisse", BANQUE: "Banque", MOBILE_MONEY: "Mobile Money" };

// [libellé, ton]
export const STATUT_MV = { BROUILLON: ["En attente", "attente"], VALIDE: ["Validé", "ok"], ANNULE: ["Annulé", "ko"] };
export const STATUT_FACTURE = { NON_PAYEE: ["Non payée", "attente"], PARTIELLE: ["Partielle", "info"], PAYEE: ["Payée", "ok"], ANNULEE: ["Annulée", "ko"] };
export const STATUT_COMMANDE = { DEVIS: ["Devis", "attente"], A_FACTURER: ["À facturer", "attente"], PARTIELLE: ["Partiellement facturée", "info"], FACTUREE: ["Facturée", "ok"], ENCAISSEE: ["Encaissée", "ok"], ANNULEE: ["Annulée", "ko"] };
export const STATUT_RAPPRO = { EN_COURS: ["En cours", "attente"], VALIDE: ["Validé", "ok"] };
export const STATUT_ENVOI = { ENVOYE: ["Envoyé", "ok"], ECHEC: ["Échec", "ko"], EN_COURS: ["En cours", "attente"] };
export const BUDGET_ETAT = { RESPECTE: ["Respecté", "ok"], EXACT: ["Atteint", "info"], DEPASSE: ["Dépassé", "ko"] };

// ---- journal d'activité ----
export const ENTITES_LIB = {
  UTILISATEUR: "Utilisateur", COMPTE: "Compte", CATEGORIE: "Catégorie", CLIENT: "Client", FOURNISSEUR: "Fournisseur", MOUVEMENT: "Opération",
  TRANSFERT: "Transfert", FACTURE: "Facture", COMMANDE: "Commande", CLOTURE: "Clôture", RECURRENCE: "Prévision récurrente", BUDGET: "Budget", PREVISION: "Prévision", RAPPROCHEMENT: "Rapprochement",
};
const VERBES = {
  CREE: ["Création", "ok"], MODIFIE: ["Modification", "info"], VALIDE: ["Validation", "ok"], ANNULE: ["Annulation", "ko"], SUPPRIME: ["Suppression", "ko"],
  DESACTIVE: ["Désactivation", "attente"], REACTIVE: ["Réactivation", "ok"], REALISE: ["Réalisation", "ok"], BROUILLON: ["Remise en attente", "attente"], PREVU: ["Remise en prévision", "attente"],
};
const SPECIALES = {
  CONNEXION: ["Connexion", "neutre"], CONNEXION_ECHEC: ["Connexion refusée", "ko"], EXPORT: ["Export", "info"], RAPPEL_EMAIL: ["Rappel e-mail", "info"],
  RELEVE_IMPORTE: ["Import de relevé", "info"], EMAIL_TEST: ["E-mail de test", "neutre"], MOT_DE_PASSE_MODIFIE: ["Mot de passe modifié", "attente"], ROLE_MODIFIE: ["Rôle modifié", "attente"],
};
// code d'action -> [libellé, ton]
export const libAction = (code) => SPECIALES[code] || VERBES[code.slice(code.lastIndexOf("_") + 1)] || [code, "neutre"];

export const CHAMPS_LIB = {
  libelle: "Libellé", montant: "Montant", date_mouvement: "Date", type_mouvement: "Type", statut: "Statut", id_compte: "Compte (n°)", id_categorie: "Catégorie (n°)",
  id_mode: "Mode de paiement (n°)", id_client: "Client (n°)", id_fournisseur: "Fournisseur (n°)", id_facture: "Facture (n°)", reference: "Référence", motif_annulation: "Motif d'annulation",
  id_validateur: "Validé par (n°)", date_validation: "Date de validation", piece_justificative: "Pièce jointe", nom_client: "Nom", nom_fournisseur: "Nom", telephone: "Téléphone",
  email: "E-mail", adresse: "Adresse", actif: "Actif", nom: "Nom", prenom: "Prénom", id_role: "Rôle (n°)", mot_de_passe: "Mot de passe", libelle_compte: "Libellé", type_compte: "Type de compte",
  numero_compte: "N° de compte", banque: "Banque", devise: "Devise", solde_initial: "Solde initial", seuil_minimum: "Seuil minimum", date_ouverture: "Date d'ouverture",
  libelle_categorie: "Nom", nature: "Nature", description: "Description", date_transfert: "Date", motif: "Motif", id_compte_source: "Compte source (n°)", id_compte_destination: "Compte destinataire (n°)",
  type_facture: "Type", date_facture: "Date de facture", date_echeance: "Échéance", annulee: "Annulée", montant_previsionnel: "Montant prévisionnel", periode: "Période", date_debut: "Début", date_fin: "Fin",
  type_prevision: "Type", date_prevue: "Date prévue", date_rapprochement: "Date", solde_reference: "Solde réel / relevé", solde_comptable: "Solde comptable", ecart: "Écart", commentaire: "Commentaire",
};

// Champ « référence du paiement » : intitulé et obligation selon le mode. Obligatoire pour une recette hors espèces
// (le serveur applique la même règle ; ceci ne sert qu'à guider la saisie).
export const champReference = (mode, recette = true) => {
  const m = (mode || "").toUpperCase();
  const requis = recette && !!m && m !== "ESPECES";
  const base = m === "MOBILE_MONEY" ? "Référence Mvola / Orange Money / Airtel Money"
    : m === "VIREMENT" ? "Référence bancaire (virement)"
    : m === "CHEQUE" ? "Numéro du chèque" : "Référence du paiement";
  return {
    label: requis ? base : `${base} (facultatif)`,
    aide: requis ? "À copier depuis le SMS de l'opérateur ou le relevé de la banque" : "N° de reçu ou de transaction, pour retrouver le paiement",
    requis,
  };
};
