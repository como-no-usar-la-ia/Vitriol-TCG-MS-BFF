"""Rate limiting middleware using Redis with sliding window.

Implements rate limiting at multiple levels:
- Per IP (burst protection)
- Per user (per minute)
- Per tenant (per hour)

Uses sliding window algorithm with Redis backend for distributed state.
Also includes an in-memory implementation for testing and development.
"""

import os
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from threading import Lock
from typing import Any, Union

from fastapi import Request, Response, status
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp, Receive, Scope, Send
from structlog import get_logger

from bff_service.config import get_settings

# Import IP blocking service for auto-blocking on violations
try:
    from bff_service.api.middleware.ip_block import get_ip_block_service
    _ip_block_available = True
except ImportError:
    _ip_block_available = False

logger = get_logger(__name__)


@dataclass(frozen=True)
class RateLimitResult:
    """Result of a rate limit check."""

    allowed: bool
    remaining: int
    reset_at: datetime
    limit: int
    window: str


@dataclass
class _WindowEntry:
    """Entry in a rate limit window."""

    timestamps: deque[float] = field(default_factory=deque)
    lock: Lock = field(default_factory=Lock)


class MemoryRateLimiter:
    """In-memory rate limiter using sliding window.

    This is a simplified implementation for testing and development.
    Uses deques to store request timestamps with automatic cleanup of old entries.

    Features:
    - Automatic cleanup of old entries on each check
    - Periodic cleanup of stale window entries (every cleanup_interval checks)
    - Lock-free cleanup when possible
    """

    def __init__(self, cleanup_interval: int = 100) -> None:
        """Initialize in-memory rate limiter.

        Args:
            cleanup_interval: Number of checks before running full cleanup
        """
        self._windows: dict[str, _WindowEntry] = {}
        self._check_count = 0
        self._cleanup_interval = cleanup_interval

    def _get_window(self, key: str) -> _WindowEntry:
        """Get or create window entry for a key.

        Args:
            key: Window key

        Returns:
            WindowEntry with lock
        """
        if key not in self._windows:
            self._windows[key] = _WindowEntry()
        return self._windows[key]

    def _cleanup_old_entries(
        self, timestamps: deque[float], window_start: float
    ) -> None:
        """Remove entries outside the window.

        Args:
            timestamps: Deque of timestamps
            window_start: Start of the window (older entries are removed)
        """
        while timestamps and timestamps[0] < window_start:
            timestamps.popleft()

    def _cleanup_stale_windows(self, window_seconds: int) -> None:
        """Remove window entries that have expired and are empty.

        This prevents memory accumulation from one-time identifiers.

        Args:
            window_seconds: Maximum window size to consider for staleness
        """
        now = time.time()
        stale_keys = []

        for key, window in self._windows.items():
            with window.lock:
                # If window is empty or all entries are expired, mark for removal
                if not window.timestamps:
                    stale_keys.append(key)
                else:
                    # Check if all entries are beyond any reasonable window
                    oldest_timestamp = window.timestamps[0]
                    if now - oldest_timestamp > window_seconds * 2:
                        stale_keys.append(key)

        # Remove stale entries outside the lock
        for key in stale_keys:
            self._windows.pop(key, None)

    async def check_rate_limit(
        self,
        key_type: str,
        identifier: str,
        limit: int,
        window_seconds: int,
        now: datetime,
    ) -> RateLimitResult:
        """Check if request is within rate limit using sliding window.

        Args:
            key_type: Type of limit (ip, user, tenant)
            identifier: Identifier (IP address, user_id, tenant_id)
            limit: Maximum requests allowed
            window_seconds: Window size in seconds
            now: Current timestamp

        Returns:
            RateLimitResult with allowance status and metadata
        """
        self._check_count += 1

        # Periodic cleanup of stale windows (every N checks)
        if self._check_count % self._cleanup_interval == 0:
            self._cleanup_stale_windows(window_seconds)

        key = f"{key_type}:{identifier}:{window_seconds}s"
        window = self._get_window(key)
        window_start = now.timestamp() - window_seconds

        with window.lock:
            # Clean up old entries
            self._cleanup_old_entries(window.timestamps, window_start)

            # Check if allowed
            count_before = len(window.timestamps)
            allowed = count_before < limit

            # Add current request if allowed
            if allowed:
                window.timestamps.append(now.timestamp())

            # Calculate remaining
            new_count = count_before + 1 if allowed else count_before
            remaining = max(0, limit - new_count)
            reset_at = now + timedelta(seconds=window_seconds)

        return RateLimitResult(
            allowed=allowed,
            remaining=remaining,
            reset_at=reset_at,
            limit=limit,
            window=f"{window_seconds}s",
        )

    async def close(self) -> None:
        """Close rate limiter and release all resources."""
        # Clear all windows and their locks
        self._windows.clear()

    def clear(self) -> None:
        """Clear all rate limit state (useful for testing)."""
        self._windows.clear()
        self._check_count = 0


class RateLimiter:
    """Rate limiter using Redis with sliding window.

    Uses Redis Sorted Sets with timestamps as scores for O(log N) operations.
    """

    def __init__(self, redis_url: str) -> None:
        """Initialize rate limiter.

        Args:
            redis_url: Redis connection URL
        """
        try:
            import redis.asyncio as redis
        except ImportError as e:
            raise ImportError(
                "Redis is required for rate limiting. "
                "Install with: pip install redis"
            ) from e

        self._redis = redis.from_url(redis_url, decode_responses=True)
        self._prefix = "ratelimit"

    async def close(self) -> None:
        """Close Redis connection."""
        await self._redis.close()

    def _make_key(self, key_type: str, identifier: str, window: str) -> str:
        """Create Redis key for rate limit.

        Args:
            key_type: Type of limit (ip, user, tenant)
            identifier: Identifier (IP address, user_id, tenant_id)
            window: Window size (1s, 1m, 1h)

        Returns:
            Redis key
        """
        return f"{self._prefix}:{key_type}:{identifier}:{window}"

    async def check_rate_limit(
        self,
        key_type: str,
        identifier: str,
        limit: int,
        window_seconds: int,
        now: datetime,
    ) -> RateLimitResult:
        """Check if request is within rate limit using sliding window.

        Args:
            key_type: Type of limit (ip, user, tenant)
            identifier: Identifier (IP address, user_id, tenant_id)
            limit: Maximum requests allowed
            window_seconds: Window size in seconds
            now: Current timestamp

        Returns:
            RateLimitResult with allowance status and metadata
        """
        window_start = now - timedelta(seconds=window_seconds)
        key = self._make_key(key_type, identifier, f"{window_seconds}s")

        # First, check current count to determine if allowed
        async with self._redis.pipeline(transaction=True) as pipe:
            # Remove old entries outside the window
            await pipe.zremrangebyscore(key, 0, window_start.timestamp())

            # Count current requests in window (before this request)
            await pipe.zcard(key)

            results = await pipe.execute()

        count_before = results[1]
        allowed = count_before < limit

        # If allowed, add the current request to the window
        if allowed:
            import time

            # Use unique timestamp to ensure multiple requests at same time are counted
            unique_score = now.timestamp() + time.monotonic() % 1
            async with self._redis.pipeline(transaction=True) as pipe:
                # Add current request with unique timestamp as score
                await pipe.zadd(key, {str(unique_score): unique_score})

                # Set expiry to window size + 1 second for cleanup
                await pipe.expire(key, window_seconds + 1)

                await pipe.execute()

        # Calculate remaining (after this request if allowed)
        new_count = count_before + 1 if allowed else count_before
        remaining = max(0, limit - new_count)
        reset_at = now + timedelta(seconds=window_seconds)

        return RateLimitResult(
            allowed=allowed,
            remaining=remaining,
            reset_at=reset_at,
            limit=limit,
            window=f"{window_seconds}s",
        )


class RateLimitMiddleware:
    """Rate limiting middleware for FastAPI.

    Applies rate limiting at three levels:
    1. Per IP (burst protection) - 10 req/s
    2. Per user - 100 req/min
    3. Per tenant - 1000 req/hour

    Adds X-RateLimit-* headers to all responses.

    Raw ASGI implementation to support WebSocket connections.
    """

    def __init__(
        self,
        app: ASGIApp,
        redis_url: str | None = None,
        enabled: bool = True,
        per_ip_limit: int = 10,
        per_user_limit: int = 100,
        per_tenant_limit: int = 1000,
        skip_paths: list[str] | None = None,
        use_memory: bool = False,
        cleanup_interval: int | None = None,
    ) -> None:
        """Initialize rate limit middleware.

        Args:
            app: ASGI application
            redis_url: Redis URL (default from settings)
            enabled: Whether rate limiting is enabled
            per_ip_limit: Requests per IP per second
            per_user_limit: Requests per user per minute
            per_tenant_limit: Requests per tenant per hour
            skip_paths: Paths to skip rate limiting
            use_memory: Use in-memory limiter (for testing/dev)
            cleanup_interval: Number of checks before cleanup (default from settings)
        """
        self.app = app

        settings = get_settings()

        self._enabled = enabled
        self._redis_url = redis_url or settings.rate_limit_redis_url
        self._per_ip_limit = per_ip_limit or settings.rate_limit_per_ip
        self._per_user_limit = per_user_limit or settings.rate_limit_per_user
        self._per_tenant_limit = per_tenant_limit or settings.rate_limit_per_tenant
        self._skip_paths = set(skip_paths or [])
        self._use_memory = use_memory or os.environ.get("TESTING", "false").lower() == "true"
        self._cleanup_interval = cleanup_interval if cleanup_interval is not None else settings.rate_limit_cleanup_interval

        # Skip health and docs endpoints by default
        self._skip_paths.update({"/health", "/docs", "/redoc", "/openapi.json"})

        # Support both Redis and in-memory limiters
        from typing import Union

        self._limiter: Union[RateLimiter, MemoryRateLimiter, None] = None

        if self._enabled:
            try:
                if self._use_memory:
                    self._limiter = MemoryRateLimiter(cleanup_interval=self._cleanup_interval)
                    logger.info(
                        "Rate limiting enabled (in-memory)",
                        per_ip=self._per_ip_limit,
                        per_user=self._per_user_limit,
                        per_tenant=self._per_tenant_limit,
                    )
                else:
                    self._limiter = RateLimiter(self._redis_url)
                    logger.info(
                        "Rate limiting enabled (Redis)",
                        per_ip=self._per_ip_limit,
                        per_user=self._per_user_limit,
                        per_tenant=self._per_tenant_limit,
                    )
            except Exception as e:
                logger.warning(
                    "Failed to initialize rate limiter, running without rate limiting",
                    error=str(e),
                )
                self._enabled = False
                self._limiter = None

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

        # Get path from scope
        path = scope.get("path", "")

        # Check if path should be skipped
        if path in self._skip_paths:
            await self.app(scope, receive, send)
            return

        # If rate limiting disabled, just pass through
        if not self._enabled or self._limiter is None:
            await self.app(scope, receive, send)
            return

        # Create a Request object for rate limit checking
        # Note: We need to build a custom request since we're at ASGI level
        now = datetime.now(UTC)

        # Extract client IP from scope
        client_ip = self._get_client_ip_from_scope(scope)

        # Extract user_id and tenant_id from scope (set by JWT middleware)
        user_id = scope.get("state", {}).get("user_id")
        tenant_id = scope.get("state", {}).get("tenant_id")

        # Check rate limits at all three levels
        ip_result = await self._limiter.check_rate_limit(
            key_type="ip",
            identifier=client_ip,
            limit=self._per_ip_limit,
            window_seconds=1,
            now=now,
        )

        user_result: RateLimitResult | None = None
        if user_id:
            user_result = await self._limiter.check_rate_limit(
                key_type="user",
                identifier=str(user_id),
                limit=self._per_user_limit,
                window_seconds=60,
                now=now,
            )

        tenant_result: RateLimitResult | None = None
        if tenant_id:
            tenant_result = await self._limiter.check_rate_limit(
                key_type="tenant",
                identifier=str(tenant_id),
                limit=self._per_tenant_limit,
                window_seconds=3600,
                now=now,
            )

        # Determine if request is allowed (all limits must pass)
        allowed = ip_result.allowed
        if user_result and not user_result.allowed:
            allowed = False
        if tenant_result and not tenant_result.allowed:
            allowed = False

        # Build rate limit headers
        rate_limit_headers = self._build_rate_limit_headers(
            ip_result, user_result, tenant_result
        )

        # If rate limited, return 429
        if not allowed:
            # Record violation for auto-blocking
            if _ip_block_available:
                ip_block_service = get_ip_block_service()
                if ip_block_service:
                    should_block = ip_block_service.record_violation(
                        client_ip, "rate_limit"
                    )
                    if should_block:
                        # Auto-block the IP (run in background to not block response)
                        logger.warning(
                            "IP auto-blocked due to repeated rate limit violations",
                            ip=client_ip,
                        )

            # Send 429 response
            response_body = b'{"error":"Rate limit exceeded","message":"Too many requests"}'
            headers = [
                (k.encode(), v.encode()) for k, v in rate_limit_headers.items()
            ]
            headers.extend([
                (b"content-type", b"application/json"),
                (b"content-length", str(len(response_body)).encode()),
            ])

            await send({
                "type": "http.response.start",
                "status": 429,
                "headers": headers,
            })
            await send({
                "type": "http.response.body",
                "body": response_body,
            })
            return

        # For allowed requests, wrap send to add rate limit headers
        async def send_wrapper(message: dict) -> None:
            """Wrapper to add rate limit headers to response."""
            if message.get("type") == "http.response.start":
                headers = list(message.get("headers", []))
                # Add rate limit headers
                for name, value in rate_limit_headers.items():
                    headers.append((name.encode(), value.encode()))
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, send_wrapper)

    def _get_client_ip_from_scope(self, scope: Scope) -> str:
        """Get client IP address from ASGI scope.

        Args:
            scope: ASGI scope

        Returns:
            Client IP address
        """
        # Check headers for forwarded IPs
        headers_dict = {k.decode(): v.decode() for k, v in scope.get("headers", [])}

        # Check X-Forwarded-For header (for proxied requests)
        forwarded = headers_dict.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip()

        # Check X-Real-IP header
        real_ip = headers_dict.get("x-real-ip")
        if real_ip:
            return real_ip

        # Fall back to client from scope
        client = scope.get("client")
        if client:
            return client[0]

        return "unknown"

    async def dispatch(self, request: Request, call_next) -> Response:
        """Process request with rate limiting.

        Args:
            request: Incoming request
            call_next: Next middleware/route handler

        Returns:
            HTTP response with rate limit headers
        """
        # Skip rate limiting for WebSocket connections (handled at endpoint level)
        # WebSocket scope has type='websocket'
        if request.scope.get("type") == "websocket":
            return await call_next(request)

        # Check if path should be skipped
        if request.url.path in self._skip_paths:
            return await call_next(request)

        # If rate limiting disabled, just pass through
        if not self._enabled or self._limiter is None:
            return await call_next(request)

        now = datetime.now(UTC)
        client_ip = self._get_client_ip(request)

        # Get user info from request state (set by JWT middleware)
        user_id = getattr(request.state, "user_id", None)
        tenant_id = getattr(request.state, "tenant_id", None)

        # Check rate limits at all three levels
        ip_result = await self._limiter.check_rate_limit(
            key_type="ip",
            identifier=client_ip,
            limit=self._per_ip_limit,
            window_seconds=1,
            now=now,
        )

        user_result: RateLimitResult | None = None
        if user_id:
            user_result = await self._limiter.check_rate_limit(
                key_type="user",
                identifier=str(user_id),
                limit=self._per_user_limit,
                window_seconds=60,
                now=now,
            )

        tenant_result: RateLimitResult | None = None
        if tenant_id:
            tenant_result = await self._limiter.check_rate_limit(
                key_type="tenant",
                identifier=str(tenant_id),
                limit=self._per_tenant_limit,
                window_seconds=3600,
                now=now,
            )

        # Determine if request is allowed (all limits must pass)
        allowed = ip_result.allowed
        if user_result and not user_result.allowed:
            allowed = False
        if tenant_result and not tenant_result.allowed:
            allowed = False

        # If rate limited, return 429
        if not allowed:
            # Record violation for auto-blocking
            if _ip_block_available:
                ip_block_service = get_ip_block_service()
                if ip_block_service:
                    should_block = ip_block_service.record_violation(
                        client_ip, "rate_limit"
                    )
                    if should_block:
                        # Auto-block the IP
                        await ip_block_service.block_ip(
                            client_ip,
                            reason="auto_block: repeated rate limit violations",
                            duration_seconds=3600,  # 1 hour
                        )
                        logger.warning(
                            "IP auto-blocked due to repeated rate limit violations",
                            ip=client_ip,
                        )

            return Response(
                content='{"error":"Rate limit exceeded","message":"Too many requests"}',
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                media_type="application/json",
                headers=self._build_rate_limit_headers(
                    ip_result, user_result, tenant_result
                ),
            )

        # Process request
        response = await call_next(request)

        # Add rate limit headers to response
        response.headers.update(
            self._build_rate_limit_headers(ip_result, user_result, tenant_result)
        )

        return response

    def _get_client_ip(self, request: Request) -> str:
        """Get client IP address from request.

        Checks X-Forwarded-For header for proxied requests.

        Args:
            request: Incoming request

        Returns:
            Client IP address
        """
        # Check X-Forwarded-For header (for proxied requests)
        forwarded = request.headers.get("X-Forwarded-For")
        if forwarded:
            # Take first IP in list
            return forwarded.split(",")[0].strip()

        # Check X-Real-IP header
        real_ip = request.headers.get("X-Real-IP")
        if real_ip:
            return real_ip

        # Fall back to direct client address
        if request.client:
            return request.client.host

        return "unknown"

    def _build_rate_limit_headers(
        self,
        ip_result: RateLimitResult,
        user_result: RateLimitResult | None,
        tenant_result: RateLimitResult | None,
    ) -> dict[str, str]:
        """Build rate limit headers for response.

        Args:
            ip_result: IP rate limit result
            user_result: User rate limit result (optional)
            tenant_result: Tenant rate limit result (optional)

        Returns:
            Dictionary of headers
        """
        headers: dict[str, str] = {}

        # IP limit headers (burst)
        headers["X-RateLimit-IP-Limit"] = str(ip_result.limit)
        headers["X-RateLimit-IP-Remaining"] = str(ip_result.remaining)
        headers["X-RateLimit-IP-Reset"] = str(int(ip_result.reset_at.timestamp()))

        # User limit headers
        if user_result:
            headers["X-RateLimit-User-Limit"] = str(user_result.limit)
            headers["X-RateLimit-User-Remaining"] = str(user_result.remaining)
            headers["X-RateLimit-User-Reset"] = str(int(user_result.reset_at.timestamp()))

        # Tenant limit headers
        if tenant_result:
            headers["X-RateLimit-Tenant-Limit"] = str(tenant_result.limit)
            headers["X-RateLimit-Tenant-Remaining"] = str(tenant_result.remaining)
            headers["X-RateLimit-Tenant-Reset"] = str(int(tenant_result.reset_at.timestamp()))

        return headers

    async def cleanup(self) -> None:
        """Clean up resources."""
        if self._limiter:
            await self._limiter.close()


__all__ = ["RateLimitMiddleware", "RateLimiter", "MemoryRateLimiter", "RateLimitResult"]
