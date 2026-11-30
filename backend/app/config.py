"""
Application configuration
"""
import os
import secrets
import warnings
from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Placeholder shipped in the repo. Treated as "unset" so it can never be used
# as a real signing key in production.
_PLACEHOLDER_SECRET = "CHANGE-THIS-SECRET-IN-PRODUCTION-USE-32-CHAR-MINIMUM"


class Settings(BaseSettings):
    # Database
    DATABASE_URL: str = "sqlite:///./rsd.db"

    # FastAPI
    DEBUG: bool = False
    API_TITLE: str = "Risk-Security Diagnostic API"
    API_VERSION: str = "1.0.0"

    # ML Model
    MODEL_PATH: str = "security_multiorg_model.pkl"

    # NOTE: SQLite does not support concurrent writes. If deploying with Gunicorn
    # and multiple workers (--workers > 1), switch DATABASE_URL to PostgreSQL.
    
    # CORS — comma-separated origins string.
    # e.g. ALLOWED_ORIGINS=https://foo.onrender.com,https://bar.onrender.com
    ALLOWED_ORIGINS: str = "http://localhost:3000,http://localhost:5173,http://127.0.0.1:3000,http://127.0.0.1:5173"

    @property
    def allowed_origins_list(self) -> list:
        return [o.strip() for o in self.ALLOWED_ORIGINS.split(",") if o.strip()]

    # Optional regex for origins that can't be listed up front, e.g. Vercel
    # preview deployments: ^https://rsd-frontend(-[a-z0-9-]+)?\.vercel\.app$
    # Anchor it (^...$) and keep it specific to your project; empty = disabled.
    ALLOWED_ORIGIN_REGEX: str = ""

    # JWT Authentication
    # No usable default: must be supplied via environment / .env in production.
    JWT_SECRET_KEY: str = ""
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 60 * 24

    # Sentry
    SENTRY_DSN: str = ""

    model_config = SettingsConfigDict(env_file=".env", case_sensitive=True)

    @model_validator(mode="after")
    def _validate_secret(self):
        """Refuse to run with a missing/placeholder JWT secret outside DEBUG.

        In DEBUG we fall back to an ephemeral random secret (tokens won't
        survive a restart, which is fine for local dev). In production this
        is a hard failure so the app never signs tokens with a known key.
        """
        if not self.JWT_SECRET_KEY or self.JWT_SECRET_KEY == _PLACEHOLDER_SECRET:
            if self.DEBUG:
                self.JWT_SECRET_KEY = secrets.token_urlsafe(48)
                warnings.warn(
                    "JWT_SECRET_KEY not set; using a random ephemeral secret "
                    "for this DEBUG session. Set JWT_SECRET_KEY in .env.",
                    stacklevel=2,
                )
            else:
                raise ValueError(
                    "JWT_SECRET_KEY must be set to a strong, unique value "
                    "(>=32 chars) when DEBUG is False. Set it in the "
                    "environment or .env file."
                )
        elif len(self.JWT_SECRET_KEY) < 32 and not self.DEBUG:
            raise ValueError("JWT_SECRET_KEY must be at least 32 characters.")
        return self

    @model_validator(mode="after")
    def _validate_database(self):
        """Refuse SQLite outside DEBUG.

        On a hosted container (Render) the SQLite file lives on the container's
        disk, so every redeploy silently wipes all accounts and assessments.
        """
        if not self.DEBUG and self.DATABASE_URL.startswith("sqlite"):
            raise ValueError(
                "DATABASE_URL points at SQLite while DEBUG is False. In production "
                "the SQLite file is lost on every redeploy. Set DATABASE_URL to the "
                "Postgres (Supabase) connection string."
            )
        return self


settings = Settings()
