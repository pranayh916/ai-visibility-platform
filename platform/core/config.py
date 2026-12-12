"""Centralized Pydantic v2 configuration for the AI Visibility Platform."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables and optional .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application
    app_env: Literal["development", "test", "staging", "production"] = "development"
    app_name: str = "ai-visibility-platform"
    app_version: str = "0.1.0"
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    log_level: str = "INFO"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    frontend_base_url: str = "http://localhost:3000"

    # Database (separate application role vs migration-owner role)
    database_url: str = (
        "postgresql+psycopg://avp_app:avp_app_dev_password@localhost:5432/ai_visibility_dev"
    )
    migration_database_url: str = (
        "postgresql+psycopg://avp_migrator:avp_migrator_dev_password@localhost:5432/ai_visibility_dev"
    )

    # Redis & Celery
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend: str = "redis://localhost:6379/1"
    celery_task_always_eager: bool = False

    # Authentication (OIDC)
    oidc_enabled: bool = False
    oidc_issuer_url: str = ""
    oidc_client_id: str = ""
    oidc_client_secret: SecretStr = SecretStr("")
    oidc_redirect_uri: str = "http://localhost:8000/api/auth/callback"
    session_secret_key: SecretStr = SecretStr("dev-only-insecure-change-me-at-least-32-chars")
    session_cookie_secure: bool = False

    # Google Search Console OAuth & Token Encryption (P1-01)
    google_oauth_client_id: str = ""
    google_oauth_client_secret: SecretStr = SecretStr("")
    google_oauth_redirect_uri: str = "http://localhost:8000/v1/integrations/gsc/callback"
    integration_token_encryption_key: SecretStr = SecretStr("")

    # Object storage (S3-compatible or local dev fallback)
    storage_backend: Literal["local", "s3"] = "local"
    local_storage_path: str = ".local_storage"
    s3_endpoint_url: str = ""
    s3_bucket_name: str = "ai-visibility-evidence"
    s3_region: str = "us-east-1"
    s3_access_key_id: SecretStr = SecretStr("")
    s3_secret_access_key: SecretStr = SecretStr("")
    storage_max_upload_bytes: int = 10 * 1024 * 1024  # 10 MB

    # AI Providers
    openai_api_key: SecretStr = SecretStr("")
    openai_default_model: str = "gpt-4o-mini"
    gemini_api_key: SecretStr = SecretStr("")
    gemini_default_model: str = "gemini-3.8-flash"
    perplexity_api_key: SecretStr = SecretStr("")
    perplexity_default_model: str = "sonar"
    ai_request_timeout_seconds: float = Field(default=45.0, gt=0)
    ai_pricing_config_path: str = "infra/configuration/provider_pricing.json"

    # Secure Website Fetcher
    fetcher_connect_timeout_seconds: float = Field(default=5.0, gt=0)
    fetcher_read_timeout_seconds: float = Field(default=15.0, gt=0)
    fetcher_max_response_bytes: int = Field(default=10 * 1024 * 1024, gt=0)
    fetcher_max_redirects: int = Field(default=5, ge=0, le=10)
    fetcher_user_agent: str = "AIVisibilityPlatformBot/0.1 (+https://example.com/bot)"

    # OpenTelemetry
    otel_enabled: bool = False
    otel_exporter_otlp_endpoint: str = ""
    otel_service_name: str = "ai-visibility-platform-api"

    @model_validator(mode="after")
    def validate_production_guards(self) -> Settings:
        if self.app_env in {"staging", "production"}:
            if not self.oidc_enabled:
                raise ValueError("OIDC_ENABLED must be true in staging and production.")
            if not self.oidc_issuer_url or not self.oidc_client_id:
                raise ValueError("OIDC_ISSUER_URL and OIDC_CLIENT_ID are required when OIDC is enabled.")
            if len(self.session_secret_key.get_secret_value()) < 32:
                raise ValueError("SESSION_SECRET_KEY must be at least 32 characters in staging/production.")
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def pricing_config_file(self) -> Path:
        return Path(self.ai_pricing_config_path)

    def has_openai_key(self) -> bool:
        return bool(self.openai_api_key.get_secret_value().strip())

    def has_gemini_key(self) -> bool:
        return bool(self.gemini_api_key.get_secret_value().strip())

    def has_perplexity_key(self) -> bool:
        return bool(self.perplexity_api_key.get_secret_value().strip())

    def has_google_oauth_config(self) -> bool:
        return bool(
            self.google_oauth_client_id.strip()
            and self.google_oauth_client_secret.get_secret_value().strip()
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
