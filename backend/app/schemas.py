from typing import Literal
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from .models import (FrequenceRecurrence, Nature, PeriodeBudget, SensCommande, Statut, StatutCommande, StatutPrevision, StatutRapprochement,
                     TypeCommande, TypeCompte, TypeFacture, TypeMouvement)

Montant = Decimal


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- Auth / utilisateurs ----------
class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class RoleOut(ORM):
    id_role: int
    libelle_role: str
    description: str | None = None


class UtilisateurIn(BaseModel):
    nom: str = Field(min_length=1, max_length=100)
    prenom: str = Field(min_length=1, max_length=100)
    email: EmailStr
    mot_de_passe: str = Field(min_length=8, max_length=100)
    id_role: int


class UtilisateurOut(ORM):
    id_utilisateur: int
    nom: str
    prenom: str
    email: str
    actif: bool
    id_role: int
    role_libelle: str


# ---------- Comptes ----------
class CompteIn(BaseModel):
    libelle_compte: str = Field(min_length=1, max_length=100)
    type_compte: TypeCompte
    numero_compte: str | None = None
    banque: str | None = None
    devise: str = Field(default="MGA", min_length=3, max_length=3)
    solde_initial: Montant = Field(default=Decimal("0"), ge=0, max_digits=15, decimal_places=2)
    seuil_minimum: Montant = Field(default=Decimal("0"), ge=0, max_digits=15, decimal_places=2)
    date_ouverture: date


class CompteUpdate(BaseModel):
    libelle_compte: str | None = None
    numero_compte: str | None = None
    banque: str | None = None
    seuil_minimum: Montant | None = Field(default=None, ge=0)
    actif: bool | None = None


class CompteOut(ORM):
    id_compte: int
    libelle_compte: str
    type_compte: TypeCompte
    numero_compte: str | None
    banque: str | None
    devise: str
    solde_initial: Montant
    seuil_minimum: Montant
    date_ouverture: date
    actif: bool
    solde_actuel: Montant | None = None
    solde_faible: bool = False


# ---------- Referentiels ----------
class CategorieIn(BaseModel):
    libelle_categorie: str = Field(min_length=1, max_length=100)
    nature: Nature
    description: str | None = None
    exige_bon_commande: bool = False
    reservee_reglement: bool = False

    @model_validator(mode="after")
    def _exclusives(self):
        if self.exige_bon_commande and self.reservee_reglement:
            raise ValueError("Une categorie ne peut pas etre a la fois categorie d'achat et categorie de reglement de facture")
        return self


class CategorieOut(ORM, CategorieIn):
    id_categorie: int
    actif: bool
    locative: bool = False


class ClientIn(BaseModel):
    nom_client: str = Field(min_length=1, max_length=150)
    telephone: str | None = None
    email: str | None = None
    adresse: str | None = None


class ClientOut(ORM, ClientIn):
    id_client: int
    actif: bool
    id_fournisseur_lie: int | None = None   # ce client est aussi ce fournisseur
    fournisseur_lie_nom: str | None = None


class FournisseurIn(BaseModel):
    nom_fournisseur: str = Field(min_length=1, max_length=150)
    telephone: str | None = None
    email: str | None = None
    adresse: str | None = None


class FournisseurOut(ORM, FournisseurIn):
    id_fournisseur: int
    actif: bool
    id_client_lie: int | None = None        # ce fournisseur est aussi ce client
    client_lie_nom: str | None = None


class LierFournisseurIn(BaseModel):
    id_fournisseur: int


class ModeOut(ORM):
    id_mode: int
    libelle_mode: str


# ---------- Mouvements ----------
class MouvementIn(BaseModel):
    date_mouvement: date
    libelle: str = Field(min_length=1, max_length=255)
    montant: Montant = Field(gt=0, max_digits=15, decimal_places=2)
    type_mouvement: TypeMouvement
    id_compte: int
    id_categorie: int
    id_mode: int
    id_client: int | None = None
    id_fournisseur: int | None = None
    id_facture: int | None = None
    id_commande: int | None = None       # bon de commande regle en une fois
    reference_paiement: str | None = Field(default=None, max_length=80)
    id_rapprochement: int | None = None  # ecart de rapprochement que l'operation regularise
    reponse_prevision: int | None = Field(default=None, ge=0)  # prevision payee par l'operation ; 0 = aucune
    solder_prevision: bool = False  # paiement inferieur a la prevision : la cloturer entierement

    @field_validator("reference_paiement", mode="before")
    @classmethod
    def _nettoyer_reference(cls, v):
        if isinstance(v, str):
            v = " ".join(v.split())  # espaces superflus retires
            return v or None
        return v


class PrevisionLieeOut(BaseModel):
    id_prevision: int
    libelle: str
    montant: Montant
    date_prevue: date
    solder: bool


class MouvementOut(ORM):
    prevision_liee: PrevisionLieeOut | None = None
    id_mouvement: int
    reference: str
    date_mouvement: date
    libelle: str
    montant: Montant
    type_mouvement: TypeMouvement
    statut: Statut
    piece_justificative: str | None
    justificatif: str | None = None     # PIECE, FACTURE, COMMANDE, RAPPROCHEMENT ; None : manquant
    reference_paiement: str | None = None
    id_commande: int | None = None
    id_compte: int
    id_categorie: int
    id_mode: int
    id_utilisateur: int
    id_client: int | None
    id_fournisseur: int | None
    id_validateur: int | None
    id_facture: int | None
    date_validation: datetime | None
    motif_annulation: str | None
    date_creation: datetime | None
    compte_libelle: str
    categorie_libelle: str
    mode_libelle: str
    utilisateur_nom: str
    id_rapprochement: int | None = None


class AnnulationIn(BaseModel):
    motif: str = Field(min_length=3, max_length=255)


# ---------- Transferts ----------
class TransfertIn(BaseModel):
    date_transfert: date
    montant: Montant = Field(gt=0, max_digits=15, decimal_places=2)
    motif: str | None = None
    id_compte_source: int
    id_compte_destination: int


class TransfertOut(ORM):
    id_transfert: int
    reference: str
    date_transfert: date
    montant: Montant
    motif: str | None
    statut: Statut
    id_compte_source: int
    id_compte_destination: int
    id_utilisateur: int
    motif_annulation: str | None
    source_libelle: str
    destination_libelle: str


# ---------- Factures (creances et dettes) ----------
class FactureIn(BaseModel):
    type_facture: TypeFacture
    date_facture: date
    date_echeance: date
    montant: Montant = Field(gt=0, max_digits=15, decimal_places=2)
    description: str | None = None
    id_client: int | None = None
    id_fournisseur: int | None = None
    id_commande: int | None = None
    id_categorie: int | None = None
    mode_reglement: Literal["UNE_FOIS", "PAR_MOIS"] = "UNE_FOIS"   # PAR_MOIS : plan de mensualites (DG ou responsable financier)
    nb_mensualites: int | None = Field(default=None, ge=2, le=60)
    date_premiere_echeance: date | None = None
    numero_reel: str | None = Field(default=None, max_length=60)   # numero de la facture reelle, si elle existe deja

    @field_validator("numero_reel")
    @classmethod
    def numero_propre(cls, v):
        return (v or "").strip() or None

    @model_validator(mode="after")
    def coherence(self):
        if self.type_facture == TypeFacture.CREANCE and not self.id_client:
            raise ValueError("Une creance necessite un client")
        if self.type_facture == TypeFacture.DETTE and not self.id_fournisseur:
            raise ValueError("Une dette necessite un fournisseur")
        if self.date_echeance < self.date_facture:
            raise ValueError("L'echeance ne peut pas preceder la date de la facture")
        return self


class FactureOut(ORM):
    id_facture: int
    reference: str
    type_facture: TypeFacture
    date_facture: date
    date_echeance: date
    montant: Montant
    description: str | None
    annulee: bool
    id_client: int | None
    id_fournisseur: int | None
    id_commande: int | None = None
    id_categorie: int | None = None
    categorie_libelle: str | None = None
    tiers_nom: str
    montant_paye: Montant = Decimal("0")
    reste: Montant = Decimal("0")
    statut_paiement: str = "NON_PAYEE"
    jours_retard: int = 0
    en_retard: bool = False
    mode_reglement: str = "UNE_FOIS"
    echeances: list[dict] = []                      # plan par mois : numero, date, montant, paye, reste, retard
    date_echeance_courante: date | None = None      # echeance a regler maintenant (la plus ancienne non soldee)
    montant_echeance_courante: Montant = Decimal("0")
    numero_echeance_courante: int = 1
    location: bool = False                          # creance issue d'un contrat de location
    numero_reel: str | None = None                  # facture reelle
    a_document: bool = False


class NumeroReelIn(BaseModel):
    numero_reel: str | None = Field(default=None, max_length=60)

    @field_validator("numero_reel")
    @classmethod
    def numero_propre(cls, v):
        return (v or "").strip() or None


class PaiementIn(BaseModel):
    date_mouvement: date
    montant: Montant = Field(gt=0, max_digits=15, decimal_places=2)
    id_compte: int
    id_mode: int
    id_categorie: int
    libelle: str | None = None
    reference_paiement: str | None = Field(default=None, max_length=80)

    @field_validator("reference_paiement", mode="before")
    @classmethod
    def _nettoyer_reference(cls, v):
        return (" ".join(v.split()) or None) if isinstance(v, str) else v


# ---------- Budgets ----------
class BudgetIn(BaseModel):
    id_categorie: int
    montant_previsionnel: Montant = Field(gt=0, max_digits=15, decimal_places=2)
    periode: PeriodeBudget
    date_debut: date


class BudgetUpdate(BaseModel):
    montant_previsionnel: Montant = Field(gt=0, max_digits=15, decimal_places=2)


class BudgetOut(ORM):
    id_budget: int
    id_categorie: int
    categorie_libelle: str
    montant_previsionnel: Montant
    periode: PeriodeBudget
    date_debut: date
    date_fin: date
    actif: bool
    depenses_reelles: Montant = Decimal("0")
    budget_restant: Montant = Decimal("0")
    taux_consommation: float | None = None
    depassement: Montant = Decimal("0")
    ecart: Montant = Decimal("0")
    etat: str = "RESPECTE"
    # engage = reel valide + previsions de depense encore en attente dans la periode (alerte avant le depassement)
    depenses_prevues: Montant = Decimal("0")
    depenses_commandes: Montant = Decimal("0")  # bons de commande fournisseur non factures + factures issues de commandes restant a payer
    depenses_dettes: Montant = Decimal("0")  # dettes hors achat (sans bon de commande) restant a payer
    engage: Montant = Decimal("0")
    engage_restant: Montant = Decimal("0")
    taux_engage: float | None = None
    risque_depassement: bool = False


# ---------- Previsions ----------
class PrevisionIn(BaseModel):
    type_prevision: TypeMouvement
    date_prevue: date
    montant: Montant = Field(gt=0, max_digits=15, decimal_places=2)
    libelle: str = Field(min_length=1, max_length=255)
    id_categorie: int | None = None
    id_compte: int | None = None


class PrevisionOut(ORM):
    id_prevision: int
    id_recurrence: int | None = None
    type_prevision: TypeMouvement
    date_prevue: date
    montant: Montant
    libelle: str
    id_categorie: int | None
    id_compte: int | None
    statut: StatutPrevision
    id_mouvement: int | None
    reservee_par: str | None = None  # reference de l'operation en attente qui la paiera


class RealisationIn(BaseModel):
    id_mouvement: int
    solder: bool = True


class DoublonIn(BaseModel):
    id_prevision: int | None = None  # vide : ce n'est pas la meme chose
    solder: bool = False


# ---------- Rapprochement ----------
class RapprochementIn(BaseModel):
    id_compte: int
    date_rapprochement: date
    solde_reference: Montant = Field(max_digits=15, decimal_places=2)
    commentaire: str | None = None


class RapprochementOut(ORM):
    id_rapprochement: int
    id_compte: int
    compte_libelle: str
    date_rapprochement: date
    solde_reference: Montant
    solde_comptable: Montant
    ecart: Montant
    statut: StatutRapprochement
    commentaire: str | None
    anomalie: bool
    id_mouvement_ajustement: int | None = None
    ajustement_reference: str | None = None
    ajustement_statut: str | None = None  # BROUILLON | VALIDE | ANNULE


class RegularisationIn(BaseModel):
    commentaire: str | None = Field(default=None, max_length=255)


class ValidationRapprochementIn(BaseModel):
    commentaire: str | None = None


# ---------- Notifications ----------
class NotificationOut(ORM):
    id_notification: int
    type_notification: str
    message: str
    lu: bool
    date_creation: datetime | None


# ---------- Rappels par e-mail ----------
class RappelOut(ORM):
    id_rappel: int
    id_facture: int
    facture_reference: str
    client_nom: str
    type_rappel: str
    etape: int | None
    destinataire: str
    envoye_a: str
    objet: str
    statut: str
    erreur: str | None
    date_envoi: datetime | None


class TestEmailIn(BaseModel):
    destinataire: EmailStr | None = None


# ---------- Gestion des utilisateurs ----------
class UtilisateurUpdate(BaseModel):
    nom: str | None = Field(default=None, min_length=1, max_length=100)
    prenom: str | None = Field(default=None, min_length=1, max_length=100)
    email: EmailStr | None = None
    id_role: int | None = None


class MotDePasseIn(BaseModel):
    mot_de_passe: str = Field(min_length=8, max_length=100)


class ChangementMotDePasseIn(BaseModel):
    ancien: str = Field(min_length=1, max_length=100)
    nouveau: str = Field(min_length=8, max_length=100)


# ---------- Journal d'activité ----------
class JournalOut(ORM):
    id_journal: int
    date_action: datetime
    id_utilisateur: int | None
    utilisateur_nom: str
    adresse_ip: str | None
    action: str
    entite: str | None
    id_entite: int | None
    reference: str | None
    description: str
    details: dict | None = None


# ---------- Devis et bons de commande ----------
class CommandeIn(BaseModel):
    type_commande: TypeCommande
    sens: SensCommande
    numero_document: str | None = Field(default=None, max_length=60)
    date_commande: date
    date_paiement_prevue: date
    montant: Montant = Field(gt=0, max_digits=15, decimal_places=2)
    description: str | None = Field(default=None, max_length=255)
    id_categorie: int | None = None
    id_client: int | None = None
    id_fournisseur: int | None = None

    @model_validator(mode="after")
    def coherence(self):
        if self.sens == SensCommande.CLIENT:
            if not self.id_client:
                raise ValueError("Une commande client necessite un client")
            self.id_fournisseur = None
        else:
            if not self.id_fournisseur:
                raise ValueError("Une commande fournisseur necessite un fournisseur")
            self.id_client = None
        if self.date_paiement_prevue < self.date_commande:
            raise ValueError("Le paiement prevu ne peut pas preceder la date de la commande")
        self.numero_document = (self.numero_document or "").strip() or None
        return self


class LocationIn(BaseModel):
    type_commande: TypeCommande                      # DEVIS : projet de contrat ; BON_COMMANDE : contrat signe
    numero_document: str = Field(min_length=1, max_length=60)
    id_client: int
    description: str = Field(min_length=1, max_length=255)   # ce qui est loue
    date_commande: date                              # date du contrat
    date_debut: date
    date_fin: date
    mode: Literal["UNE_FOIS", "PAR_MOIS"] = "UNE_FOIS"
    montant: Montant | None = Field(default=None, gt=0, max_digits=15, decimal_places=2)   # en une fois : montant total
    date_paiement_prevue: date | None = None
    loyer: Montant | None = Field(default=None, gt=0, max_digits=15, decimal_places=2)     # par mois
    nb_mensualites: int | None = Field(default=None, ge=2, le=60)
    date_premiere_echeance: date | None = None

    @field_validator("numero_document", "description", mode="before")
    @classmethod
    def sans_blancs(cls, v):
        return v.strip() if isinstance(v, str) else v

    @model_validator(mode="after")
    def coherence(self):
        if self.date_fin < self.date_debut:
            raise ValueError("La fin de la location ne peut pas preceder son debut")
        if self.mode == "UNE_FOIS":
            if self.montant is None or self.date_paiement_prevue is None:
                raise ValueError("Indiquez le montant et la date de paiement prevue")
            if self.date_paiement_prevue < self.date_commande:
                raise ValueError("Le paiement prevu ne peut pas preceder la date du contrat")
        else:
            if self.loyer is None or self.nb_mensualites is None or self.date_premiere_echeance is None:
                raise ValueError("Indiquez le loyer mensuel, le nombre de mois et la date du premier loyer")
            if self.date_premiere_echeance < self.date_commande:
                raise ValueError("Le premier loyer ne peut pas preceder la date du contrat")
        return self


class LocationOut(ORM):
    date_debut: date
    date_fin: date
    mode: str
    nb_mensualites: int | None
    date_premiere_echeance: date | None


class CommandeOut(ORM):
    id_commande: int
    reference: str
    type_commande: TypeCommande
    sens: SensCommande
    numero_document: str | None
    date_commande: date
    date_paiement_prevue: date
    montant: Montant
    description: str | None
    id_categorie: int | None = None
    categorie_libelle: str | None = None
    statut: StatutCommande
    motif_annulation: str | None
    id_client: int | None
    id_fournisseur: int | None
    tiers_nom: str
    montant_facture: Montant = Decimal("0")
    reste_a_facturer: Montant = Decimal("0")
    statut_facturation: str = "A_FACTURER"  # DEVIS | A_FACTURER | PARTIELLE | FACTUREE | ENCAISSEE | ANNULEE
    montant_encaisse: Montant = Decimal("0")        # regle en une fois par une recette validee
    recette_enregistree: bool = False                # un reglement en une fois (meme a valider) est deja lie a la commande
    avertissement: str | None = None                 # ex. budget depasse par ce bon de commande fournisseur
    a_document: bool = False                         # PDF d'origine joint
    location: LocationOut | None = None              # renseigne pour un contrat de location


class LectureBonOut(BaseModel):
    """Valeurs proposees a partir d'un PDF : rien n'est enregistre."""
    numero_document: str | None
    type_commande: TypeCommande | None
    date_commande: date | None
    date_paiement_prevue: date | None
    montant: Montant | None
    montant_ht: Montant | None
    taxes: Montant | None
    reference_client: str | None
    description: str | None
    tiers_nom: str | None
    id_tiers: int | None
    alertes: list[str]
    deja_enregistree: str | None = None  # reference d'une commande portant deja ce numero


# ---------- Previsions recurrentes ----------
class PrevisionRecurrenteIn(BaseModel):
    libelle: str = Field(min_length=1, max_length=255)
    type_prevision: TypeMouvement
    montant: Montant = Field(gt=0, max_digits=15, decimal_places=2)
    id_categorie: int | None = None
    frequence: FrequenceRecurrence = FrequenceRecurrence.MENSUEL
    jour_du_mois: int = Field(ge=1, le=31)
    date_debut: date
    date_fin: date | None = None

    @model_validator(mode="after")
    def coherence(self):
        if self.date_fin and self.date_fin < self.date_debut:
            raise ValueError("La date de fin ne peut pas preceder la date de debut")
        return self


class PrevisionRecurrenteOut(ORM):
    id_recurrence: int
    libelle: str
    type_prevision: TypeMouvement
    montant: Montant
    id_categorie: int | None = None
    categorie_libelle: str | None = None
    frequence: FrequenceRecurrence
    jour_du_mois: int
    date_debut: date
    date_fin: date | None
    actif: bool
    nb_a_venir: int = 0
    prochaine_date: date | None = None


class EncaissementCommandeIn(BaseModel):
    id_compte: int
    id_mode: int
    id_categorie: int | None = None
    reference_paiement: str | None = Field(default=None, max_length=80)
    date_mouvement: date | None = None

    @field_validator("reference_paiement", mode="before")
    @classmethod
    def _nettoyer(cls, v):
        return (" ".join(v.split()) or None) if isinstance(v, str) else v


# ---------- Cloture de periode ----------
class ClotureIn(BaseModel):
    date_fin: date
    commentaire: str | None = Field(default=None, max_length=255)


class ReouvertureIn(BaseModel):
    motif: str = Field(min_length=3, max_length=255)


class ClotureOut(ORM):
    id_cloture: int
    date_fin: date
    commentaire: str | None
    actif: bool
    utilisateur_nom: str
    date_creation: datetime
    motif_reouverture: str | None
    date_reouverture: datetime | None
    soldes: list[dict] = []   # photo des soldes par compte a la date de cloture
