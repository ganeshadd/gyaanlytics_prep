from functools import lru_cache
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_SECRET = "dev-only-secret-change-me-dev-only-secret"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    env: Literal["development", "test", "production"] = "development"
    secret_key: str = DEV_SECRET
    database_url: str = "postgresql+psycopg://gyaan:gyaan@localhost:5432/gyaan"
    redis_url: str = "redis://localhost:6379/0"
    public_url: str = "http://localhost:3000"

    # Sessions
    session_days: int = 14
    session_idle_hours: int = 72
    admin_session_hours: int = 12
    admin_require_2fa: bool = False
    trust_proxy_header: bool = False
    inline_worker: bool = False

    # Inference. "demo" returns scripted answers so the app runs without a GPU.
    inference_engine: Literal["demo", "ollama", "hosted"] = "demo"  # hosted: no Ollama here, models set up in Administration
    ollama_url: str = "http://localhost:11434"
    gpu_metrics_url: str = ""  # deploy/gpu_metrics.py on the GPU server, for the admin dashboard
    embedding_model: str = "nomic-embed-text"
    max_concurrent_generations: int = 4
    max_queue_length: int = 40
    queue_timeout_seconds: int = 45
    generation_timeout_seconds: int = 180

    # Retrieval
    qdrant_url: str = "http://localhost:6333"  # ":memory:" keeps vectors in the API process, for development
    qdrant_api_key: str = ""

    # File storage
    storage_backend: Literal["local", "s3"] = "local"
    storage_path: str = "./data/files"
    s3_endpoint: str = ""
    s3_bucket: str = ""
    s3_access_key: str = ""
    s3_secret_key: str = ""
    s3_region: str = "ap-south-1"
    max_upload_mb: int = 20
    max_document_pages: int = 300

    # Payments. "sandbox" simulates Razorpay locally, through the same webhook code.
    payments: Literal["sandbox", "razorpay"] = "sandbox"
    razorpay_key_id: str = ""
    razorpay_key_secret: str = ""
    razorpay_webhook_secret: str = ""  # or set the keys in Administration > Payments

    # Email
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_security: Literal["starttls", "ssl", "none"] = "starttls"  # none: only for the built-in mail service on the private network
    mail_from: str = "Gyaanlytics AI <no-reply@localhost>"

    # First administrator, created by `python -m app.seed`
    admin_email: str = ""
    sentry_dsn: str = ""  # optional error tracking
    log_format: Literal["text", "json"] = "text"
    ollama_api_key: str = ""  # sent as a bearer token when the GPU server sits behind deploy/gpu
    admin_password: str = ""

    @property
    def is_prod(self) -> bool:
        return self.env == "production"

    @model_validator(mode="after")
    def refuse_unsafe_production(self):
        """A production process must not start with any development shortcut switched on."""
        if not self.is_prod:
            return self
        problems = []
        if self.secret_key == DEV_SECRET or len(self.secret_key) < 32:
            problems.append("SECRET_KEY must be a random value of at least 32 characters")
        if self.qdrant_url == ":memory:":
            problems.append("QDRANT_URL must point to a Qdrant server")
        if self.inference_engine == "demo":
            problems.append("INFERENCE_ENGINE cannot be 'demo'")
        if self.payments != "razorpay":
            problems.append("PAYMENTS must be 'razorpay'")
        if not self.public_url.startswith("https://"):
            problems.append("PUBLIC_URL must use https")
        if not self.smtp_host:
            problems.append("SMTP_HOST must be set, or nobody can verify an email address")
        if self.smtp_security == "none" and "." in self.smtp_host:
            problems.append("SMTP_SECURITY=none is only allowed for the built-in mail service (SMTP_HOST=mail), never across the internet")
        if not self.admin_require_2fa:
            problems.append("ADMIN_REQUIRE_2FA must be true")
        if problems:
            raise ValueError("Unsafe production configuration: " + "; ".join(problems))
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
