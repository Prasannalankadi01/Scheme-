import secrets
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    google_api_key: str = ""
    gemini_model: str = ""
    gemini_embedding_model: str = ""
    max_upload_mb: int = 5
    use_demo_catalog: bool = False
    data_dir: Path = ROOT / "data"
    database_url: str = f"sqlite:///{ROOT / 'data' / 'app.db'}"

    # Authentication & security
    env: str = "development"
    jwt_secret: str = ""
    jwt_algorithm: str = "HS256"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    cookie_secure: bool = False
    access_token_expire_hours: int = 24
    remember_me_days: int = 14
    expose_dev_reset_token: bool = False

    @property
    def llm_enabled(self) -> bool:
        return bool(self.google_api_key and self.gemini_model)

    @property
    def is_production(self) -> bool:
        return self.env.strip().lower() == "production"

    @property
    def can_expose_dev_reset_token(self) -> bool:
        return (not self.is_production) and bool(self.expose_dev_reset_token)

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    def validate_startup_security(self) -> None:
        if self.is_production and not self.jwt_secret.strip():
            raise RuntimeError("JWT_SECRET must be configured when ENV=production")


@lru_cache(maxsize=1)
def _ephemeral_dev_secret() -> str:
    return secrets.token_urlsafe(32)


def get_jwt_secret(cfg: Settings | None = None) -> str:
    active = cfg or settings
    active.validate_startup_security()
    secret = active.jwt_secret.strip()
    return secret if secret else _ephemeral_dev_secret()


settings = Settings()
