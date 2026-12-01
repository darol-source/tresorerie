from decimal import Decimal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

CLES_INTERDITES = {"change-me", "remplacer-par-une-longue-valeur-aleatoire", ""}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "mysql+pymysql://root:@localhost:3306/tresorerie?charset=utf8mb4"
    environnement: str = "production"  # production | developpement | test : seul "production" impose une cle secrete robuste
    secret_key: str = "change-me"
    devise_base: str = "MGA"  # devise de consolidation : les comptes d'une autre devise ne sont jamais additionnes
    algorithm: str = "HS256"
    access_token_minutes: int = 480
    seuil_validation_directeur: Decimal = Decimal("500000")
    # Une creance ne se cree qu'a partir d'un bon de commande confirme (desactivable : ancien comportement, utile aux anciens tests)
    creance_sur_commande: bool = True
    # Idem pour les dettes fournisseurs : une dette naît d'un bon de commande fournisseur confirme
    dette_sur_commande: bool = True
    # Aucune operation n'est validee sans justificatif (desactivable : utile aux anciens tests)
    justificatif_obligatoire: bool = True
    cors_origins: str = "http://localhost:5173"
    upload_dir: str = "uploads"
    taille_max_fichier: int = 5 * 1024 * 1024
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_reply_to: str = ""
    smtp_tls: str = "starttls"  # starttls | ssl | none
    societe_nom: str = "Notre societe"
    societe_contact: str = ""
    rappels_auto: bool = False
    rappels_heure: int = 8
    rappels_calendrier: str = "-3,0,1,7,15"  # jours par rapport a l'echeance (negatif = avant)
    rappels_pause_secondes: float = 0.3
    rappels_max_par_execution: int = 100
    email_test_destinataire: str = ""  # si renseigne, TOUS les e-mails sont envoyes a cette adresse
    agent_provider: str = "anthropic"  # integre | ollama | openai | gemini | anthropic
    agent_repli_integre: bool = True  # si le modèle d'IA ne répond pas, l'assistant intégré répond à sa place
    agent_timeout: int = 180
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:7b"
    ollama_num_ctx: int = 8192
    openai_base_url: str = ""
    openai_api_key: str = ""
    openai_model: str = ""
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-sonnet-5-5"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    agent_max_tours: int = 6
    agent_requetes_par_10min: int = 30

    @model_validator(mode="after")
    def _exiger_cle_secrete(self):
        if self.environnement.lower() == "production" and (self.secret_key in CLES_INTERDITES or len(self.secret_key) < 32):
            raise ValueError(
                "SECRET_KEY absente, par defaut ou trop courte (32 caracteres minimum) : les jetons de connexion pourraient etre "
                "falsifies. Generez-en une avec : python -c \"import secrets; print(secrets.token_urlsafe(48))\" "
                "puis renseignez-la dans .env (ou definissez ENVIRONNEMENT=developpement en local).")
        return self


settings = Settings()
