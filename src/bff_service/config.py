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

    # Database - reads from BFF_DATABASE_URL or DATABASE_URL env var
    database_url: str = Field(
        default_factory=lambda: os.environ.get(
            "BFF_DATABASE_URL",
            os.environ.get(
                "DATABASE_URL",
                "postgresql+asyncpg://__REDACTADO_URL_CON_CREDENCIAL_DE_MICROSERVICES_SEAR__@localhost:5432/mtcg"
            )
        ),
        description="PostgreSQL connection URL with async driver",
    )

    # API override - reads from BFF_API_PORT and BFF_API_WORKERS env vars
    api_port: int = Field(
        default_factory=lambda: int(os.environ.get("BFF_API_PORT", "8000")),
        description="BFF API port",
    )
    api_workers: int = Field(
        default_factory=lambda: int(os.environ.get("BFF_API_WORKERS", "1")),
        description="Number of API workers",
    )

    # CORS - reads from BFF_CORS_ORIGINS env var (comma-separated or JSON array)
    def _parse_cors_origins() -> list[str]:
        import json
        val = os.environ.get("BFF_CORS_ORIGINS", "")
        if not val:
            return ["http://localhost:3000", "http://localhost:8080", "http://localhost:8000", "ws://localhost:8000", "http://localhost"]
        # Try JSON first
        if val.strip().startswith("["):
            try:
                return json.loads(val)
            except json.JSONDecodeError:
                pass
        # Fall back to comma-separated
        return val.split(",")

    cors_origins: list[str] = Field(
        default_factory=_parse_cors_origins,
        description="Allowed CORS origins (comma-separated or JSON array)",
    )
    cors_allow_credentials: bool = True
    cors_allow_methods: list[str] = ["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"]
    cors_allow_headers: list[str] = [
        "Authorization", "Content-Type", "X-Requested-With", "ngrok-skip-browser-warning"
    ]

    # JWT Configuration - reads from BFF_JWT_* env vars
    jwt_secret_key: str = Field(
        default_factory=lambda: os.environ.get(
            "BFF_JWT_SECRET_KEY",
            "change-this-secret-key-in-production"
        ),
        description="Secret key for JWT signing. Must be at least 32 characters in production.",
        min_length=16,
    )
    jwt_algorithm: str = Field(
        default_factory=lambda: os.environ.get("BFF_JWT_ALGORITHM", "HS256"),
        description="JWT signing algorithm",
    )
    jwt_access_token_expire_minutes: int = Field(
        default_factory=lambda: int(os.environ.get("BFF_JWT_ACCESS_TOKEN_EXPIRE_MINUTES", "60")),
        description="JWT access token expiration (minutes)",
    )
    jwt_refresh_token_expire_days: int = Field(
        default_factory=lambda: int(os.environ.get("BFF_JWT_REFRESH_TOKEN_EXPIRE_DAYS", "30")),
        description="JWT refresh token expiration (days)",
    )

    # Service URLs - reads from BFF_*_SERVICE_URL env vars
    catalog_service_url: str = Field(
        default_factory=lambda: os.environ.get("BFF_CATALOG_SERVICE_URL", "http://localhost:8001"),
        description="Catalog service base URL",
    )
    library_service_url: str = Field(
        default_factory=lambda: os.environ.get("BFF_LIBRARY_SERVICE_URL", "http://localhost:8002"),
        description="Library service base URL",
    )
    search_service_url: str = Field(
        default_factory=lambda: os.environ.get("BFF_SEARCH_SERVICE_URL", "http://localhost:8004"),
        description="Search service base URL",
    )
    ingest_service_url: str = Field(
        default_factory=lambda: os.environ.get("BFF_INGEST_SERVICE_URL", "http://localhost:8003"),
        description="Ingest service base URL",
    )
    ocr_service_url: str = Field(
        default_factory=lambda: os.environ.get("BFF_OCR_SERVICE_URL", "http://localhost:8005"),
        description="OCR service base URL",
    )
    vector_service_url: str = Field(
        default_factory=lambda: os.environ.get("BFF_VECTOR_SERVICE_URL", "http://localhost:8006"),
        description="Vector Indexer service base URL",
    )
    rules_service_url: str = Field(
        default_factory=lambda: os.environ.get("BFF_RULES_SERVICE_URL", "http://localhost:8007"),
        description="Rules service base URL",
    )

    # Timeout for service calls - reads from BFF_SERVICE_TIMEOUT_SECONDS env var
    service_timeout_seconds: float = Field(
        default_factory=lambda: float(os.environ.get("BFF_SERVICE_TIMEOUT_SECONDS", "30.0")),
        description="Timeout for calls to downstream services (seconds)",
    )

    # Rate Limiting - reads from BFF_RATE_LIMIT_* env vars
    rate_limit_enabled: bool = Field(
        default_factory=lambda: os.environ.get("BFF_RATE_LIMIT_ENABLED", "true").lower() == "true",
        description="Enable rate limiting middleware",
    )
    rate_limit_redis_url: str = Field(
        default_factory=lambda: os.environ.get(
            "BFF_RATE_LIMIT_REDIS_URL",
            os.environ.get("REDIS_URL", "redis://localhost:6379/0")
        ),
        description="Redis URL for rate limiting",
    )
    rate_limit_per_tenant: int = Field(
        default_factory=lambda: int(os.environ.get("BFF_RATE_LIMIT_PER_TENANT", "1000")),
        description="Requests per tenant per hour",
    )
    rate_limit_per_user: int = Field(
        default_factory=lambda: int(os.environ.get("BFF_RATE_LIMIT_PER_USER", "100")),
        description="Requests per user per minute",
    )
    rate_limit_per_ip: int = Field(
        default_factory=lambda: int(os.environ.get("BFF_RATE_LIMIT_PER_IP", "10")),
        description="Requests per IP per second (burst)",
    )

    # Logging - reads from BFF_LOG_FORMAT and BFF_LOG_LEVEL env vars
    log_format: Literal["json", "text"] = Field(
        default_factory=lambda: os.environ.get("BFF_LOG_FORMAT", "json"),  # type: ignore
        description="Log format (json or text)",
    )
    log_level: str = Field(
        default_factory=lambda: os.environ.get("BFF_LOG_LEVEL", "INFO"),
        description="Log level",
    )
    environment: str = Field(
        default_factory=lambda: os.environ.get("ENVIRONMENT", "development"),
        description="Environment (development, staging, production)",
    )

    # Batch settings - reads from BFF_BATCH_* env vars
    batch_max_operations: int = Field(
        default_factory=lambda: int(os.environ.get("BFF_BATCH_MAX_OPERATIONS", "100")),
        ge=1,
        le=1000,
        description="Max operations per batch request",
    )
    batch_default_timeout_seconds: float = Field(
        default_factory=lambda: float(os.environ.get("BFF_BATCH_DEFAULT_TIMEOUT_SECONDS", "30.0")),
        ge=1,
        le=300,
        description="Default timeout for batch operations",
    )

    # Streaming settings - reads from BFF_STREAMING_* env vars
    streaming_enabled: bool = Field(
        default_factory=lambda: os.environ.get("BFF_STREAMING_ENABLED", "true").lower() == "true",
        description="Enable streaming responses",
    )
    streaming_page_size: int = Field(
        default_factory=lambda: int(os.environ.get("BFF_STREAMING_PAGE_SIZE", "100")),
        ge=10,
        le=1000,
        description="Items per page when streaming",
    )

    # Payload size limits - reads from BFF_MAX_BODY_SIZE env var
    max_body_size: int = Field(
        default_factory=lambda: int(os.environ.get("BFF_MAX_BODY_SIZE", str(10 * 1024 * 1024))),
        ge=1024 * 1024,  # 1MB minimum
        le=100 * 1024 * 1024,  # 100MB maximum
        description="Maximum request body size in bytes",
    )

    # WebSocket settings - reads from BFF_WS_* env vars
    ws_heartbeat_interval_seconds: int = Field(
        default_factory=lambda: int(os.environ.get("BFF_WS_HEARTBEAT_INTERVAL_SECONDS", "60")),
        ge=10,
        le=600,
        description="WebSocket heartbeat interval in seconds (ping frequency)",
    )
    ws_heartbeat_timeout_seconds: int = Field(
        default_factory=lambda: int(os.environ.get("BFF_WS_HEARTBEAT_TIMEOUT_SECONDS", "120")),
        ge=30,
        le=1200,
        description="WebSocket heartbeat timeout in seconds (disconnect unresponsive clients)",
    )

    # Security Headers - reads from BFF_SECURITY_* env vars
    security_hsts_max_age: int = Field(
        default_factory=lambda: int(os.environ.get("BFF_SECURITY_HSTS_MAX_AGE", "31536000")),
        description="HSTS max-age in seconds (default: 1 year)",
    )
    security_hsts_include_subdomains: bool = Field(
        default_factory=lambda: os.environ.get("BFF_SECURITY_HSTS_INCLUDE_SUBDOMAINS", "true").lower() == "true",
        description="HSTS includeSubDomains directive",
    )
    security_hsts_preload: bool = Field(
        default_factory=lambda: os.environ.get("BFF_SECURITY_HSTS_PRELOAD", "false").lower() == "true",
        description="HSTS preload directive",
    )
    security_csp_directives: str | None = Field(
        default_factory=lambda: os.environ.get("BFF_SECURITY_CSP_DIRECTIVES"),
        description="Custom Content Security Policy directives (default: restrictive)",
    )
    security_permissions_policy: str | None = Field(
        default_factory=lambda: os.environ.get("BFF_SECURITY_PERMISSIONS_POLICY"),
        description="Custom Permissions Policy directives (default: restrictive)",
    )
    security_frame_options: str | None = Field(
        default_factory=lambda: os.environ.get("BFF_SECURITY_FRAME_OPTIONS", "SAMEORIGIN"),
        description="X-Frame-Options header value (DENY, SAMEORIGIN, ALLOW-FROM)",
    )

    # Trusted proxy CIDRs - reads from BFF_TRUSTED_PROXY_IPS env var
    trusted_proxy_cidrs: list[str] = Field(
        default_factory=lambda: [
            c.strip() for c in os.environ.get(
                "BFF_TRUSTED_PROXY_IPS", "127.0.0.1,172.0.0.0/8,192.0.2.1/8"
            ).split(",")
        ],
        description="CIDRs de proxies confiables para X-Forwarded-For",
    )

    # IP Blocking - reads from BFF_IP_BLOCK_* env vars
    ip_block_threshold: int = Field(
        default_factory=lambda: int(os.environ.get("BFF_IP_BLOCK_THRESHOLD", "5")),
        description="Number of violations before auto-blocking an IP",
    )
    ip_block_duration: int = Field(
        default_factory=lambda: int(os.environ.get("BFF_IP_BLOCK_DURATION", "3600")),
        description="Duration of IP block in seconds (default: 1 hour)",
    )

    # Service Client - reads from BFF_SERVICE_* env vars
    service_max_retries: int = Field(
        default_factory=lambda: int(os.environ.get("BFF_SERVICE_MAX_RETRIES", "3")),
        description="Maximum retry attempts for service calls",
    )
    service_backoff_factor: float = Field(
        default_factory=lambda: float(os.environ.get("BFF_SERVICE_BACKOFF_FACTOR", "0.5")),
        description="Backoff multiplier for exponential retry delay",
    )

    # Aggregation Service - reads from BFF_AGGREGATION_* env vars
    aggregation_timeout_seconds: float = Field(
        default_factory=lambda: float(os.environ.get("BFF_AGGREGATION_TIMEOUT_SECONDS", "5.0")),
        description="Timeout for individual service calls during aggregation",
    )

    # NATS Consumer - reads from BFF_NATS_* env vars
    nats_batch_size: int = Field(
        default_factory=lambda: int(os.environ.get("BFF_NATS_BATCH_SIZE", "10")),
        description="Batch size for NATS message fetching",
    )
    nats_nak_delay: int = Field(
        default_factory=lambda: int(os.environ.get("BFF_NATS_NAK_DELAY", "5")),
        description="Delay in seconds for NAK (negative acknowledgment) retries",
    )

    # Rate Limiting Cleanup - reads from BFF_RATE_LIMIT_* env vars
    rate_limit_cleanup_interval: int = Field(
        default_factory=lambda: int(os.environ.get("BFF_RATE_LIMIT_CLEANUP_INTERVAL", "100")),
        description="Number of checks before running rate limit cleanup",
    )
    auth_rate_limit_cleanup_interval: int = Field(
        default_factory=lambda: int(os.environ.get("BFF_AUTH_RATE_LIMIT_CLEANUP_INTERVAL", "100")),
        description="Number of checks before running auth rate limit cleanup",
    )

    # Auth Rate Limiting - reads from BFF_AUTH_RATE_LIMIT_* env vars
    auth_rate_limit_max_per_ip: int = Field(
        default_factory=lambda: int(os.environ.get("BFF_AUTH_RATE_LIMIT_MAX_PER_IP", "10")),
        description="Max failed auth attempts per IP per window (default 10)",
    )
    auth_rate_limit_max_per_email: int = Field(
        default_factory=lambda: int(os.environ.get("BFF_AUTH_RATE_LIMIT_MAX_PER_EMAIL", "5")),
        description="Max failed auth attempts per email per window (default 5)",
    )
    auth_rate_limit_window_seconds: int = Field(
        default_factory=lambda: int(os.environ.get("BFF_AUTH_RATE_LIMIT_WINDOW_SECONDS", "900")),
        description="Auth rate limit window in seconds (default 900 = 15 min)",
    )
    auth_rate_limit_lockout_seconds: int = Field(
        default_factory=lambda: int(os.environ.get("BFF_AUTH_RATE_LIMIT_LOCKOUT_SECONDS", "3600")),
        description="Auth lockout duration in seconds (default 3600 = 1 hour)",
    )

    # Email - reads from EMAIL_* env vars
    email_provider: str = Field(
        default_factory=lambda: os.environ.get("EMAIL_PROVIDER", "smtp"),
        description="Email provider: smtp (Mailpit) o resend",
    )
    email_from: str = Field(
        default_factory=lambda: os.environ.get("EMAIL_FROM", "correo-redactado@example.invalid"),
        description="Dirección remitente de los emails",
    )
    email_smtp_host: str = Field(
        default_factory=lambda: os.environ.get("EMAIL_SMTP_HOST", "localhost"),
        description="Host SMTP (Mailpit en dev)",
    )
    email_smtp_port: int = Field(
        default_factory=lambda: int(os.environ.get("EMAIL_SMTP_PORT", "1025")),
        description="Puerto SMTP (1025 para Mailpit)",
    )
    resend_api_key: str = Field(
        default_factory=lambda: os.environ.get("RESEND_API_KEY", ""),
        description="API key de Resend (solo EMAIL_PROVIDER=resend)",
    )
    frontend_base_url: str = Field(
        default_factory=lambda: os.environ.get("FRONTEND_BASE_URL", "http://localhost:3000"),
        description="URL base del frontend SvelteKit para links en emails",
    )
    password_reset_token_expire_minutes: int = Field(
        default=30,
        description="Minutos de validez del token de reset de contraseña",
    )
    email_verification_token_expire_hours: int = Field(
        default=48,
        description="Horas de validez del token de verificación de email",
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

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, v: str) -> str:
        """Verifica que no se usen credenciales de desarrollo en producción."""
        if os.environ.get("ENVIRONMENT") == "production" and "__REDACTADO_CLAVE_EN_DATABASE_URL__" in v:
            raise ValueError(
                "database_url contiene credenciales de desarrollo en ENVIRONMENT=production"
            )
        return v

    @field_validator("jwt_algorithm")
    @classmethod
    def validate_jwt_algorithm(cls, v: str) -> str:
        """Valida que el algoritmo JWT sea uno de los HMAC permitidos."""
        if v not in {"HS256", "HS384", "HS512"}:
            raise ValueError(
                f"jwt_algorithm debe ser HS256/HS384/HS512, recibido: {v!r}"
            )
        return v

    def get_nats_client_id(self) -> str:
        """Get NATS client ID, generating if not set."""
        return super().get_nats_client_id(service_name="bff")


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()
