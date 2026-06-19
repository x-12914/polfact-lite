from typing import Any, List, Union
from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    PROJECT_NAME: str = "Fact Checker AI"
    API_V1_STR: str = "/api/v1"
    # "development" | "production" — production enforces secure secrets at startup
    ENVIRONMENT: str = "development"
    SECRET_KEY: str = "changeme-override-in-env"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 8
    # SQLite by default — no Postgres/Redis needed
    SQLALCHEMY_DATABASE_URI: str = "sqlite:///./factchecker.db"
    UPLOAD_DIR: str = "uploads"
    # Hard cap for any single uploaded media file
    MAX_UPLOAD_SIZE_MB: int = 200
    FIRST_SUPERUSER: str = "admin@factchecker.com"
    FIRST_SUPERUSER_PASSWORD: str = "admin123"
    # Secrets — ALWAYS supply via environment / .env, never hardcode here.
    SERPER_API_KEY: str = ""
    OPENAI_API_KEY: str = ""
    JINA_API_KEY: str = ""
    REALITY_DEFENDER_API_KEY: str = ""

    BACKEND_CORS_ORIGINS: Union[str, List[str]] = ""

    @field_validator("BACKEND_CORS_ORIGINS", mode="before")
    @classmethod
    def assemble_cors_origins(cls, v: Any) -> List[str]:
        if not v:
            return []
        if isinstance(v, list):
            return [str(origin) for origin in v]
        if isinstance(v, str):
            return [i.strip() for i in v.split(",") if i.strip()]
        return []

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT.strip().lower() in {"production", "prod"}

    @model_validator(mode="after")
    def _enforce_production_safety(self) -> "Settings":
        """Refuse to boot in production with default/insecure credentials."""
        if not self.is_production:
            return self
        problems: List[str] = []
        if self.SECRET_KEY in ("", "changeme-override-in-env") or len(self.SECRET_KEY) < 32:
            problems.append("SECRET_KEY must be a random string of at least 32 chars")
        if self.FIRST_SUPERUSER_PASSWORD in ("", "admin123"):
            problems.append("FIRST_SUPERUSER_PASSWORD must not use the default value")
        if not self.BACKEND_CORS_ORIGINS:
            problems.append("BACKEND_CORS_ORIGINS must list your frontend origin(s)")
        if problems:
            raise ValueError(
                "Insecure configuration for ENVIRONMENT=production: "
                + "; ".join(problems)
            )
        return self

    model_config = SettingsConfigDict(
        case_sensitive=True,
        env_file=".env",
        extra="ignore"
    )


settings = Settings()
