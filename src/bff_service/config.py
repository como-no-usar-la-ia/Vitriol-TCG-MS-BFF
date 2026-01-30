"""Configuration for BFF Service using pydantic-settings."""

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import SettingsConfigDict

from mtcg_common.config import BaseServiceSettings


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
        description="Secret key for JWT signing",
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
        default="http://localhost:8003",
        description="Search service base URL (future)",
    )

    # Timeout for service calls
    service_timeout_seconds: float = Field(
        default=30.0,
        description="Timeout for calls to downstream services",
    )

    # Rate Limiting (for Phase 5)
    rate_limit_enabled: bool = False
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

    def get_nats_client_id(self) -> str:
        """Get NATS client ID, generating if not set."""
        return super().get_nats_client_id(service_name="bff")


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()
