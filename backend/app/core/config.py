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

    @property
    def llm_enabled(self) -> bool:
        return bool(self.google_api_key and self.gemini_model)


settings = Settings()
