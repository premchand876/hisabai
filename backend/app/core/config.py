"""Environment-driven settings. No secrets are hardcoded.

In development a clearly-labelled insecure default secret is used only when
APP_ENV=development; production refuses to start without SECRET_KEY.
"""
from functools import lru_cache
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")
    app_name: str = "HisabAI"
    app_env: str = "development"
    api_v1_prefix: str = "/api/v1"
    secret_key: str = ""
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 20
    refresh_token_expire_days: int = 14
    database_url: str = "sqlite:///./hisabai_dev.db"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    default_currency: str = "PKR"
    default_timezone: str = "Asia/Karachi"
    upload_dir: str = "./uploads_dev"
    max_upload_mb: int = 10
    llm_provider: str = ""
    llm_model: str = ""
    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: str = ""
    ocr_provider: str = ""
    message_provider: str = "test"  # test = SIMULATED sends, never real delivery
    email_provider: str = ""
    whatsapp_provider: str = ""
    whatsapp_api_key: str = ""
    whatsapp_phone_number_id: str = ""
    approval_expire_hours: int = 72
    notification_max_attempts: int = 3
    refresh_cookie_name: str = "hisabai_refresh"
    cookie_secure: bool = False
    email_token_expire_hours: int = 24
    password_reset_expire_hours: int = 2

    @property
    def is_development(self) -> bool:
        return self.app_env == "development"

    @property
    def effective_cookie_secure(self) -> bool:
        return self.cookie_secure or self.app_env == "production"

    @field_validator("default_currency")
    @classmethod
    def _currency(cls, v: str) -> str:
        v = v.strip().upper()
        if len(v) != 3:
            raise ValueError("default_currency must be a 3-letter code")
        return v

    @property
    def effective_secret_key(self) -> str:
        if self.secret_key:
            return self.secret_key
        if self.app_env == "development":
            return "dev-only-insecure-secret-change-me"
        raise RuntimeError("SECRET_KEY must be set outside development")

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

@lru_cache
def get_settings() -> Settings:
    return Settings()

settings = get_settings()
