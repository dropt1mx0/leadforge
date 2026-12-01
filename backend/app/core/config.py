from functools import lru_cache
from pathlib import Path
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


ENV_FILE = Path(__file__).resolve().parents[3] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE) if ENV_FILE.exists() else ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = Field(default="development", alias="APP_ENV")
    app_name: str = Field(default="LeadForge", alias="APP_NAME")
    app_secret_key: str = Field(
        default="change-this-to-a-long-random-secret-key-at-least-32-chars",
        alias="APP_SECRET_KEY",
    )
    jwt_access_token_expire_minutes: int = Field(default=1440, alias="JWT_ACCESS_TOKEN_EXPIRE_MINUTES")
    cors_origins: str = Field(default="http://localhost:3000,http://127.0.0.1:3000", alias="CORS_ORIGINS")

    bootstrap_admin_email: str | None = Field(default=None, alias="BOOTSTRAP_ADMIN_EMAIL")
    bootstrap_admin_password: str | None = Field(default=None, alias="BOOTSTRAP_ADMIN_PASSWORD")
    bootstrap_admin_name: str = Field(default="LeadForge Admin", alias="BOOTSTRAP_ADMIN_NAME")

    database_url: str = Field(
        default="postgresql+psycopg://leadforge:leadforge_dev_pass@localhost:5432/leadforge",
        alias="DATABASE_URL",
    )
    redis_url: str = Field(default="redis://localhost:6379/0", alias="REDIS_URL")
    celery_broker_url: str = Field(default="redis://localhost:6379/0", alias="CELERY_BROKER_URL")
    celery_result_backend: str = Field(default="redis://localhost:6379/1", alias="CELERY_RESULT_BACKEND")

    max_upload_size_mb: int = Field(default=50, alias="MAX_UPLOAD_SIZE_MB")
    scanner_timeout_seconds: int = Field(default=12, alias="SCANNER_TIMEOUT_SECONDS")
    scanner_max_pages_per_site: int = Field(default=6, alias="SCANNER_MAX_PAGES_PER_SITE")
    scanner_max_response_bytes: int = Field(default=2_097_152, alias="SCANNER_MAX_RESPONSE_BYTES")
    scanner_respect_robots_txt: bool = Field(default=True, alias="SCANNER_RESPECT_ROBOTS_TXT")
    scanner_user_agent: str = Field(
        default="LeadForgeBot/1.0 (+https://leadforge.local/bot)",
        alias="SCANNER_USER_AGENT",
    )

    brave_search_api_key: str = Field(default="", alias="BRAVE_SEARCH_API_KEY")
    serper_api_key: str = Field(default="", alias="SERPER_API_KEY")
    tavily_api_key: str = Field(default="", alias="TAVILY_API_KEY")
    default_search_provider: str = Field(default="brave_search", alias="DEFAULT_SEARCH_PROVIDER")

    openai_api_key: str = Field(default="", alias="OPENAI_API_KEY")
    openai_model: str = Field(default="gpt-4o-mini", alias="OPENAI_MODEL")
    anthropic_api_key: str = Field(default="", alias="ANTHROPIC_API_KEY")
    anthropic_model: str = Field(default="claude-3-5-haiku-latest", alias="ANTHROPIC_MODEL")
    gemini_api_key: str = Field(default="", alias="GEMINI_API_KEY")
    gemini_model: str = Field(default="gemini-2.5-flash", alias="GEMINI_MODEL")
    default_ai_provider: str = Field(default="openai_ai", alias="DEFAULT_AI_PROVIDER")

    telegram_bot_token: str = Field(default="", alias="TELEGRAM_BOT_TOKEN")
    telegram_webhook_secret: str = Field(default="", alias="TELEGRAM_WEBHOOK_SECRET")
    whatsapp_access_token: str = Field(default="", alias="WHATSAPP_ACCESS_TOKEN")
    whatsapp_phone_number_id: str = Field(default="", alias="WHATSAPP_PHONE_NUMBER_ID")
    whatsapp_verify_token: str = Field(default="", alias="WHATSAPP_VERIFY_TOKEN")
    viber_bot_token: str = Field(default="", alias="VIBER_BOT_TOKEN")

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
