"""Mode d'emploi de l'application, pour l'assistant (modele d'IA et assistant integre).

Chaque sujet decrit un ecran ou une regle tels que le code les applique. QUAND UNE REGLE CHANGE, METTRE CE FICHIER A JOUR.

Module PUR (bibliotheque standard uniquement). « page » reprend les cles de PAGES dans frontend/src/App.jsx.
« mots » : (expression reguliere sur le texte normalise : minuscules, sans accents ni ponctuation, poids)."""
import re

DG, RF, CAISSIER, COMPTABLE = "directeur général", "responsable financier", "caissier", "comptable"


def S(titre: str, page: str | None, mots: list[tuple[str, int]], texte: str) -> dict:
    return {"titre": titre, "page": page, "mots": mots, "texte": texte.strip()}


SUJETS = {
    "roles": S("Rôles et droits", None, [(r"\broles?\b|\bdroits?\b|permission|autorisation", 5), (r"directeur|responsable financier|caissier|comptable|administrateur", 2)], """
Chaque utilisateur a un seul rôle.
- Directeur général : tout ce qui concerne l'argent. Il est le seul à valider les opérations (quel que soit le montant), à annuler une opération validée, un transfert, une facture ou une commande, à confirmer un devis, à clôturer ou rouvrir une période et à valider un rapprochement.
- Responsable financier : saisie, comptes, catégories, tiers, budgets, prévisions, rapprochement, rappels, paiement par mois. Il ne valide pas.
- Caissier : saisit les recettes, dépenses, transferts, factures et commandes, et réalise les prévisions. Il ne valide pas.
- Comptable : consultation, rapprochement (écarts compris, par le bouton « Régulariser ») et journal d'activité. Il ne saisit pas d'opération.
- Administrateur : gère les utilisateurs et consulte le journal. Il n'a aucun accès à la trésorerie ni à l'assistant.
Le menu n'affiche que les écrans permis à votre rôle. La bulle en bas à droite ouvre la discussion avec l'assistant sur n'importe quel écran ; « Agrandir » l'affiche en pleine page.
Sections : Accueil, À traiter, Argent, Ventes, Location, Achats, Planification, Contrôle, Rapports, Paramètres ; la recherche, « Nouveau », l'assistant et les notifications sont en haut de l'écran."""),

    "a_traiter": S("À traiter", "a-traiter", [(r"a traiter|a faire|qu est ce qui m attend|mes taches", 9)], f"""
Menu « À traiter », onglet « À faire » : ce qui attend une action selon votre rôle. Opérations à valider ({DG}), écarts de rapprochement, créances et dettes en retard ou à échéance sous 7 jours, commandes à régler, prévisions dépassées, budgets à surveiller, et vos saisies en attente de validation.
Cliquez sur une ligne pour ouvrir l'écran concerné. Le nombre affiché dans le menu compte les actions."""),

    "recherche_globale": S("Recherche globale", None, [(r"recherche globale|rechercher partout|barre de recherche", 10)], """
Le champ « Rechercher partout », en haut de l'écran, retrouve par nom, numéro ou montant : opérations, transferts, créances, dettes, devis, commandes, clients, fournisseurs et comptes.
Choisir un résultat ouvre son écran, filtré sur cet élément."""),

    "tableau_de_bord": S("Tableau de bord", "dashboard", [(r"tableau de bord", 6), (r"indicateurs?|graphiques?", 3), (r"autonomie|scenario prudent|marge disponible|decisions? a prendre|taux de reglement|anciennete", 6)], """
Écran « Tableau de bord » (Accueil). En haut : solde total, disponible au-dessus des seuils, autonomie, résultat du mois et solde attendu dans 30 jours.
Quatre vues : « Décider » (décisions classées avec un bouton vers l'écran concerné, soldes et seuils par compte, solde à venir sur 30 jours, 90 jours ou 6 mois, entrées et sorties attendues) ; « Recettes et dépenses » (12 mois, résultat net, rythme du mois, catégories, principaux clients et fournisseurs, sur le mois, 90 jours ou l'année) ; « Créances et dettes » (ancienneté et plus gros retards, taux de règlement) ; « Suivi des budgets ».
Autonomie : nombre de mois couverts par le solde actuel au rythme des dépenses des 90 derniers jours, sans nouvelle recette ; il faut au moins 30 jours d'historique.
Disponible au-dessus des seuils : solde total moins la somme des seuils minimums.
Scénario prudent : les encaissements déjà en retard ne rentrent pas.
Chaque graphique a un bouton « Chiffres » qui affiche son tableau.
Seules les opérations validées comptent dans les soldes. Les comptes d'une autre devise que la devise principale ne sont pas additionnés."""),

    "operations": S("Saisir une recette ou une dépense", "mouvements", [(r"recettes?|depenses?|operations?|encaissements?|decaissements?", 3), (r"saisi\w*|enregistr\w*|ajout\w*|modifi\w*|corrig\w*", 2)], f"""
Menu Argent, onglet « Recettes et dépenses », bouton « Nouvelle opération » ({DG}, {RF}, {CAISSIER}).
Indiquez la date, le montant, le libellé, la catégorie, le mode de paiement puis le compte, qui doit correspondre au mode.
Pour une recette payée autrement qu'en espèces, la référence du paiement est obligatoire et ne peut pas servir deux fois.
L'opération est enregistrée « en attente » : elle ne modifie le solde qu'après validation.
Une opération en attente se modifie en ouvrant sa ligne. Une opération validée ne se modifie pas : elle s'annule puis se ressaisit.
Avec la catégorie « Écart de rapprochement » ({DG}, {RF}), choisissez l'écart à régulariser dans la liste : le formulaire se remplit seul.
Vente ou achat (catégorie qui exige un bon de commande) : choisissez ensuite le « Bon de commande à régler » dans la liste. Elle propose les bons confirmés à payer en une fois (montant entier) et les créances ou dettes issues d'un bon (paiement partiel possible). Montant, libellé et client ou fournisseur sont repris. Le bon doit d'abord être enregistré dans Ventes ou Achats.
Pièce justificative : facultative à la saisie, obligatoire pour la validation. Joignez-la à la saisie, ou ensuite en ouvrant la ligne. Le document joint à la facture ou au bon de commande lié suffit, tout comme le rapprochement pour une régularisation d'écart. Le filtre « Justificatif : manquant » montre les opérations à compléter. Après validation, la pièce ne se remplace plus."""),

    "validation": S("Valider, refuser ou annuler une opération", "validations", [(r"valid\w*", 4), (r"refus\w*|annul\w*", 3), (r"en attente|brouillon", 2), (r"operation|depense|recette", 1)], f"""
Seul le {DG} valide, dans le menu À traiter, écran « Validations », quel que soit le montant. Il peut aussi refuser, avec un motif.
La validation est refusée sans justificatif, si le bon de commande exigé manque ou est annulé, si le solde du compte est insuffisant pour une dépense, si la période est clôturée, si le montant dépasse le reste de la facture ou si le compte ne correspond pas au mode de paiement.
Annulation (motif obligatoire, depuis Argent, « Recettes et dépenses ») : une opération en attente peut être annulée par son auteur ou le {DG} ; une opération validée seulement par le {DG}, et pas si le solde du compte deviendrait négatif.
Rien n'est supprimé : l'opération annulée reste visible."""),

    "modes_paiement": S("Mode de paiement, compte et référence", "mouvements", [(r"modes? de paiement", 11), (r"virement|cheque|especes|mobile money|mvola|orange money|airtel", 3), (r"reference (de |du )?paiement|reference obligatoire", 6)], """
Le mode de paiement se choisit avant le compte et impose le type de compte : espèces vers une caisse ; virement ou chèque vers un compte bancaire ; Mobile Money vers un compte Mobile Money.
S'il n'existe qu'un compte compatible, il est choisi automatiquement. S'il n'en existe aucun, créez-le dans Argent, onglet « Comptes ».
La référence du paiement (SMS de l'opérateur ou relevé de la banque) est obligatoire pour une recette hors espèces et doit être unique."""),

    "justificatif": S("Pièce justificative", "mouvements", [(r"justificati\w*|piece jointe|joindre|scan|fichier joint", 7)], f"""
Dans Argent, « Recettes et dépenses », ajoutez le fichier lors de la saisie, ou ouvrez la ligne de l'opération puis choisissez le fichier ({DG}, {RF}, {CAISSIER}).
Formats : PDF, JPG ou PNG, 5 Mo maximum. La même fiche permet de le télécharger."""),

    "transferts": S("Transfert entre comptes", "transferts", [(r"transfer\w*", 7), (r"virement interne|deplacer de l argent|d un compte a (un )?autre", 6)], f"""
Menu Argent, onglet « Transferts » ({DG}, {RF}, {CAISSIER}) : date, montant, compte source, compte destination et motif.
Le transfert est pris en compte immédiatement. Il faut deux comptes actifs, différents, de même devise, et un solde suffisant sur le compte source.
Il ne change pas le total de la trésorerie. Seul le {DG} peut l'annuler, si le compte destinataire reste positif et la période ouverte."""),

    "factures": S("Créances et dettes", "factures", [(r"creances?|dettes?|factures?", 4), (r"cre\w+|nouvel\w+|enregistr\w*|annul\w*", 1)], f"""
Les créances sont dans le menu Ventes, onglet « Créances » ; les dettes dans le menu Achats, onglet « Dettes ». Une créance est ce qu'un client vous doit, une dette ce que vous devez à un fournisseur. Ce n'est ni une recette ni une dépense tant que ce n'est pas payé.
- Créance : bouton « Créer depuis un bon de commande », puis choisissez le bon client.
- Dette d'achat : « Achat : depuis un bon de commande ».
- Autre dette (hors achat) : « Nouvelle dette », avec sa catégorie.
Facture réelle (facultatif) : le « N° de la facture réelle » et son document (PDF ou photo) se saisissent à la création, ou plus tard par le menu de la ligne, « Renseigner la facture réelle ». Le filtre « Facture réelle » montre les numéros à renseigner. Un même numéro ne s'enregistre pas deux fois pour le même tiers ; chaque correction est inscrite au journal. Le document joint ne se remplace pas.
La saisie est permise au {DG}, au {RF} et au {CAISSIER}. Seul le {DG} annule une facture, et seulement si rien n'a été payé."""),

    "paiement_facture": S("Encaisser ou payer une facture", "factures", [(r"(encaiss\w*|paye\w*|paie\w*|paiement|regl\w+)( \w+){0,3} (factures?|creances?|dettes?)", 9), (r"paiement partiel|solder (une |la )?(facture|creance|dette)", 8)], f"""
Dans Ventes, « Créances » (ou Achats, « Dettes »), ouvrez le menu de la ligne puis « Encaisser » (créance) ou « Payer » (dette) : date, montant, mode de paiement, compte, référence et catégorie.
Un paiement partiel est possible. Le paiement est créé en attente : le reste à régler ne baisse qu'après sa validation par le {DG}."""),

    "mensualites": S("Paiement par mois", "factures", [(r"mensualite\w*|echeancier|par mois|echelonn\w*|facilite de paiement|plusieurs fois", 8)], f"""
À la création d'une créance ou d'une dette depuis un bon de commande, choisissez « Par mois » ({DG} ou {RF}) : 2 à 60 mensualités et la date de la première.
La dernière mensualité ne doit pas dépasser la date de paiement prévue du bon. Les paiements couvrent d'abord la mensualité la plus ancienne.
Le menu de la facture donne accès à son « Échéancier »."""),

    "location": S("Location", "locations", [(r"\blocations?\b|locatif\w*|\bloyers?\b|\blouer?\b|\blouons\b", 8)], f"""
Menu Location, bouton « Nouveau contrat » ({DG}, {RF}, {CAISSIER}) : numéro du contrat, client, ce qui est loué, date du contrat, période louée, paiement et contrat signé (PDF, JPG ou PNG).
« Projet » : non signé, absent des prévisions sauf si vous demandez les devis ; le {DG} le confirme. « Contrat signé » : compté dans les prévisions.
Paiement en une fois : « Encaisser » le montant entier, ou « Créer la créance » pour des paiements partiels avant la date prévue.
Loyers par mois ({DG} ou {RF}) : la créance et son échéancier sont créés à la signature, et chaque loyer entre dans les prévisions à sa date. Encaissez-les dans Ventes, « Créances ».
Aucun encaissement n'est accepté tant que le contrat signé n'est pas joint. Chaque loyer encaissé demande aussi son justificatif ; pour un paiement en une fois sur le contrat, le contrat suffit.
Dans une recette, la catégorie Locatif demande de choisir le contrat à encaisser.
Seul le {DG} annule un contrat, tant qu'aucun loyer n'est saisi. Un contrat ne se modifie pas."""),

    "commandes": S("Devis et bons de commande", "commandes", [(r"bons? de commande|\bdevis\b|commandes?", 6), (r"confirm\w*", 1)], f"""
Commandes clients : menu Ventes, onglet « Devis et commandes clients ». Commandes fournisseurs : menu Achats, onglet « Commandes fournisseurs ». Bouton « Nouvelle commande » ({DG}, {RF}, {CAISSIER}).
Un devis n'entre pas dans les prévisions (sauf si vous le demandez) ; le {DG} le « confirme » en bon de commande.
Un bon de commande se règle de deux façons : en une fois (« Encaisser » ou « Décaisser », opération à valider), ou par une créance ou une dette créée depuis le bon, avant la date de paiement prévue.
Importer un PDF : dans « Nouvelle commande », « Importer le PDF » lit le numéro, la date, le total, le délai de paiement et le tiers d'un bon de commande au modèle « Commande n° ... ». Vérifiez les valeurs face au document, puis enregistrez : le PDF reste joint. Les scans et les photos ne sont pas lus. Un même numéro ne s'enregistre pas deux fois pour le même tiers.
La facture porte sur la totalité du bon. Un bon qui a déjà un règlement ou une facture ne peut pas en recevoir un second.
Seul le {DG} annule une commande. Une commande facturée ne se modifie plus."""),

    "tiers": S("Clients et fournisseurs", "tiers", [(r"clients?|fournisseurs?|tiers", 3), (r"cre\w+|ajout\w*|modifi\w*|desactiv\w*|lier|a la fois", 2)], f"""
Menu Ventes, onglet « Clients », ou menu Achats, onglet « Fournisseurs » : le {DG} et le {RF} créent, modifient et désactivent les fiches (nom, téléphone, e-mail, adresse).
Un même tiers peut être à la fois client et fournisseur. L'e-mail du client est nécessaire pour les rappels."""),

    "comptes": S("Comptes de trésorerie", "comptes", [(r"comptes? (de tresorerie|bancaire|caisse)|nouveau compte|seuil minimum|solde initial", 7), (r"\bcomptes?\b", 3), (r"cre\w+|ajout\w*|modifi\w*|desactiv\w*", 1)], f"""
Menu Argent, onglet « Comptes » : le {DG} et le {RF} créent un compte (caisse, banque ou Mobile Money) avec sa devise, son solde initial, son seuil minimum et sa date d'ouverture.
Solde = solde initial + recettes validées - dépenses validées + transferts reçus - transferts émis. Il ne se modifie jamais à la main.
Un compte se désactive au lieu d'être supprimé. Sous le seuil minimum, une alerte apparaît."""),

    "categories": S("Catégories", "categories", [(r"categories?", 6)], f"""
Menu Paramètres, onglet « Catégories » ({DG} et {RF} pour modifier). Une catégorie est de nature recette ou dépense.
« Exige un bon de commande » : les achats ou ventes de cette catégorie passent par un bon de commande.
« Réservée au règlement de facture » : utilisable seulement pour encaisser ou payer une facture.
La nature d'une catégorie déjà utilisée est figée. Une catégorie se désactive au lieu d'être supprimée."""),

    "budgets": S("Budgets", "budgets", [(r"budgets?", 7)], f"""
Menu Planification, onglet « Budgets » ({DG} et {RF} pour créer, modifier, désactiver) : une catégorie de dépense, un montant, une période (mensuelle, trimestrielle ou annuelle) et une date de début.
L'écran compare les dépenses validées au montant prévu et signale les budgets à surveiller ou dépassés. L'engagé ajoute à ces dépenses les prévisions en attente, les commandes fournisseurs en cours et les dettes à payer de la catégorie, à échéance dans la période. Un seul budget actif par catégorie et par période."""),

    "previsions": S("Prévisions de trésorerie", "previsions", [(r"previsions?|previsionnel", 6)], f"""
Menu Planification, onglet « Prévisions ». La page a quatre onglets : « Vue d'ensemble » (totaux, courbe, détail par période), « Locations attendues » (chaque loyer ou paiement de location : date, client, contrat, montant), « Prévisions saisies » (avec « Réaliser » et « Annuler ») et « Récurrentes ». La durée se choisit : 3, 6 ou 12 mois. solde actuel + encaissements prévus - décaissements prévus, avec les périodes à risque. Il additionne les prévisions saisies, les échéances des factures ouvertes et les bons de commande non facturés (les devis sur demande).
Le {DG} et le {RF} créent et annulent une prévision. Une prévision n'a pas de brouillon : elle est prévue, réalisée ou annulée.
Ne saisissez pas de prévision pour une facture déjà enregistrée : elle serait comptée deux fois."""),

    "realiser": S("Réaliser une prévision", "previsions", [(r"realis\w+( \w+){0,3} previsions?|previsions?( \w+){0,3} realis\w+|bouton realiser|prevision payee|compte\w* deux fois|double comptage", 10)], f"""
Le plus simple : à la saisie d'une recette ou d'une dépense qui ressemble à une prévision, le formulaire demande quelle prévision elle paie, ou « Aucune ». La validation réalise alors la prévision toute seule ; un refus la laisse attendue.
Montant inférieur à la prévision : choisissez « Soldé » (la prévision est close) ou « Il reste » (le solde reste attendu).
Oublis : « À traiter » et « Prévisions » listent les opérations validées qui ressemblent à une prévision encore attendue, avec « C'est la même » ou « Non ».
À la main : dans « Prévisions », cliquez sur « Réaliser » et choisissez une opération validée, du même sens et pas déjà utilisée ({DG}, {RF}, {CAISSIER}).
La prévision réalisée sort du calcul, ce qui évite de compter deux fois. Si l'opération est annulée, elle redevient prévue."""),

    "recurrentes": S("Prévisions récurrentes", "previsions", [(r"recurren\w*|salaires?|loyers?|abonnements?|chaque mois|charges? fixes?|repetitive", 8)], f"""
Dans « Prévisions », onglet « Récurrentes » ({DG} et {RF}) : libellé, montant, rythme (mensuel, trimestriel, annuel), jour du mois et dates.
L'application crée les prévisions des 12 prochains mois. « Modifier » s'applique aux mois à venir ; « Arrêter » annule les prévisions futures et conserve le passé."""),

    "rapprochement": S("Rapprochement bancaire et contrôle de caisse", "rapprochement", [(r"rapprochement|rapprocher|releve|controle de caisse|ecarts?|regularis\w*", 7)], f"""
Menu Contrôle, onglet « Rapprochement » ({DG}, {RF}, {COMPTABLE}) : choisissez le compte, la date et le solde réel de la caisse ou du relevé ; l'écart avec le solde de l'application est calculé.
Un relevé CSV (colonnes date;libelle;montant) peut être importé : les lignes sont associées aux opérations de même montant à 3 jours près.
Un écart se justifie par un commentaire ou se régularise : par le bouton « Régulariser l'écart », ou en saisissant une recette (excédent) ou une dépense (manquant) avec la catégorie « Écart de rapprochement » et en choisissant l'écart dans la liste ({DG} et {RF}). Montant, compte et date sont alors repris du rapprochement. L'opération reste à valider.
Seul le {DG} valide un rapprochement."""),

    "clotures": S("Clôture de période", "clotures", [(r"clotur\w*|rouvrir|reouvrir|periode (fermee|verrouillee|close)", 8)], f"""
Menu Contrôle, onglet « Clôtures » : seul le {DG} clôture jusqu'à une date, ou rouvre la dernière clôture avec un motif.
Il faut d'abord valider ou annuler toutes les opérations en attente jusqu'à cette date.
Ensuite, aucune opération ni transfert daté de la période ne peut être créé, validé ou annulé. Une erreur se corrige par une écriture datée après la clôture."""),

    "rapports": S("Rapports et exports", "rapports", [(r"rapports?|export\w*|excel|xlsx|\bpdf\b|\bcsv\b|imprim\w*|telecharger", 5)], """
Écran « Rapports », onglet « Synthèse » : choisissez une période pour voir solde initial, recettes, dépenses, solde final, catégories et comparaison avec la période précédente.
Onglet « Réel et prévisions » : courbes comparant sur 3, 6 ou 12 mois le solde réel au solde prévu et au solde à venir (3 mois), les recettes et les dépenses réelles aux prévues, et l'écart de solde par mois. Le prévu d'un mois réunit les prévisions saisies et les échéances des créances et dettes de ce mois ; le solde prévu part du solde réel de début de mois.
Exports : PDF ou Excel depuis « Rapports », « Créances » et « Dettes » (toutes les factures de l'écran, sans les filtres) ; Excel, PDF ou CSV depuis « Recettes et dépenses » et « Journal d'activité »."""),

    "rappels": S("Rappels par e-mail", "rappels", [(r"rappels?|relanc\w+|e ?mail|courriel|smtp", 6)], f"""
Pour une facture : menu Ventes, « Créances », menu de la ligne, « Envoyer un rappel » ({DG}, {RF}, {CAISSIER}).
Menu Paramètres, onglet « Rappels par e-mail » ({DG}, {RF}) : aperçu, envoi groupé et historique. Le calendrier (par défaut 3 jours avant, le jour même, puis 1, 7 et 15 jours après) et l'envoi automatique se règlent dans le fichier .env.
Le client doit avoir une adresse e-mail. En mode test, tous les messages partent vers l'adresse de test."""),

    "journal": S("Journal d'activité", "journal", [(r"journal|tracabilite|qui a (fait|valide|saisi|annule|modifie|cree|supprime)|audit", 8)], f"""
Menu Contrôle, onglet « Journal d'activité » ({DG}, {RF}, {COMPTABLE}, administrateur) : qui a fait quoi et quand, avec les valeurs avant et après, filtres et export.
Il est en écriture seule : aucune ligne ne peut être modifiée ni supprimée. Pour ces mêmes rôles, la fiche d'une opération affiche aussi son historique."""),

    "notifications": S("Notifications", "notifications", [(r"notifications?|alertes?|\bcloche\b", 6)], f"""
La cloche en haut de l'écran ouvre les notifications : solde sous le seuil, factures à échéance ou en retard, budgets à surveiller ou dépassés, opérations validées ou refusées, et pour le {DG} les opérations en attente.
Elles peuvent être marquées comme lues."""),

    "utilisateurs": S("Utilisateurs et mot de passe", "utilisateurs", [(r"utilisateurs?|mot de passe|\bconnexion\b|se connecter|compte d acces", 7)], """
Menu Paramètres, onglet « Utilisateurs », réservé à l'administrateur : créer un compte, changer le rôle, désactiver, réactiver, réinitialiser un mot de passe (8 caractères minimum).
Chacun change son propre mot de passe par le menu de profil, en haut à droite. Mot de passe oublié : demandez à l'administrateur.
Écran de connexion : le bouton « Afficher » montre le mot de passe saisi et un avis signale la touche Verr. Maj. Après 5 essais refusés, la connexion est bloquée 15 minutes ; la réinitialisation du mot de passe par l'administrateur débloque le compte."""),

    "listes": S("Rechercher, filtrer et trier les listes", None, [(r"filtr\w*|\btrier\b|\btri\b|recherch\w*|pagination|retrouver", 6)], """
Chaque liste a une zone de recherche (touche / pour y aller), des filtres, une période et « Effacer les filtres ».
Cliquez sur un en-tête de colonne pour trier. Au-delà de 25 lignes, la liste est découpée en pages."""),

    "assistant": S("Ce que fait l'assistant", "assistant", [(r"assistant|intelligence artificielle|\bia\b", 5)], """
L'assistant répond sur les données et sur l'utilisation de l'application, selon votre rôle.
Il peut préparer la création d'un client, d'un fournisseur, d'une recette, d'une dépense, d'une dette hors achat ou d'une prévision : rien n'est enregistré sans votre confirmation.
Il ne valide, n'annule et ne modifie rien. Les transferts, bons de commande, budgets, comptes, rapprochements et clôtures se saisissent dans leur écran."""),
}

# Une question sur la facon de faire (et non sur les chiffres) : « comment… », « ou se trouve… », « qui peut… ».
# « Puis-je payer… ? » reste une question de faisabilite, « comment va / evolue… » une question sur les donnees.
QUESTION_USAGE = re.compile(
    r"^(?:(?:bonjour|salut|svp|stp|dis moi|explique(?:z)? ?moi) )?(?:"
    r"comment (?:faire|je |on |puis je|peut on|est ce qu|[a-z]+(?:er|ir|re)\b|fonctionnent?\b|marchent?\b|utiliser|se calcule|est calcule)|"
    r"ou (?:est ce qu|puis je|peut on|se |trouver|voir|saisir|creer|ajouter|valider)|ou est (?:le|la|l|les) (?:bouton|ecran|page|menu)|"
    r"a quoi (?:sert|servent)|c est quoi (?!mon\b|ma\b|mes\b|le solde)|que signifie|qu est ce qu(?:e)? (?:un|une)\b|"
    r"qui (?:peut|a le droit|valide|cloture)\b|quel(?:le)?s? (?:sont |est )?(?:le |la |les )?(?:regles?|droits|roles?)\b|"
    r"pourquoi (?:je ne|on ne|ne puis je|impossible|le bouton)|"
    r"(?:est ce que je peux|puis je|peut on|je veux savoir comment) (?!payer|regler|decaisser|depenser|me permettre|virer|rembourser))")

# Demande de faire une action que l'assistant ne fait pas : il explique la marche a suivre.
ACTION_HUMAINE = re.compile(r"^(?:peux tu |pouvez vous )?(?:fais|faire|transfere[rz]?|vire[rz]?|valide[rz]?|annule[rz]?|cloture[rz]?|"
                            r"rouvr\w+|supprime[rz]?|modifie[rz]?|desactive[rz]?|confirme[rz]?|rapproche[rz]?|envoie|envoyer|relance[rz]?) \w+")
# Saisie d'un element qui se cree dans son ecran (verbe puis objet).
SAISIE_ECRAN = re.compile(r"^(?:\w+ )??\w+ (?:(?:un|une|le|la|des|nouveau|nouvelle) )*"
                          r"(?:transferts?|virement interne|bon de commande|devis|commande|budget|compte|rapprochement|cloture|categorie|"
                          r"utilisateur|(?:prevision )?recurren\w+)\b")


def chercher(n: str) -> list[str]:
    """Sujets correspondant au texte normalise, le plus pertinent d'abord (liste vide si aucun)."""
    scores = {cle: sum(poids for motif, poids in s["mots"] if re.search(motif, n)) for cle, s in SUJETS.items()}
    return sorted((c for c in scores if scores[c] >= 3), key=lambda c: -scores[c])


def sommaire() -> str:
    return ", ".join(f"{cle} ({s['titre']})" for cle, s in SUJETS.items())


def lire(sujet: str) -> dict:
    s = SUJETS[sujet]
    return {"sujet": sujet, "titre": s["titre"], "ecran": s["page"], "mode_emploi": s["texte"]}
