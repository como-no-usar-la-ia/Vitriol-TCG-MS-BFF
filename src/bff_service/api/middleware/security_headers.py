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
"""

from typing import Literal

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp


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
                "script-src 'self' 'unsafe-inline' 'unsafe-eval'; "
                "style-src 'self' 'unsafe-inline'; "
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


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Middleware to add security headers to all responses.

    This middleware adds important security headers to help prevent:
    - Cross-Site Scripting (XSS)
    - Clickjacking
    - MIME type sniffing attacks
    - Information disclosure
    - Cross-site leaks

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
        super().__init__(app)
        self._config = config or SecurityHeadersConfig()
        self._environment = environment

    async def dispatch(self, request: Request, call_next) -> Response:
        """Process request and add security headers to response.

        Args:
            request: Incoming request
            call_next: Next middleware/route handler

        Returns:
            Response with security headers added
        """
        response: Response = await call_next(request)

        # X-Content-Type-Options: Prevents MIME sniffing
        if self._config.nosniff:
            response.headers["X-Content-Type-Options"] = "nosniff"

        # X-Frame-Options: Prevents clickjacking
        if self._config.frame_options:
            response.headers["X-Frame-Options"] = self._config.frame_options

        # X-XSS-Protection: Enables browser XSS filter
        if self._config.xss_protection:
            response.headers["X-XSS-Protection"] = "1; mode=block"

        # Referrer-Policy: Controls referrer information
        response.headers["Referrer-Policy"] = self._config.referrer_policy

        # Permissions-Policy: Controls browser features
        if self._config.permissions_policy:
            response.headers["Permissions-Policy"] = self._config.permissions_policy

        # Content-Security-Policy: Controls resource loading
        if self._config.csp_enabled:
            response.headers["Content-Security-Policy"] = self._config.csp_directives

        # Cross-Origin-Opener-Policy: Controls cross-origin window access
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin"

        # Cross-Origin-Resource-Policy: Controls cross-origin resource access
        response.headers["Cross-Origin-Resource-Policy"] = "same-site"

        # HSTS: Only add in production/HTTPS environments
        is_https = request.url.scheme == "https" or request.headers.get(
            "X-Forwarded-Proto"
        ) == "https"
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
            response.headers["Strict-Transport-Security"] = hsts_value

        # Cache-Control for API responses (prevent caching sensitive data)
        # For non-GET requests, always prevent caching
        if request.method.upper() != "GET":
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
            response.headers["Pragma"] = "no-cache"

        # Remove server information for security
        # Note: Can't fully remove these headers as they may be set by the server
        # But we can overwrite them with minimal information
        try:
            del response.headers["Server"]
        except KeyError:
            pass
        try:
            del response.headers["X-Powered-By"]
        except KeyError:
            pass

        return response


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
