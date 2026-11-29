"""Application settings, read from environment variables."""
import os
from dataclasses import dataclass, field


def _list(value: str) -> list[str]:
    return [v.strip() for v in value.split(",") if v.strip()]


@dataclass(frozen=True)
class Settings:
    # The API connects as a non-owner role so PostgreSQL Row-Level Security applies.
    database_url: str = os.getenv(
        "DATABASE_URL", "postgresql+psycopg://policytrack_app:policytrack_app@localhost:5432/policytrack"
    )
    # Owner/admin connection used only for migrations and seeding.
    admin_database_url: str = os.getenv(
        "ADMIN_DATABASE_URL", "postgresql+psycopg://postgres:postgres@localhost:5432/policytrack"
    )
    app_db_role: str = os.getenv("APP_DB_ROLE", "policytrack_app")
    app_db_password: str = os.getenv("APP_DB_PASSWORD", "policytrack_app")
    jwt_secret: str = os.getenv("JWT_SECRET", "change-me-in-production")
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = int(os.getenv("JWT_EXPIRE_MINUTES", "720"))
    cors_origins: list[str] = field(
        default_factory=lambda: _list(os.getenv("CORS_ORIGINS", "http://localhost:5173"))
    )
    # Background jobs connect as a separate role that may read across organizations (BYPASSRLS).
    worker_database_url: str = os.getenv(
        "WORKER_DATABASE_URL", "postgresql+psycopg://policytrack_worker:policytrack_worker@localhost:5432/policytrack"
    )
    worker_db_role: str = os.getenv("WORKER_DB_ROLE", "policytrack_worker")
    worker_db_password: str = os.getenv("WORKER_DB_PASSWORD", "policytrack_worker")
    redis_url: str = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    # Run Celery tasks inline (tests, or a single-process demo without Redis).
    celery_eager: bool = os.getenv("CELERY_EAGER", "false").lower() == "true"
    smtp_host: str = os.getenv("SMTP_HOST", "")
    smtp_port: int = int(os.getenv("SMTP_PORT", "587"))
    smtp_user: str = os.getenv("SMTP_USER", "")
    smtp_password: str = os.getenv("SMTP_PASSWORD", "")
    mail_from: str = os.getenv("MAIL_FROM", "PolicyTrack <noreply@policytrack.dev>")
    app_url: str = os.getenv("APP_URL", "http://localhost:8080")


settings = Settings()
