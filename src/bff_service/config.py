"""Configuration for BFF Service using pydantic-settings."""

import os
from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import SettingsConfigDict

from mtcg_common.config import BaseServiceSettings
from mtcg_common.security.config_validator import (
    SecurityValidator,
    generate_secret_key,
    is_insecure_default,
)


class Settings(BaseServiceSettings):
    """BFF Service settings.

    Extends BaseServiceSettings with BFF-specific configuration.
    """

    model_config = SettingsConfigDict(
        env_prefix="BFF_",
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Database - override with async driver (required for SQLAlchemy async)
    database_url: str = "postgresql+asyncpg://__REDACTADO_URL_CON_CREDENCIAL_DE_MICROSERVICES_SEAR__@localhost:5432/mtcg"

    # API override
    api_port: int = 8000
    api_workers: int = 1

    # CORS
    cors_origins: list[str] = Field(
        default=["http://localhost:3000", "http://localhost:8080"],
        description="Allowed CORS origins",
    )
    cors_allow_credentials: bool = True
    cors_allow_methods: list[str] = ["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"]
    cors_allow_headers: list[str] = ["*"]

    # JWT Configuration (for Phase 2)
    jwt_secret_key: str = Field(
        default="change-this-secret-key-in-production",
        description="Secret key for JWT signing. Must be at least 32 characters in production.",
        min_length=16,
    )
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 60
    jwt_refresh_token_expire_days: int = 30

    # Service URLs
    catalog_service_url: str = Field(
        default="http://localhost:8001",
        description="Catalog service base URL",
    )
    library_service_url: str = Field(
        default="http://localhost:8002",
        description="Library service base URL",
    )
    search_service_url: str = Field(
        default="http://localhost:8004",
        description="Search service base URL",
    )
    ingest_service_url: str = Field(
        default="http://localhost:8003",
        description="Ingest service base URL",
    )

    # Timeout for service calls
    service_timeout_seconds: float = Field(
        default=30.0,
        description="Timeout for calls to downstream services",
    )

    # Rate Limiting (enabled by default in production)
    rate_limit_enabled: bool = Field(
        default_factory=lambda: os.environ.get("ENVIRONMENT", "development") != "development",
        description="Enable rate limiting middleware",
    )
    rate_limit_redis_url: str = Field(
        default="redis://localhost:6379/0",
        description="Redis URL for rate limiting",
    )
    rate_limit_per_tenant: int = Field(
        default=1000,
        description="Requests per tenant per hour",
    )
    rate_limit_per_user: int = Field(
        default=100,
        description="Requests per user per minute",
    )
    rate_limit_per_ip: int = Field(
        default=10,
        description="Requests per IP per second (burst)",
    )

    # Logging
    log_format: Literal["json", "text"] = "json"
    log_level: str = "INFO"
    environment: str = "development"

    # Batch settings
    batch_max_operations: int = Field(
        default=100,
        ge=1,
        le=1000,
        description="Max operations per batch request",
    )
    batch_default_timeout_seconds: float = Field(
        default=30.0,
        ge=1,
        le=300,
        description="Default timeout for batch operations",
    )

    # Streaming settings
    streaming_enabled: bool = Field(
        default=True,
        description="Enable streaming responses",
    )
    streaming_page_size: int = Field(
        default=100,
        ge=10,
        le=1000,
        description="Items per page when streaming",
    )

    # Payload size limits (DDoS protection)
    max_body_size: int = Field(
        default=10 * 1024 * 1024,  # 10MB
        ge=1024 * 1024,  # 1MB minimum
        le=100 * 1024 * 1024,  # 100MB maximum
        description="Maximum request body size in bytes",
    )

    @field_validator("jwt_secret_key")
    @classmethod
    def validate_jwt_secret(cls, v: str) -> str:
        """Validate JWT secret key for security.

        Args:
            v: The secret key value

        Returns:
            The validated secret key

        Raises:
            ValueError: If using insecure default in production
        """
        # Get current environment
        env = os.environ.get("ENVIRONMENT", "development")

        # Check for insecure defaults in production
        if env in ("production", "staging"):
            if is_insecure_default(v):
                raise ValueError(
                    "JWT_SECRET_KEY cannot use default value in production. "
                    "Set BFF_JWT_SECRET_KEY environment variable to a secure random value "
                    f"(at least 32 characters). Generate one with: python -c 'import secrets; print(secrets.token_urlsafe(32))'"
                )
            if len(v) < 32:
                raise ValueError(
                    f"JWT_SECRET_KEY must be at least 32 characters in production (current: {len(v)})"
                )

        # Log warning in development if using default
        if env == "development" and is_insecure_default(v):
            import warnings
            warnings.warn(
                "Using default JWT secret key. This is insecure for production! "
                "Set BFF_JWT_SECRET_KEY environment variable.",
                RuntimeWarning,
                stacklevel=2,
            )

        return v

    def get_nats_client_id(self) -> str:
        """Get NATS client ID, generating if not set."""
        return super().get_nats_client_id(service_name="bff")


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()
