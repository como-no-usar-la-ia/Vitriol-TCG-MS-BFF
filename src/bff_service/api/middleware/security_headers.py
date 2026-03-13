"""Security headers middleware for BFF API Gateway.

Adds security-related HTTP headers to all responses to protect against:
- XSS attacks
- Clickjacking
- MIME type sniffing
- Cross-site scripting
- Information disclosure
- Frame-based attacks

Headers added:
- Strict-Transport-Security (HSTS): Enforces HTTPS connections
- X-Content-Type-Options: Prevents MIME sniffing
- X-Frame-Options: Prevents clickjacking
- X-XSS-Protection: Enables browser XSS filter
- Content-Security-Policy: Controls resource loading
- Referrer-Policy: Controls referrer information
- Permissions-Policy: Controls browser features
- Cross-Origin-* headers: Advanced cross-origin protections

Raw ASGI implementation to support WebSocket connections.
"""

from typing import TYPE_CHECKING, Literal

from fastapi import Request, Response
from starlette.types import ASGIApp, Receive, Scope, Send

if TYPE_CHECKING:
    from bff_service.config import Settings


class SecurityHeadersConfig:
    """Configuration for security headers."""

    def __init__(
        self,
        # HSTS
        hsts_enabled: bool = True,
        hsts_max_age: int = 31536000,  # 1 year
        hsts_include_subdomains: bool = True,
        hsts_preload: bool = False,
        # CSP
        csp_enabled: bool = True,
        csp_directives: str | None = None,
        # X-Frame-Options
        frame_options: Literal["DENY", "SAMEORIGIN", "ALLOW-FROM"] | None = "SAMEORIGIN",
        # X-Content-Type-Options
        nosniff: bool = True,
        # X-XSS-Protection
        xss_protection: bool = True,
        # Referrer-Policy
        referrer_policy: Literal[
            "no-referrer",
            "no-referrer-when-downgrade",
            "origin",
            "origin-when-cross-origin",
            "same-origin",
            "strict-origin",
            "strict-origin-when-cross-origin",
            "unsafe-url",
        ] = "strict-origin-when-cross-origin",
        # Permissions-Policy
        permissions_policy: str | None = None,
    ) -> None:
        """Initialize security headers configuration.

        Args:
            hsts_enabled: Enable HSTS (only in production/HTTPS)
            hsts_max_age: HSTS max-age in seconds
            hsts_include_subdomains: Apply HSTS to subdomains
            hsts_preload: Add to HSTS preload list
            csp_enabled: Enable Content Security Policy
            csp_directives: Custom CSP directives (default: restrictive)
            frame_options: X-Frame-Options value
            nosniff: Enable X-Content-Type-Options: nosniff
            xss_protection: Enable X-XSS-Protection
            referrer_policy: Referrer-Policy value
            permissions_policy: Permissions-Policy directives
        """
        self.hsts_enabled = hsts_enabled
        self.hsts_max_age = hsts_max_age
        self.hsts_include_subdomains = hsts_include_subdomains
        self.hsts_preload = hsts_preload
        self.csp_enabled = csp_enabled
        self.frame_options = frame_options
        self.nosniff = nosniff
        self.xss_protection = xss_protection
        self.referrer_policy = referrer_policy

        # Default CSP for API (restrictive, allows nothing from external sources)
        if csp_directives is None:
            csp_directives = (
                "default-src 'self'; "
                "script-src 'self'; "
                "style-src 'self'; "
                "img-src 'self' data: https:; "
                "font-src 'self' data:; "
                "connect-src 'self'; "
                "frame-ancestors 'none'; "
                "base-uri 'self'; "
                "form-action 'self'; "
                "frame-src 'none'; "
                "object-src 'none'"
            )
        self.csp_directives = csp_directives

        # Default Permissions-Policy (restrictive for API)
        if permissions_policy is None:
            # Disable most features for an API
            permissions_policy = (
                "geolocation=(), "
                "microphone=(), "
                "camera=(), "
                "payment=(), "
                "usb=(), "
                "magnetometer=(), "
                "gyroscope=(), "
                "accelerometer=(), "
                "autoplay=(), "
                "encrypted-media=(), "
                "fullscreen=(self), "
                "picture-in-picture=(), "
                "sync-xhr=(self)"
            )
        self.permissions_policy = permissions_policy

    @classmethod
    def from_settings(cls, settings: "Settings", environment: str = "production") -> "SecurityHeadersConfig":
        """Create SecurityHeadersConfig from BFF Settings.

        Args:
            settings: BFF settings instance
            environment: Environment name (production, staging, development)

        Returns:
            SecurityHeadersConfig with values from settings or appropriate defaults
        """
        # Use settings values if provided, otherwise use environment-based defaults
        if environment == "production":
            hsts_max_age = settings.security_hsts_max_age
            hsts_include_subdomains = settings.security_hsts_include_subdomains
            hsts_preload = settings.security_hsts_preload
            frame_options = settings.security_frame_options or "SAMEORIGIN"
        elif environment == "staging":
            hsts_max_age = min(settings.security_hsts_max_age, 86400)  # Max 1 day for staging
            hsts_include_subdomains = False
            hsts_preload = False
            frame_options = settings.security_frame_options or "SAMEORIGIN"
        else:  # development
            hsts_max_age = 86400  # 1 day for dev
            hsts_include_subdomains = False
            hsts_preload = False
            frame_options = settings.security_frame_options or "DENY"

        return cls(
            hsts_enabled=(environment in ("production", "staging")),
            hsts_max_age=hsts_max_age,
            hsts_include_subdomains=hsts_include_subdomains,
            hsts_preload=hsts_preload,
            csp_enabled=True,
            csp_directives=settings.security_csp_directives,
            frame_options=frame_options,
            nosniff=True,
            xss_protection=True,
            referrer_policy="strict-origin-when-cross-origin",
            permissions_policy=settings.security_permissions_policy,
        )


class SecurityHeadersMiddleware:
    """Middleware to add security headers to all responses.

    This middleware adds important security headers to help prevent:
    - Cross-Site Scripting (XSS)
    - Clickjacking
    - MIME type sniffing attacks
    - Information disclosure
    - Cross-site leaks

    Raw ASGI implementation to support WebSocket connections.

    Example:
        app = FastAPI()
        app.add_middleware(SecurityHeadersMiddleware)
    """

    def __init__(
        self,
        app: ASGIApp,
        config: SecurityHeadersConfig | None = None,
        environment: str = "production",
    ) -> None:
        """Initialize security headers middleware.

        Args:
            app: ASGI application
            config: Security headers configuration
            environment: Environment name (production, staging, development)
                       In development, HSTS is disabled for HTTP
        """
        self.app = app
        self._config = config or SecurityHeadersConfig()
        self._environment = environment

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """ASGI entry point.

        Args:
            scope: ASGI scope
            receive: ASGI receive callable
            send: ASGI send callable
        """
        # Pass through WebSocket and other non-HTTP connections directly
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        # For HTTP requests, wrap send to add headers
        async def send_wrapper(message: dict) -> None:
            """Wrapper to add security headers before sending response."""
            if message.get("type") == "http.response.start":
                # Add security headers to the response
                headers = list(message.get("headers", []))

                # Helper to add/replace header
                def set_header(name: str, value: str) -> None:
                    name_bytes = name.encode()
                    # Remove existing header with same name
                    headers[:] = [h for h in headers if h[0] != name_bytes]
                    headers.append((name_bytes, value.encode()))

                # X-Content-Type-Options: Prevents MIME sniffing
                if self._config.nosniff:
                    set_header("X-Content-Type-Options", "nosniff")

                # X-Frame-Options: Prevents clickjacking
                if self._config.frame_options:
                    set_header("X-Frame-Options", self._config.frame_options)

                # X-XSS-Protection: Enables browser XSS filter
                if self._config.xss_protection:
                    set_header("X-XSS-Protection", "1; mode=block")

                # Referrer-Policy: Controls referrer information
                set_header("Referrer-Policy", self._config.referrer_policy)

                # Permissions-Policy: Controls browser features
                if self._config.permissions_policy:
                    set_header("Permissions-Policy", self._config.permissions_policy)

                # Content-Security-Policy: Controls resource loading
                if self._config.csp_enabled:
                    path = scope.get("path", "")
                    if path in {"/docs", "/redoc", "/openapi.json"}:
                        # CSP relajado para Swagger UI (usa scripts/estilos inline)
                        csp = "default-src 'self' 'unsafe-inline' https: data:;"
                    else:
                        csp = self._config.csp_directives
                    set_header("Content-Security-Policy", csp)

                # Cross-Origin-Opener-Policy: Controls cross-origin window access
                set_header("Cross-Origin-Opener-Policy", "same-origin")

                # Cross-Origin-Resource-Policy: Controls cross-origin resource access
                set_header("Cross-Origin-Resource-Policy", "same-site")

                # HSTS: Only add in production/HTTPS environments
                # Check if connection is HTTPS
                is_https = False
                for name, value in scope.get("headers", []):
                    if name.decode().lower() == "x-forwarded-proto" and value.decode().lower() == "https":
                        is_https = True
                        break
                    if name.decode().lower() == "scheme" and value.decode().lower() == "https":
                        is_https = True
                        break

                if (
                    self._config.hsts_enabled
                    and is_https
                    and self._environment in ("production", "staging")
                ):
                    hsts_value = f"max-age={self._config.hsts_max_age}"
                    if self._config.hsts_include_subdomains:
                        hsts_value += "; includeSubDomains"
                    if self._config.hsts_preload:
                        hsts_value += "; preload"
                    set_header("Strict-Transport-Security", hsts_value)

                # Cache-Control for API responses (prevent caching sensitive data)
                # For non-GET requests, always prevent caching
                if scope.get("method", "").upper() != "GET":
                    set_header("Cache-Control", "no-store, no-cache, must-revalidate")
                    set_header("Pragma", "no-cache")

                # Remove server information for security
                headers = [h for h in headers if h[0].decode() not in ("Server", "X-Powered-By")]

                # Update message with modified headers
                message["headers"] = headers

            await send(message)

        await self.app(scope, receive, send_wrapper)


def get_default_security_config(environment: str = "production") -> SecurityHeadersConfig:
    """Get default security headers configuration for environment.

    Args:
        environment: Environment name

    Returns:
        SecurityHeadersConfig with appropriate defaults
    """
    if environment == "production":
        return SecurityHeadersConfig(
            hsts_enabled=True,
            hsts_max_age=31536000,  # 1 year
            hsts_include_subdomains=True,
            hsts_preload=True,
            csp_enabled=True,
            frame_options="SAMEORIGIN",
            nosniff=True,
            xss_protection=True,
            referrer_policy="strict-origin-when-cross-origin",
        )
    elif environment == "staging":
        return SecurityHeadersConfig(
            hsts_enabled=True,
            hsts_max_age=86400,  # 1 day (shorter for testing)
            hsts_include_subdomains=False,
            hsts_preload=False,
            csp_enabled=True,
            frame_options="SAMEORIGIN",
            nosniff=True,
            xss_protection=True,
            referrer_policy="strict-origin-when-cross-origin",
        )
    else:  # development
        return SecurityHeadersConfig(
            hsts_enabled=False,  # Disabled for HTTP in development
            hsts_preload=False,
            csp_enabled=True,
            frame_options="DENY",  # More restrictive in dev
            nosniff=True,
            xss_protection=True,
            referrer_policy="strict-origin-when-cross-origin",
        )


__all__ = [
    "SecurityHeadersConfig",
    "SecurityHeadersMiddleware",
    "get_default_security_config",
]
