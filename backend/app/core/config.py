
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):

    APP_NAME: str = "Kakarot"
    APP_ENV: str = "development"
    DEBUG: bool = True

    # LLM providers
    GROQ_API_KEY: str | None = None
    GROQ_API_KEY_2: str | None = None
    GROQ_MODEL: str = "openai/gpt-oss-20b"

    OPENROUTER_API_KEY: str | None = None
    OPENROUTER_MODEL: str = "openrouter/free"

    CLOUDFLARE_ACCOUNT_ID: str | None = None
    CLOUDFLARE_API_TOKEN: str | None = None
    CLOUDFLARE_MODEL: str = "@cf/google/gemma-4-26b-a4b-it"

    GOOGLE_AI_STUDIO_API_KEY: str | None = None
    GOOGLE_GEMINI_MODEL: str = "gemini-3.5-flash-lite"

    # LLM defaults
    DEFAULT_LLM_PROVIDER: str = "groq"
    DEFAULT_LLM_MODEL: str | None = None
    
    LLM_FALLBACK_PROVIDERS: str = "gemini,openrouter,cloudflare"

    # LLM Retry Configuration
    LLM_MAX_RETRIES: int = 2
    LLM_RETRY_INITIAL_DELAY: float = 1.0
    LLM_RETRY_MAX_DELAY: float = 5.0
    LLM_RETRY_JITTER: bool | float = 0.2

    # LLM Circuit Breaker & HTTP Configuration
    LLM_CIRCUIT_FAILURE_THRESHOLD: int = 3
    LLM_CIRCUIT_COOLDOWN_SECONDS: int = 30
    LLM_REQUEST_TIMEOUT_SECONDS: float = 45.0
    LLM_REQUEST_DEADLINE_SECONDS: float = 120.0
    LLM_PROVIDER_TIMEOUT_SECONDS: float = 45.0

    # Campaign Execution & Recovery
    CAMPAIGN_DISCOVERY_TIMEOUT_SECONDS: float = 300.0
    CAMPAIGN_AUTO_RECOVER_ON_STARTUP: bool = False

    # CORS
    CORS_ORIGINS: str = (
        "http://localhost:3000,"
        "http://127.0.0.1:3000,"
        "http://localhost:5173,"
        "http://127.0.0.1:5173"
    )
    
    # Security, Auth & Encryption
    APP_API_KEY: str | None = None
    SUPABASE_URL: str | None = None
    SUPABASE_JWT_SECRET: str | None = None
    MAX_ACTIVE_CAMPAIGNS_PER_USER: int = 2
    KAKAROT_SECRET_KEY: str | None = None
    BLOCK_PRIVATE_NETWORK_TARGETS: bool | None = None

    # Database
    DATABASE_PATH: str = "data/kakarot.db"
    
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore"
    )


settings = Settings()
