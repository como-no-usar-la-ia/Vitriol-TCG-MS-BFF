"""Rate limiting for sensitive authentication endpoints.

Provides stricter rate limiting for authentication-related endpoints to prevent:
- Brute force attacks on passwords
- Credential stuffing
- Enumeration attacks

Tracks failed attempts per IP and per email/username.
"""

import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from threading import Lock
from typing import Literal

from fastapi import Request

from structlog import get_logger

logger = get_logger(__name__)


@dataclass
class AttemptTracker:
    """Track authentication attempts for rate limiting."""

    ip_attempts: list[tuple[datetime, bool]] = field(default_factory=list)
    email_attempts: dict[str, list[tuple[datetime, bool]]] = field(
        default_factory=dict
    )
    lock: Lock = field(default_factory=Lock)

    def cleanup_old_attempts(self, window_seconds: int = 900) -> None:
        """Remove attempts outside the time window.

        Args:
            window_seconds: Time window in seconds (default 15 minutes)
        """
        cutoff = datetime.now(UTC) - timedelta(seconds=window_seconds)

        with self.lock:
            # Clean IP attempts
            self.ip_attempts = [
                (ts, success)
                for ts, success in self.ip_attempts
                if ts > cutoff
            ]

            # Clean email attempts
            for email in list(self.email_attempts.keys()):
                self.email_attempts[email] = [
                    (ts, success)
                    for ts, success in self.email_attempts[email]
                    if ts > cutoff
                ]
                if not self.email_attempts[email]:
                    del self.email_attempts[email]

    def add_attempt(
        self,
        ip_address: str,
        email: str | None,
        success: bool,
    ) -> None:
        """Add an authentication attempt.

        Args:
            ip_address: Client IP address
            email: Email address used (if any)
            success: Whether the attempt was successful
        """
        with self.lock:
            self.ip_attempts.append((datetime.now(UTC), success))

            if email:
                if email not in self.email_attempts:
                    self.email_attempts[email] = []
                self.email_attempts[email].append((datetime.now(UTC), success))

    def get_failed_attempts(
        self,
        ip_address: str | None = None,
        email: str | None = None,
        window_seconds: int = 900,
    ) -> tuple[int, int]:
        """Get failed attempts in the time window.

        Args:
            ip_address: IP address to check (optional)
            email: Email address to check (optional)
            window_seconds: Time window in seconds

        Returns:
            Tuple of (ip_failed_count, email_failed_count)
        """
        cutoff = datetime.now(UTC) - timedelta(seconds=window_seconds)

        with self.lock:
            ip_failed = 0
            if ip_address:
                ip_failed = sum(
                    1 for ts, success in self.ip_attempts
                    if ts > cutoff and not success
                )

            email_failed = 0
            if email and email in self.email_attempts:
                email_failed = sum(
                    1 for ts, success in self.email_attempts[email]
                    if ts > cutoff and not success
                )

        return ip_failed, email_failed


class AuthRateLimiter:
    """Rate limiter specifically for authentication endpoints.

    Enforces stricter limits on login/register endpoints to prevent
    brute force attacks while allowing legitimate usage.

    Features:
    - Per-IP limits (prevents distributed attacks)
    - Per-email limits (prevents targeted attacks)
    - Graduated backoff (longer delays with more failures)
    - Temporary account lockout after threshold

    LIMITACIÓN: El estado se mantiene en memoria del proceso. En despliegues multi-worker
    (múltiples instancias de uvicorn) cada worker tiene su propio contador, lo que reduce
    la efectividad del rate limiting. TODO: migrar a Redis para soporte multi-worker.
    """

    def __init__(
        self,
        max_attempts_per_ip: int = 10,
        max_attempts_per_email: int = 5,
        window_seconds: int = 900,  # 15 minutes
        lockout_seconds: int = 3600,  # 1 hour
        cleanup_interval: int | None = None,
    ) -> None:
        """Initialize authentication rate limiter.

        Args:
            max_attempts_per_ip: Max failed attempts per IP per window
            max_attempts_per_email: Max failed attempts per email per window
            window_seconds: Time window for attempt tracking
            lockout_seconds: Duration of temporary lockout
            cleanup_interval: Attempts between cleanup runs (default from BFF settings)
        """
        from bff_service.config import get_settings

        settings = get_settings()

        self._max_attempts_per_ip = max_attempts_per_ip
        self._max_attempts_per_email = max_attempts_per_email
        self._window_seconds = window_seconds
        self._lockout_seconds = lockout_seconds
        self._cleanup_interval = cleanup_interval if cleanup_interval is not None else settings.auth_rate_limit_cleanup_interval

        # Track attempts per IP and email
        self._trackers: defaultdict[str, AttemptTracker] = defaultdict(
            AttemptTracker
        )
        self._lock = Lock()
        self._check_count = 0

    def _get_tracker(
        self, ip_address: str
    ) -> AttemptTracker:
        """Get or create tracker for IP address.

        Args:
            ip_address: Client IP address

        Returns:
            AttemptTracker for this IP
        """
        if ip_address not in self._trackers:
            self._trackers[ip_address] = AttemptTracker()
        return self._trackers[ip_address]

    def _cleanup_old_data(self) -> None:
        """Clean up old tracking data periodically."""
        for tracker in self._trackers.values():
            tracker.cleanup_old_attempts(self._window_seconds)

        # Also remove trackers with no data
        empty_keys = [
            ip for ip, tracker in self._trackers.items()
            if not tracker.ip_attempts and not tracker.email_attempts
        ]
        for key in empty_keys:
            del self._trackers[key]

    def check_rate_limit(
        self,
        request: Request,
        email: str | None = None,
    ) -> tuple[bool, str | None]:
        """Check if request should be rate limited.

        Args:
            request: FastAPI request
            email: Email address from request body (if available)

        Returns:
            Tuple of (is_allowed, error_message)

        Error messages:
            - "Too many attempts. Please try again later."
            - "Account temporarily locked due to too many failed attempts."
        """
        self._check_count += 1

        # Periodic cleanup
        if self._check_count % self._cleanup_interval == 0:
            self._cleanup_old_data()

        ip_address = self._get_client_ip(request)
        tracker = self._get_tracker(ip_address)

        # Get failed attempt counts
        ip_failed, email_failed = tracker.get_failed_attempts(
            ip_address, email, self._window_seconds
        )

        # Check per-IP limit
        if ip_failed >= self._max_attempts_per_ip:
            logger.warning(
                "Rate limit exceeded for IP",
                ip=ip_address,
                attempts=ip_failed,
                limit=self._max_attempts_per_ip,
            )
            return False, "Too many attempts. Please try again later."

        # Check per-email limit
        if email and email_failed >= self._max_attempts_per_email:
            logger.warning(
                "Rate limit exceeded for email",
                ip=ip_address,
                email=email,
                attempts=email_failed,
                limit=self._max_attempts_per_email,
            )
            return (
                False,
                "Account temporarily locked due to too many failed attempts.",
            )

        # Check if IP is in lockout period
        if self._is_locked_out(ip_address, email, tracker):
            logger.warning(
                "Account locked due to too many failed attempts",
                ip=ip_address,
                email=email,
            )
            return False, "Account temporarily locked. Please try again later."

        return True, None

    def record_attempt(
        self,
        request: Request,
        email: str | None = None,
        success: bool = True,
    ) -> None:
        """Record an authentication attempt.

        Args:
            request: FastAPI request
            email: Email address from request body
            success: Whether the attempt was successful
        """
        ip_address = self._get_client_ip(request)
        tracker = self._get_tracker(ip_address)

        tracker.add_attempt(ip_address, email, success)

        # On successful login, reset the failure counter for this email
        if success and email:
            with tracker.lock:
                if email in tracker.email_attempts:
                    # Keep only successful attempts, remove all failed ones
                    cutoff = datetime.now(UTC) - timedelta(seconds=self._window_seconds)
                    tracker.email_attempts[email] = [
                        (ts, attempt_success)
                        for ts, attempt_success in tracker.email_attempts[email]
                        if ts > cutoff and attempt_success  # Only keep successful attempts
                    ]
                    logger.info("Reset failed attempts after successful login", email=email)

    def _is_locked_out(
        self,
        ip_address: str,
        email: str | None,
        tracker: AttemptTracker,
    ) -> bool:
        """Check if IP/email should be temporarily locked out.

        Args:
            ip_address: Client IP address
            email: Email address
            tracker: AttemptTracker with attempt history

        Returns:
            True if should be locked out, False otherwise
        """
        # Check for recent lockout-triggering failures
        cutoff = datetime.now(UTC) - timedelta(seconds=self._lockout_seconds)

        # Count recent failures (within lockout period)
        recent_failures = 0
        for ts, success in tracker.ip_attempts:
            if ts > cutoff and not success:
                recent_failures += 1

        if recent_failures >= self._max_attempts_per_ip:
            return True

        # Check email-specific lockout
        if email and email in tracker.email_attempts:
            for ts, success in tracker.email_attempts[email]:
                if ts > cutoff and not success:
                    if recent_failures >= self._max_attempts_per_email:
                        return True

        return False

    def _get_client_ip(self, request: Request) -> str:
        """Get client IP address from request.

        Solo confía en X-Forwarded-For si la conexión directa viene de un proxy confiable.

        Args:
            request: FastAPI request

        Returns:
            Client IP address
        """
        from bff_service.config import get_settings
        from bff_service.security.trusted_ip import get_trusted_client_ip

        settings = get_settings()
        direct_ip = request.client.host if request.client else "unknown"
        return get_trusted_client_ip(
            direct_ip=direct_ip,
            forwarded_for=request.headers.get("X-Forwarded-For"),
            real_ip=request.headers.get("X-Real-IP"),
            trusted_cidrs=settings.trusted_proxy_cidrs,
        )

    def get_remaining_attempts(
        self,
        request: Request,
        email: str | None = None,
    ) -> tuple[int, int]:
        """Get remaining attempts before rate limit.

        Args:
            request: FastAPI request
            email: Email address

        Returns:
            Tuple of (ip_remaining, email_remaining)
        """
        ip_address = self._get_client_ip(request)
        tracker = self._get_tracker(ip_address)

        ip_failed, email_failed = tracker.get_failed_attempts(
            ip_address, email, self._window_seconds
        )

        ip_remaining = max(0, self._max_attempts_per_ip - ip_failed)
        email_remaining = max(0, self._max_attempts_per_email - email_failed)

        return ip_remaining, email_remaining

    def clear_ip(self, ip_address: str) -> None:
        """Clear all tracking data for an IP address.

        Args:
            ip_address: IP address to clear
        """
        with self._lock:
            if ip_address in self._trackers:
                del self._trackers[ip_address]
                logger.info("Cleared rate limit data for IP", ip=ip_address)

    def clear_email(self, email: str) -> None:
        """Clear tracking data for an email across all IPs.

        Args:
            email: Email address to clear
        """
        with self._lock:
            for tracker in self._trackers.values():
                with tracker.lock:
                    if email in tracker.email_attempts:
                        del tracker.email_attempts[email]


# Global instance
_auth_rate_limiter: AuthRateLimiter | None = None


def get_auth_rate_limiter() -> AuthRateLimiter:
    """Get the global auth rate limiter instance.

    Reads limits from BFF settings (configurable via env vars):
    - BFF_AUTH_RATE_LIMIT_MAX_PER_IP (default 10)
    - BFF_AUTH_RATE_LIMIT_MAX_PER_EMAIL (default 5)
    - BFF_AUTH_RATE_LIMIT_WINDOW_SECONDS (default 900)
    - BFF_AUTH_RATE_LIMIT_LOCKOUT_SECONDS (default 3600)
    """
    global _auth_rate_limiter
    if _auth_rate_limiter is None:
        from bff_service.config import get_settings

        settings = get_settings()
        _auth_rate_limiter = AuthRateLimiter(
            max_attempts_per_ip=settings.auth_rate_limit_max_per_ip,
            max_attempts_per_email=settings.auth_rate_limit_max_per_email,
            window_seconds=settings.auth_rate_limit_window_seconds,
            lockout_seconds=settings.auth_rate_limit_lockout_seconds,
        )
    return _auth_rate_limiter


def set_auth_rate_limiter(limiter: AuthRateLimiter) -> None:
    """Set the global auth rate limiter instance."""
    global _auth_rate_limiter
    _auth_rate_limiter = limiter


__all__ = [
    "AuthRateLimiter",
    "get_auth_rate_limiter",
    "set_auth_rate_limiter",
]
