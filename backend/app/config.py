"""Central configuration. Every environment variable the backend reads is declared here."""

from functools import lru_cache
from typing import Literal

from pydantic import BaseModel, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_APP_SECRET = "dev-app-secret"  # noqa: S105 - documented development-only value
DEV_VERIFY_TOKEN = "dev-verify-token"  # noqa: S105


class ModelPrice(BaseModel):
    """USD per one million tokens."""

    input: float
    output: float


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    environment: Literal["development", "testing", "staging", "production"] = "development"
    log_level: str = "INFO"
    frontend_url: str = "http://localhost:3000"
    cors_origins: list[str] = ["http://localhost:3000"]

    whatsapp_provider: Literal["mock", "meta"] = "mock"
    ai_provider: Literal["mock", "openai", "anthropic"] = "mock"
    embedding_provider: Literal["mock", "openai"] = "mock"
    marketing_provider: Literal["mock", "meta"] = "mock"
    vector_backend: Literal["bruteforce", "firestore"] = "bruteforce"

    firebase_project_id: str = "demo-leadflow"
    firebase_storage_bucket: str = "demo-leadflow.appspot.com"
    check_revoked_tokens: bool = True
    require_verified_email: bool = True

    redis_url: str = "redis://localhost:6379/0"
    max_task_retries: int = 6

    meta_graph_version: str = "v24.0"
    meta_app_secret: SecretStr = SecretStr(DEV_APP_SECRET)
    meta_webhook_verify_token: SecretStr = SecretStr(DEV_VERIFY_TOKEN)

    openai_api_key: SecretStr | None = None
    openai_model: str = "gpt-5-mini"
    openai_embedding_model: str = "text-embedding-3-small"
    anthropic_api_key: SecretStr | None = None
    anthropic_model: str = "claude-sonnet-5-6"
    ai_pricing: dict[str, ModelPrice] = Field(default_factory=dict)
    embedding_dimensions: int = 768

    credential_encryption_keys: SecretStr | None = None
    sentry_dsn: str | None = None

    rate_limit_per_minute: int = 300
    max_request_bytes: int = 12 * 1024 * 1024
    max_upload_bytes: int = 10 * 1024 * 1024
    webhook_event_retention_days: int = 7

    @property
    def is_deployed(self) -> bool:
        return self.environment in ("staging", "production")

    @model_validator(mode="after")
    def _reject_insecure_deployment(self) -> "Settings":
        """Refuse to start a deployed environment with development secrets or mock providers."""
        if self.is_deployed:
            problems: list[str] = []
            if self.meta_app_secret.get_secret_value() == DEV_APP_SECRET:
                problems.append("META_APP_SECRET is the development value")
            if self.meta_webhook_verify_token.get_secret_value() == DEV_VERIFY_TOKEN:
                problems.append("META_WEBHOOK_VERIFY_TOKEN is the development value")
            if not self.credential_encryption_keys:
                problems.append("CREDENTIAL_ENCRYPTION_KEYS is required")
            if "*" in self.cors_origins:
                problems.append("CORS_ORIGINS must not contain *")
            # Defaults that would start without complaint and then fail for users.
            if not self.frontend_url.startswith("https://"):
                problems.append("FRONTEND_URL must start with https://")
            if not all(origin.startswith("https://") for origin in self.cors_origins if origin != "*"):
                problems.append("CORS_ORIGINS must start with https://")
            if "//localhost" in self.redis_url:
                problems.append("REDIS_URL is the development value")
            if self.environment == "production" and self.vector_backend == "bruteforce":
                problems.append("VECTOR_BACKEND must be firestore in production")
            if self.environment == "production" and "mock" in (
                self.whatsapp_provider,
                self.ai_provider,
                self.embedding_provider,
                self.marketing_provider,
            ):
                problems.append("mock providers are not allowed in production")
            if problems:
                raise ValueError("; ".join(problems))
        if self.ai_provider == "openai" and not self.openai_api_key:
            raise ValueError("OPENAI_API_KEY is required when AI_PROVIDER=openai")
        if self.embedding_provider == "openai" and not self.openai_api_key:
            raise ValueError("OPENAI_API_KEY is required when EMBEDDING_PROVIDER=openai")
        if self.ai_provider == "anthropic" and not self.anthropic_api_key:
            raise ValueError("ANTHROPIC_API_KEY is required when AI_PROVIDER=anthropic")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
