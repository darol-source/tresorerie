import enum
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean, CheckConstraint, Index, Text, UniqueConstraint, Date, DateTime, Enum as SAEnum, ForeignKey,
    Numeric, String, func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


class TypeCompte(str, enum.Enum):
    CAISSE = "CAISSE"
    BANQUE = "BANQUE"
    MOBILE_MONEY = "MOBILE_MONEY"


class Nature(str, enum.Enum):
    RECETTE = "RECETTE"
    DEPENSE = "DEPENSE"


class TypeMouvement(str, enum.Enum):
    ENCAISSEMENT = "ENCAISSEMENT"
    DECAISSEMENT = "DECAISSEMENT"


class Statut(str, enum.Enum):
    BROUILLON = "BROUILLON"
    VALIDE = "VALIDE"
    ANNULE = "ANNULE"


def enum_col(e, length=20):
    return SAEnum(e, native_enum=False, length=length)


class Role(Base):
    __tablename__ = "role"
    id_role: Mapped[int] = mapped_column(primary_key=True)
    libelle_role: Mapped[str] = mapped_column(String(50), unique=True)
    description: Mapped[str | None] = mapped_column(String(255))


class Utilisateur(Base):
    __tablename__ = "utilisateur"
    id_utilisateur: Mapped[int] = mapped_column(primary_key=True)
    nom: Mapped[str] = mapped_column(String(100))
    prenom: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(150), unique=True)
    mot_de_passe: Mapped[str] = mapped_column(String(255))
    actif: Mapped[bool] = mapped_column(Boolean, default=True)
    id_role: Mapped[int] = mapped_column(ForeignKey("role.id_role"))
    role: Mapped[Role] = relationship(lazy="joined")

    @property
    def role_libelle(self) -> str:
        return self.role.libelle_role


class CompteTresorerie(Base):
    __tablename__ = "compte_tresorerie"
    id_compte: Mapped[int] = mapped_column(primary_key=True)
    libelle_compte: Mapped[str] = mapped_column(String(100))
    type_compte: Mapped[TypeCompte] = mapped_column(enum_col(TypeCompte))
    numero_compte: Mapped[str | None] = mapped_column(String(50))
    banque: Mapped[str | None] = mapped_column(String(100))
    devise: Mapped[str] = mapped_column(String(3), default="MGA")
    solde_initial: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=0)
    seuil_minimum: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=0)
    date_ouverture: Mapped[date] = mapped_column(Date)
    actif: Mapped[bool] = mapped_column(Boolean, default=True)


class Categorie(Base):
    __tablename__ = "categorie"
    id_categorie: Mapped[int] = mapped_column(primary_key=True)
    libelle_categorie: Mapped[str] = mapped_column(String(100))
    nature: Mapped[Nature] = mapped_column(enum_col(Nature))
    description: Mapped[str | None] = mapped_column(String(255))
    actif: Mapped[bool] = mapped_column(Boolean, default=True)
    # Categorie de depense reservee aux achats : un decaissement exige alors un bon de commande fournisseur (ou une dette qui en decoule)
    exige_bon_commande: Mapped[bool] = mapped_column(Boolean, default=False)
    # Categorie reservee au reglement d'une creance ou d'une dette (Encaisser / Payer) : creances et dettes sont deja comptees dans les
    # previsions a leur echeance, donc elle est interdite dans les previsions et dans les recettes/depenses saisies a la main
    reservee_reglement: Mapped[bool] = mapped_column(Boolean, default=False)
    marque_locative: Mapped["CategorieLocative | None"] = relationship(lazy="selectin", viewonly=True, uselist=False)

    @property
    def locative(self) -> bool:
        """Categorie de la location : ses recettes passent par un contrat de location."""
        return self.marque_locative is not None


class CategorieLocative(Base):
    __tablename__ = "categorie_locative"
    id_categorie: Mapped[int] = mapped_column(ForeignKey("categorie.id_categorie"), primary_key=True)


class Client(Base):
    __tablename__ = "client"
    __table_args__ = (Index("uq_client_fournisseur_lie", "id_fournisseur_lie", unique=True),)  # un fournisseur n'est lie qu'a un client
    id_client: Mapped[int] = mapped_column(primary_key=True)
    nom_client: Mapped[str] = mapped_column(String(150))
    telephone: Mapped[str | None] = mapped_column(String(30))
    email: Mapped[str | None] = mapped_column(String(150))
    adresse: Mapped[str | None] = mapped_column(String(255))
    actif: Mapped[bool] = mapped_column(Boolean, default=True)
    # Meme entreprise ou personne que ce fournisseur (un tiers peut etre client ET fournisseur). Un fournisseur ne peut etre lie
    # qu'a un seul client (index unique). Les creances restent portees par le client, les dettes par le fournisseur : rien ne change
    # dans les factures, commandes et mouvements, on relie simplement les deux fiches.
    id_fournisseur_lie: Mapped[int | None] = mapped_column(ForeignKey("fournisseur.id_fournisseur"))

    fournisseur_lie: Mapped["Fournisseur | None"] = relationship(back_populates="client_lie", lazy="joined")

    @property
    def fournisseur_lie_nom(self) -> str | None:
        return self.fournisseur_lie.nom_fournisseur if self.fournisseur_lie else None


class Fournisseur(Base):
    __tablename__ = "fournisseur"
    id_fournisseur: Mapped[int] = mapped_column(primary_key=True)
    nom_fournisseur: Mapped[str] = mapped_column(String(150))
    telephone: Mapped[str | None] = mapped_column(String(30))
    email: Mapped[str | None] = mapped_column(String(150))
    adresse: Mapped[str | None] = mapped_column(String(255))
    actif: Mapped[bool] = mapped_column(Boolean, default=True)

    client_lie: Mapped["Client | None"] = relationship(back_populates="fournisseur_lie", lazy="joined", uselist=False)

    @property
    def id_client_lie(self) -> int | None:
        return self.client_lie.id_client if self.client_lie else None

    @property
    def client_lie_nom(self) -> str | None:
        return self.client_lie.nom_client if self.client_lie else None


class ModePaiement(Base):
    __tablename__ = "mode_paiement"
    id_mode: Mapped[int] = mapped_column(primary_key=True)
    libelle_mode: Mapped[str] = mapped_column(String(50), unique=True)


class MouvementTresorerie(Base):
    __tablename__ = "mouvement_tresorerie"
    __table_args__ = (
        CheckConstraint("montant > 0", name="ck_mouvement_montant"),
        # agregations de tresorerie : solde par compte, totaux par statut/type/periode
        Index("ix_mouvement_compte_agr", "id_compte", "statut", "type_mouvement", "date_mouvement"),
        Index("ix_mouvement_agr", "statut", "type_mouvement", "date_mouvement"),
    )

    id_mouvement: Mapped[int] = mapped_column(primary_key=True)
    reference: Mapped[str] = mapped_column(String(40), unique=True)
    date_mouvement: Mapped[date] = mapped_column(Date, index=True)
    libelle: Mapped[str] = mapped_column(String(255))
    montant: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    type_mouvement: Mapped[TypeMouvement] = mapped_column(enum_col(TypeMouvement))
    statut: Mapped[Statut] = mapped_column(enum_col(Statut), default=Statut.BROUILLON, index=True)
    piece_justificative: Mapped[str | None] = mapped_column(String(255))
    # Reference de la transaction chez l'operateur (Mvola, Orange Money, Airtel Money) ou de la banque (virement, cheque)
    reference_paiement: Mapped[str | None] = mapped_column(String(80), index=True)
    id_commande: Mapped[int | None] = mapped_column(ForeignKey("commande.id_commande"), index=True)  # recette qui regle un bon de commande en une fois
    id_compte: Mapped[int] = mapped_column(ForeignKey("compte_tresorerie.id_compte"))
    id_categorie: Mapped[int] = mapped_column(ForeignKey("categorie.id_categorie"))
    id_mode: Mapped[int] = mapped_column(ForeignKey("mode_paiement.id_mode"))
    id_utilisateur: Mapped[int] = mapped_column(ForeignKey("utilisateur.id_utilisateur"))
    id_client: Mapped[int | None] = mapped_column(ForeignKey("client.id_client"))
    id_fournisseur: Mapped[int | None] = mapped_column(ForeignKey("fournisseur.id_fournisseur"))
    id_validateur: Mapped[int | None] = mapped_column(ForeignKey("utilisateur.id_utilisateur"))
    id_facture: Mapped[int | None] = mapped_column(ForeignKey("facture.id_facture"))
    date_validation: Mapped[datetime | None] = mapped_column(DateTime)
    motif_annulation: Mapped[str | None] = mapped_column(String(255))
    date_creation: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    date_modification: Mapped[datetime | None] = mapped_column(DateTime, onupdate=func.now())

    compte: Mapped[CompteTresorerie] = relationship(lazy="joined")
    categorie: Mapped[Categorie] = relationship(lazy="joined")
    mode: Mapped[ModePaiement] = relationship(lazy="joined")
    utilisateur: Mapped[Utilisateur] = relationship(lazy="joined", foreign_keys=[id_utilisateur])
    client: Mapped[Client | None] = relationship(lazy="joined")
    fournisseur: Mapped[Fournisseur | None] = relationship(lazy="joined")
    lien_prevision: Mapped["LienPrevision | None"] = relationship(viewonly=True, uselist=False, lazy="selectin")

    @property
    def prevision_liee(self) -> dict | None:
        """Prevision que la validation de cette operation en attente realisera."""
        lien = self.lien_prevision
        p = lien.prevision if lien else None
        if not p or self.statut != Statut.BROUILLON or p.statut != StatutPrevision.PREVU:
            return None
        return {"id_prevision": p.id_prevision, "libelle": p.libelle, "montant": p.montant, "date_prevue": p.date_prevue, "solder": lien.solder}

    facture_reelle: Mapped["FactureReelle | None"] = relationship(
        primaryjoin="foreign(MouvementTresorerie.id_facture) == FactureReelle.id_facture", viewonly=True, uselist=False, lazy="selectin")
    piece_commande: Mapped["PieceCommande | None"] = relationship(
        primaryjoin="foreign(MouvementTresorerie.id_commande) == PieceCommande.id_commande", viewonly=True, uselist=False, lazy="selectin")

    @property
    def justificatif(self) -> str | None:
        """Ce qui justifie l'operation : sa piece, le document de sa facture ou de son bon, ou le rapprochement regularise."""
        if self.piece_justificative:
            return "PIECE"
        if self.facture_reelle and self.facture_reelle.fichier:
            return "FACTURE"
        if self.piece_commande:
            return "COMMANDE"
        if self.rapprochement_ajuste:
            return "RAPPROCHEMENT"
        return None

    @property
    def id_rapprochement(self) -> int | None:
        return self.rapprochement_ajuste.id_rapprochement if self.rapprochement_ajuste else None

    @property
    def compte_libelle(self) -> str:
        return self.compte.libelle_compte

    @property
    def categorie_libelle(self) -> str:
        return self.categorie.libelle_categorie

    @property
    def mode_libelle(self) -> str:
        return self.mode.libelle_mode

    @property
    def utilisateur_nom(self) -> str:
        return f"{self.utilisateur.prenom} {self.utilisateur.nom}"


class Transfert(Base):
    __tablename__ = "transfert"
    __table_args__ = (
        CheckConstraint("montant > 0", name="ck_transfert_montant"),
        Index("ix_transfert_source_agr", "id_compte_source", "statut", "date_transfert"),
        Index("ix_transfert_dest_agr", "id_compte_destination", "statut", "date_transfert"),
    )

    id_transfert: Mapped[int] = mapped_column(primary_key=True)
    reference: Mapped[str] = mapped_column(String(40), unique=True)
    date_transfert: Mapped[date] = mapped_column(Date, index=True)
    montant: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    motif: Mapped[str | None] = mapped_column(String(255))
    statut: Mapped[Statut] = mapped_column(enum_col(Statut), default=Statut.VALIDE)
    id_compte_source: Mapped[int] = mapped_column(ForeignKey("compte_tresorerie.id_compte"))
    id_compte_destination: Mapped[int] = mapped_column(ForeignKey("compte_tresorerie.id_compte"))
    id_utilisateur: Mapped[int] = mapped_column(ForeignKey("utilisateur.id_utilisateur"))
    motif_annulation: Mapped[str | None] = mapped_column(String(255))
    date_creation: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    source: Mapped[CompteTresorerie] = relationship(lazy="joined", foreign_keys=[id_compte_source])
    destination: Mapped[CompteTresorerie] = relationship(lazy="joined", foreign_keys=[id_compte_destination])

    @property
    def source_libelle(self) -> str:
        return self.source.libelle_compte

    @property
    def destination_libelle(self) -> str:
        return self.destination.libelle_compte


# ======================= Modules v2 =======================
class TypeFacture(str, enum.Enum):
    CREANCE = "CREANCE"
    DETTE = "DETTE"


class PeriodeBudget(str, enum.Enum):
    MENSUEL = "MENSUEL"
    TRIMESTRIEL = "TRIMESTRIEL"
    ANNUEL = "ANNUEL"


class StatutPrevision(str, enum.Enum):
    PREVU = "PREVU"
    REALISE = "REALISE"
    ANNULE = "ANNULE"


class StatutRapprochement(str, enum.Enum):
    EN_COURS = "EN_COURS"
    VALIDE = "VALIDE"


class Facture(Base):
    """Facture client (CREANCE) ou fournisseur (DETTE). Les paiements sont des mouvements lies."""
    __tablename__ = "facture"
    __table_args__ = (CheckConstraint("montant > 0", name="ck_facture_montant"),)

    id_facture: Mapped[int] = mapped_column(primary_key=True)
    reference: Mapped[str] = mapped_column(String(40), unique=True)
    type_facture: Mapped[TypeFacture] = mapped_column(enum_col(TypeFacture))
    date_facture: Mapped[date] = mapped_column(Date)
    date_echeance: Mapped[date] = mapped_column(Date, index=True)
    montant: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    description: Mapped[str | None] = mapped_column(String(255))
    annulee: Mapped[bool] = mapped_column(Boolean, default=False)
    id_client: Mapped[int | None] = mapped_column(ForeignKey("client.id_client"))
    id_fournisseur: Mapped[int | None] = mapped_column(ForeignKey("fournisseur.id_fournisseur"))
    id_commande: Mapped[int | None] = mapped_column(ForeignKey("commande.id_commande"), index=True)  # commande (bon de commande) dont elle decoule
    id_categorie: Mapped[int | None] = mapped_column(ForeignKey("categorie.id_categorie"))  # dette : categorie de depense (achat si issue d'un bon)
    # UNE_FOIS : une seule echeance (paiements partiels permis) ; PAR_MOIS : plan de mensualites (table echeance_facture)
    mode_reglement: Mapped[str] = mapped_column(String(10), default="UNE_FOIS")
    id_utilisateur: Mapped[int] = mapped_column(ForeignKey("utilisateur.id_utilisateur"))
    date_creation: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    client: Mapped[Client | None] = relationship(lazy="joined")
    fournisseur: Mapped[Fournisseur | None] = relationship(lazy="joined")
    categorie: Mapped[Categorie | None] = relationship(lazy="joined")
    plan_echeances: Mapped[list["EcheanceFacture"]] = relationship(order_by="EcheanceFacture.numero", cascade="all, delete-orphan", lazy="selectin")
    reelle: Mapped["FactureReelle | None"] = relationship(lazy="selectin", cascade="all, delete-orphan")
    contrat: Mapped["ContratLocation | None"] = relationship(
        primaryjoin="foreign(Facture.id_commande) == ContratLocation.id_commande", viewonly=True, uselist=False, lazy="selectin")

    @property
    def location(self) -> bool:
        return self.contrat is not None

    @property
    def numero_reel(self) -> str | None:
        return self.reelle.numero if self.reelle else None

    @property
    def a_document(self) -> bool:
        return bool(self.reelle and self.reelle.fichier)

    @property
    def categorie_libelle(self) -> str | None:
        return self.categorie.libelle_categorie if self.categorie else None

    @property
    def tiers_nom(self) -> str:
        if self.client:
            return self.client.nom_client
        return self.fournisseur.nom_fournisseur if self.fournisseur else ""


class Budget(Base):
    __tablename__ = "budget"
    __table_args__ = (CheckConstraint("montant_previsionnel > 0", name="ck_budget_montant"),)

    id_budget: Mapped[int] = mapped_column(primary_key=True)
    id_categorie: Mapped[int] = mapped_column(ForeignKey("categorie.id_categorie"))
    montant_previsionnel: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    periode: Mapped[PeriodeBudget] = mapped_column(enum_col(PeriodeBudget))
    date_debut: Mapped[date] = mapped_column(Date)
    date_fin: Mapped[date] = mapped_column(Date)
    actif: Mapped[bool] = mapped_column(Boolean, default=True)
    id_utilisateur: Mapped[int] = mapped_column(ForeignKey("utilisateur.id_utilisateur"))

    categorie: Mapped[Categorie] = relationship(lazy="joined")

    @property
    def categorie_libelle(self) -> str:
        return self.categorie.libelle_categorie


class Prevision(Base):
    __tablename__ = "prevision"
    __table_args__ = (CheckConstraint("montant > 0", name="ck_prevision_montant"),)

    id_prevision: Mapped[int] = mapped_column(primary_key=True)
    type_prevision: Mapped[TypeMouvement] = mapped_column(enum_col(TypeMouvement))
    date_prevue: Mapped[date] = mapped_column(Date, index=True)
    montant: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    libelle: Mapped[str] = mapped_column(String(255))
    id_categorie: Mapped[int | None] = mapped_column(ForeignKey("categorie.id_categorie"))
    id_compte: Mapped[int | None] = mapped_column(ForeignKey("compte_tresorerie.id_compte"))
    statut: Mapped[StatutPrevision] = mapped_column(enum_col(StatutPrevision), default=StatutPrevision.PREVU)
    id_mouvement: Mapped[int | None] = mapped_column(ForeignKey("mouvement_tresorerie.id_mouvement"))
    id_recurrence: Mapped[int | None] = mapped_column(ForeignKey("prevision_recurrente.id_recurrence"), index=True)  # regle qui l'a generee
    id_utilisateur: Mapped[int] = mapped_column(ForeignKey("utilisateur.id_utilisateur"))


class Rapprochement(Base):
    __tablename__ = "rapprochement"

    id_rapprochement: Mapped[int] = mapped_column(primary_key=True)
    id_compte: Mapped[int] = mapped_column(ForeignKey("compte_tresorerie.id_compte"))
    date_rapprochement: Mapped[date] = mapped_column(Date)
    solde_reference: Mapped[Decimal] = mapped_column(Numeric(15, 2))  # solde reel (caisse) ou releve (banque)
    solde_comptable: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    ecart: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    statut: Mapped[StatutRapprochement] = mapped_column(enum_col(StatutRapprochement), default=StatutRapprochement.EN_COURS)
    commentaire: Mapped[str | None] = mapped_column(String(255))
    # operation d'ajustement (recette = excedent, depense = manquant) creee pour corriger l'ecart ; a valider comme toute operation
    id_mouvement_ajustement: Mapped[int | None] = mapped_column(ForeignKey("mouvement_tresorerie.id_mouvement"))
    id_utilisateur: Mapped[int] = mapped_column(ForeignKey("utilisateur.id_utilisateur"))
    date_creation: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    compte: Mapped[CompteTresorerie] = relationship(lazy="joined")
    ajustement: Mapped["MouvementTresorerie | None"] = relationship(lazy="joined", foreign_keys=[id_mouvement_ajustement])

    @property
    def ajustement_reference(self) -> str | None:
        return self.ajustement.reference if self.ajustement else None

    @property
    def ajustement_statut(self) -> str | None:
        return self.ajustement.statut.value if self.ajustement else None

    @property
    def compte_libelle(self) -> str:
        return self.compte.libelle_compte

    @property
    def anomalie(self) -> bool:
        return Decimal(self.ecart) != 0


# lien inverse (lecture seule) : l'ecart de rapprochement que regularise une operation
MouvementTresorerie.rapprochement_ajuste = relationship(Rapprochement, foreign_keys=[Rapprochement.id_mouvement_ajustement],
                                                        uselist=False, viewonly=True, lazy="selectin")


class LigneReleve(Base):
    __tablename__ = "ligne_releve"

    id_ligne: Mapped[int] = mapped_column(primary_key=True)
    id_rapprochement: Mapped[int] = mapped_column(ForeignKey("rapprochement.id_rapprochement"), index=True)
    date_operation: Mapped[date] = mapped_column(Date)
    libelle: Mapped[str] = mapped_column(String(255))
    montant: Mapped[Decimal] = mapped_column(Numeric(15, 2))  # signe : positif = entree
    type_correspondance: Mapped[str | None] = mapped_column(String(20))  # MOUVEMENT ou TRANSFERT
    id_correspondance: Mapped[int | None] = mapped_column()


class Notification(Base):
    __tablename__ = "notification"
    __table_args__ = (UniqueConstraint("id_utilisateur", "cle", name="uq_notification_cle"),)

    id_notification: Mapped[int] = mapped_column(primary_key=True)
    id_utilisateur: Mapped[int] = mapped_column(ForeignKey("utilisateur.id_utilisateur"), index=True)
    type_notification: Mapped[str] = mapped_column(String(40))
    message: Mapped[str] = mapped_column(String(255))
    cle: Mapped[str] = mapped_column(String(100))
    lu: Mapped[bool] = mapped_column(Boolean, default=False)
    date_creation: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class RappelEmail(Base):
    """Historique des e-mails de rappel envoyes aux clients. cle_unique empeche tout doublon automatique."""
    __tablename__ = "rappel_email"

    id_rappel: Mapped[int] = mapped_column(primary_key=True)
    id_facture: Mapped[int] = mapped_column(ForeignKey("facture.id_facture"), index=True)
    type_rappel: Mapped[str] = mapped_column(String(10))  # AUTO ou MANUEL
    etape: Mapped[int | None] = mapped_column()  # jours par rapport a l'echeance
    destinataire: Mapped[str] = mapped_column(String(150))  # adresse du client
    envoye_a: Mapped[str] = mapped_column(String(150))  # adresse reelle (differente en mode test)
    objet: Mapped[str] = mapped_column(String(255))
    statut: Mapped[str] = mapped_column(String(15))  # EN_COURS, ENVOYE, ECHEC
    erreur: Mapped[str | None] = mapped_column(String(255))
    cle_unique: Mapped[str | None] = mapped_column(String(50), unique=True)
    id_utilisateur: Mapped[int | None] = mapped_column(ForeignKey("utilisateur.id_utilisateur"))
    date_envoi: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    facture: Mapped[Facture] = relationship(lazy="joined")

    @property
    def facture_reference(self) -> str:
        return self.facture.reference

    @property
    def client_nom(self) -> str:
        return self.facture.tiers_nom


class JournalAudit(Base):
    """Journal d'activité : écriture seule. Chaque ligne est créée dans la même transaction que l'action qu'elle décrit."""
    __tablename__ = "journal_audit"
    __table_args__ = (Index("ix_journal_entite", "entite", "id_entite"),)

    id_journal: Mapped[int] = mapped_column(primary_key=True)
    date_action: Mapped[datetime] = mapped_column(DateTime, index=True)
    id_utilisateur: Mapped[int | None] = mapped_column(ForeignKey("utilisateur.id_utilisateur"), index=True)
    utilisateur_nom: Mapped[str] = mapped_column(String(150))  # copie : reste lisible si le compte est renommé ou désactivé
    adresse_ip: Mapped[str | None] = mapped_column(String(45))
    action: Mapped[str] = mapped_column(String(40), index=True)
    entite: Mapped[str | None] = mapped_column(String(30))
    id_entite: Mapped[int | None] = mapped_column()
    reference: Mapped[str | None] = mapped_column(String(150))
    description: Mapped[str] = mapped_column(String(500))
    donnees: Mapped[str | None] = mapped_column(Text)  # JSON : anciennes et nouvelles valeurs

    @property
    def details(self) -> dict | None:
        import json
        try:
            return json.loads(self.donnees) if self.donnees else None
        except ValueError:
            return None


class JetonAgent(Base):
    """Propositions de l'assistant deja executees : garantit l'usage unique d'un jeton, meme apres un redemarrage
    ou avec plusieurs processus (avant : memoire du processus, donc rejouable pendant les 15 minutes de validite)."""
    __tablename__ = "agent_jeton_utilise"

    jti: Mapped[str] = mapped_column(String(40), primary_key=True)
    id_utilisateur: Mapped[int] = mapped_column(ForeignKey("utilisateur.id_utilisateur"))
    date_utilisation: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


# ======================= Devis et bons de commande =======================
class TypeCommande(str, enum.Enum):
    DEVIS = "DEVIS"                  # non confirme : exclu des previsions par defaut
    BON_COMMANDE = "BON_COMMANDE"    # engagement ferme : compte dans les previsions


class SensCommande(str, enum.Enum):
    CLIENT = "CLIENT"                # encaissement attendu
    FOURNISSEUR = "FOURNISSEUR"      # decaissement attendu


class StatutCommande(str, enum.Enum):
    OUVERTE = "OUVERTE"
    ANNULEE = "ANNULEE"


class Commande(Base):
    """Devis ou bon de commande, client ou fournisseur. Sa part non encore facturee alimente les previsions de tresorerie
    a la date de paiement prevue ; chaque facture liee (facture.id_commande) en retire le montant : pas de double comptage."""
    __tablename__ = "commande"
    __table_args__ = (CheckConstraint("montant > 0", name="ck_commande_montant"),)

    id_commande: Mapped[int] = mapped_column(primary_key=True)
    reference: Mapped[str] = mapped_column(String(40), unique=True)
    type_commande: Mapped[TypeCommande] = mapped_column(enum_col(TypeCommande), index=True)
    sens: Mapped[SensCommande] = mapped_column(enum_col(SensCommande), index=True)
    numero_document: Mapped[str | None] = mapped_column(String(60))  # numero du devis ou du bon de commande
    date_commande: Mapped[date] = mapped_column(Date)
    date_paiement_prevue: Mapped[date] = mapped_column(Date, index=True)
    montant: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    description: Mapped[str | None] = mapped_column(String(255))
    id_categorie: Mapped[int | None] = mapped_column(ForeignKey("categorie.id_categorie"))  # rattache la commande a un budget
    statut: Mapped[StatutCommande] = mapped_column(enum_col(StatutCommande), default=StatutCommande.OUVERTE, index=True)
    motif_annulation: Mapped[str | None] = mapped_column(String(255))
    id_client: Mapped[int | None] = mapped_column(ForeignKey("client.id_client"))
    id_fournisseur: Mapped[int | None] = mapped_column(ForeignKey("fournisseur.id_fournisseur"))
    id_utilisateur: Mapped[int] = mapped_column(ForeignKey("utilisateur.id_utilisateur"))
    date_creation: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    location: Mapped["ContratLocation | None"] = relationship(lazy="selectin", cascade="all, delete-orphan", uselist=False)

    client: Mapped[Client | None] = relationship(lazy="joined")
    fournisseur: Mapped[Fournisseur | None] = relationship(lazy="joined")
    categorie: Mapped[Categorie | None] = relationship(lazy="joined")

    @property
    def categorie_libelle(self) -> str | None:
        return self.categorie.libelle_categorie if self.categorie else None

    @property
    def tiers_nom(self) -> str:
        if self.client:
            return self.client.nom_client
        return self.fournisseur.nom_fournisseur if self.fournisseur else ""


# ======================= Previsions recurrentes (salaires, loyer, abonnements...) =======================
class FrequenceRecurrence(str, enum.Enum):
    MENSUEL = "MENSUEL"
    TRIMESTRIEL = "TRIMESTRIEL"
    ANNUEL = "ANNUEL"


class PrevisionRecurrente(Base):
    """Regle saisie une seule fois ; le systeme en tire de vraies previsions (table `prevision`) pour les 12 prochains mois."""
    __tablename__ = "prevision_recurrente"
    __table_args__ = (CheckConstraint("montant > 0", name="ck_recurrence_montant"),
                      CheckConstraint("jour_du_mois BETWEEN 1 AND 31", name="ck_recurrence_jour"))

    id_recurrence: Mapped[int] = mapped_column(primary_key=True)
    libelle: Mapped[str] = mapped_column(String(255))
    type_prevision: Mapped[TypeMouvement] = mapped_column(enum_col(TypeMouvement))
    montant: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    id_categorie: Mapped[int | None] = mapped_column(ForeignKey("categorie.id_categorie"))  # rattache les mois generes a un budget
    frequence: Mapped[FrequenceRecurrence] = mapped_column(enum_col(FrequenceRecurrence), default=FrequenceRecurrence.MENSUEL)
    jour_du_mois: Mapped[int] = mapped_column()  # 31 en fevrier => dernier jour du mois
    date_debut: Mapped[date] = mapped_column(Date)
    date_fin: Mapped[date | None] = mapped_column(Date)
    actif: Mapped[bool] = mapped_column(default=True, index=True)
    id_utilisateur: Mapped[int] = mapped_column(ForeignKey("utilisateur.id_utilisateur"))
    date_creation: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


# ======================= Cloture de periode =======================
class Cloture(Base):
    """Verrou de periode : une operation ou un transfert date au plus tard du `date_fin` d'une cloture active ne peut plus etre
    cree, valide ni annule. Les corrections se font par une ecriture datee apres la cloture. Seule la derniere cloture peut etre
    rouverte, par le directeur general, avec un motif (trace conservee)."""
    __tablename__ = "cloture_periode"

    id_cloture: Mapped[int] = mapped_column(primary_key=True)
    date_fin: Mapped[date] = mapped_column(Date, index=True)           # derniere date verrouillee (incluse)
    commentaire: Mapped[str | None] = mapped_column(String(255))
    soldes_json: Mapped[str | None] = mapped_column(String(4000))      # photo des soldes de chaque compte a cette date
    actif: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    id_utilisateur: Mapped[int] = mapped_column(ForeignKey("utilisateur.id_utilisateur"))
    date_creation: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    motif_reouverture: Mapped[str | None] = mapped_column(String(255))
    id_utilisateur_reouverture: Mapped[int | None] = mapped_column(ForeignKey("utilisateur.id_utilisateur"))
    date_reouverture: Mapped[datetime | None] = mapped_column(DateTime)

    auteur: Mapped[Utilisateur] = relationship(foreign_keys=[id_utilisateur], lazy="joined")

    @property
    def utilisateur_nom(self) -> str:
        return f"{self.auteur.prenom} {self.auteur.nom}"


class EcheanceFacture(Base):
    """Mensualite d'une creance ou dette payable par mois. Pas de colonne « paye » : les paiements de la facture sont imputes
    a l'echeance la plus ancienne non soldee (services/factures.py)."""
    __tablename__ = "echeance_facture"
    __table_args__ = (CheckConstraint("montant > 0", name="ck_echeance_montant"),)

    id_echeance: Mapped[int] = mapped_column(primary_key=True)
    id_facture: Mapped[int] = mapped_column(ForeignKey("facture.id_facture"), index=True)
    numero: Mapped[int] = mapped_column()
    date_echeance: Mapped[date] = mapped_column(Date)
    montant: Mapped[Decimal] = mapped_column(Numeric(15, 2))


class LienPrevision(Base):
    """Reponse a « cette operation paie-t-elle une prevision ? ». Sans prevision : non, operation hors prevision.
    Tant que l'operation attend la validation, la prevision choisie lui est reservee ; la validation la realise."""
    __tablename__ = "lien_prevision"

    id_mouvement: Mapped[int] = mapped_column(ForeignKey("mouvement_tresorerie.id_mouvement"), primary_key=True)
    id_prevision: Mapped[int | None] = mapped_column(ForeignKey("prevision.id_prevision"), index=True)
    solder: Mapped[bool] = mapped_column(default=False)  # paiement inferieur : True = la prevision est entierement cloturee

    prevision: Mapped["Prevision | None"] = relationship(lazy="joined")


class ContratLocation(Base):
    """Complete une commande client quand il s'agit d'un contrat de location : duree louee et facon de payer.
    Le contrat suit ainsi les memes regles qu'un bon de commande (previsions, creance, reglement, document)."""
    __tablename__ = "contrat_location"

    id_commande: Mapped[int] = mapped_column(ForeignKey("commande.id_commande"), primary_key=True)
    date_debut: Mapped[date] = mapped_column(Date)
    date_fin: Mapped[date] = mapped_column(Date)
    mode: Mapped[str] = mapped_column(String(10), default="UNE_FOIS")  # UNE_FOIS | PAR_MOIS
    nb_mensualites: Mapped[int | None] = mapped_column()
    date_premiere_echeance: Mapped[date | None] = mapped_column(Date)


class PieceCommande(Base):
    """Document PDF d'origine d'un devis ou d'un bon de commande."""
    __tablename__ = "piece_commande"

    id_commande: Mapped[int] = mapped_column(ForeignKey("commande.id_commande"), primary_key=True)
    fichier: Mapped[str] = mapped_column(String(255))


class FactureReelle(Base):
    """Facture reelle (Odoo, fournisseur...) correspondant a une creance ou une dette : son numero et son document, tous deux facultatifs."""
    __tablename__ = "facture_reelle"

    id_facture: Mapped[int] = mapped_column(ForeignKey("facture.id_facture"), primary_key=True)
    numero: Mapped[str | None] = mapped_column(String(60), index=True)
    fichier: Mapped[str | None] = mapped_column(String(255))
