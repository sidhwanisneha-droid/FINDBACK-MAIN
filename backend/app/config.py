"""Runtime configuration with explicit development and production safeguards."""
from __future__ import annotations

import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent

# Load at most one project-local environment file, without overriding the shell.
for _env_file in (PROJECT_DIR / ".env", BACKEND_DIR / ".env"):
    if _env_file.is_file():
        load_dotenv(_env_file, override=False)
        break


class Settings:
    def __init__(self) -> None:
        self.ENVIRONMENT = os.getenv("FINDBACK_ENV", "development").strip().lower()
        if self.ENVIRONMENT not in {"development", "production"}:
            raise RuntimeError("FINDBACK_ENV must be 'development' or 'production'.")

        self.JWT_SECRET = os.getenv("JWT_SECRET", "").strip()
        self.VERIFICATION_SECRET = os.getenv("VERIFICATION_SECRET", "").strip()
        # Old unversioned answer hashes were HMACed with the JWT key. This is a
        # migration-only key, explicitly configured by an operator if needed.
        self.LEGACY_VERIFICATION_SECRET = os.getenv("LEGACY_VERIFICATION_SECRET", "").strip()
        if self.ENVIRONMENT == "production":
            if len(self.JWT_SECRET) < 32:
                raise RuntimeError("Production requires JWT_SECRET with at least 32 characters.")
            if len(self.VERIFICATION_SECRET) < 32:
                raise RuntimeError("Production requires VERIFICATION_SECRET with at least 32 characters.")
            if self.VERIFICATION_SECRET == self.JWT_SECRET:
                raise RuntimeError("VERIFICATION_SECRET must be distinct from JWT_SECRET.")
        else:
            # Independent ephemeral secrets keep local startup convenient without
            # retaining the former predictable hard-coded fallback.
            self.JWT_SECRET = self.JWT_SECRET or secrets.token_urlsafe(48)
            self.VERIFICATION_SECRET = self.VERIFICATION_SECRET or secrets.token_urlsafe(48)
            if self.VERIFICATION_SECRET == self.JWT_SECRET:
                raise RuntimeError("VERIFICATION_SECRET must be distinct from JWT_SECRET.")

        self.JWT_ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256").strip()
        try:
            self.JWT_EXPIRE_MINUTES = int(os.getenv("JWT_EXPIRE_MINUTES", "1440"))
        except ValueError as exc:
            raise RuntimeError("JWT_EXPIRE_MINUTES must be an integer.") from exc

        self.MATCH_THRESHOLD = float(os.getenv("MATCH_THRESHOLD", "0.70"))
        self.IMAGE_WEIGHT = float(os.getenv("IMAGE_WEIGHT", "0.70"))
        self.TEXT_WEIGHT = float(os.getenv("TEXT_WEIGHT", "0.30"))
        self.CONTEXT_WEIGHT = float(os.getenv("CONTEXT_WEIGHT", "0.10"))
        self.CATEGORY_WEIGHT = float(os.getenv("CATEGORY_WEIGHT", "0.05"))
        self.ADMIN_EMAILS = os.getenv("FINDBACK_ADMIN_EMAILS", "")

        origins = os.getenv("CORS_ALLOWED_ORIGINS", "")
        if origins.strip():
            self.CORS_ALLOWED_ORIGINS = [origin.strip().rstrip("/") for origin in origins.split(",") if origin.strip()]
        elif self.ENVIRONMENT == "development":
            self.CORS_ALLOWED_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]
        else:
            raise RuntimeError("Production requires an explicit CORS_ALLOWED_ORIGINS list.")
        if "*" in self.CORS_ALLOWED_ORIGINS:
            raise RuntimeError("Wildcard CORS origins are not allowed while credentials are enabled.")

        self.UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", str(BACKEND_DIR / "uploads"))).expanduser()
        self.FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:5173")

    @property
    def DATABASE_URL(self) -> str:
        url = os.getenv("DATABASE_URL", "").strip()
        if not url:
            raise RuntimeError("DATABASE_URL is required. Configure a database URL in the environment or local .env file.")
        return url


settings = Settings()
