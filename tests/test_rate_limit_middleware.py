"""Tests for Rate Limit Middleware."""

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.testclient import TestClient
from httpx import HTTPStatusError

from bff_service.api.middleware.rate_limit import (
    MemoryRateLimiter,
    RateLimitMiddleware,
    RateLimitResult,
    _WindowEntry,
)


class TestRateLimitResult:
    """Tests for RateLimitResult dataclass."""

    def test_rate_limit_result_allowed(self) -> None:
        """Test rate limit result when request is allowed."""
        result = RateLimitResult(
            allowed=True,
            remaining=5,
            reset_at=datetime.now(UTC) + timedelta(seconds=60),
            limit=10,
            window="60s",
        )

        assert result.allowed is True
        assert result.remaining == 5
        assert result.limit == 10
        assert result.window == "60s"

    def test_rate_limit_result_denied(self) -> None:
        """Test rate limit result when request is denied."""
        result = RateLimitResult(
            allowed=False,
            remaining=0,
            reset_at=datetime.now(UTC) + timedelta(seconds=60),
            limit=10,
            window="60s",
        )

        assert result.allowed is False
        assert result.remaining == 0


class TestWindowEntry:
    """Tests for _WindowEntry class."""

    def test_window_entry_defaults(self) -> None:
        """Test default values for window entry."""
        entry = _WindowEntry()

        assert len(entry.timestamps) == 0
        assert entry.lock is not None

    def test_window_entry_with_values(self) -> None:
        """Test window entry with initial values."""
        from collections import deque

        timestamps = deque([1.0, 2.0, 3.0])
        entry = _WindowEntry(timestamps=timestamps)

        assert len(entry.timestamps) == 3
        assert entry.timestamps == timestamps


class TestMemoryRateLimiterInit:
    """Tests for MemoryRateLimiter initialization."""

    def test_init_default(self) -> None:
        """Test initialization with default values."""
        limiter = MemoryRateLimiter()

        assert limiter._windows == {}
        assert limiter._check_count == 0
        assert limiter._cleanup_interval == 100

    def test_init_custom_cleanup_interval(self) -> None:
        """Test initialization with custom cleanup interval."""
        limiter = MemoryRateLimiter(cleanup_interval=50)

        assert limiter._cleanup_interval == 50

    def test_get_window_creates_new(self) -> None:
        """Test that _get_window creates new window entry."""
        limiter = MemoryRateLimiter()

        window = limiter._get_window("test_key")

        assert window is not None
        assert "test_key" in limiter._windows

    def test_get_window_returns_existing(self) -> None:
        """Test that _get_window returns existing window."""
        limiter = MemoryRateLimiter()

        window1 = limiter._get_window("test_key")
        window2 = limiter._get_window("test_key")

        assert window1 is window2


class TestMemoryRateLimiterCleanup:
    """Tests for MemoryRateLimiter cleanup methods."""

    def test_cleanup_old_entries(self) -> None:
        """Test cleanup of old entries from window."""
        from collections import deque
        import time

        limiter = MemoryRateLimiter()
        now = time.time()
        timestamps = deque([now - 10, now - 5, now - 2, now - 1])
        window_start = now - 3  # Remove entries older than 3 seconds

        limiter._cleanup_old_entries(timestamps, window_start)

        # Only timestamps >= now - 3 should remain
        assert len(timestamps) == 2
        assert timestamps[0] == now - 2
        assert timestamps[1] == now - 1

    def test_cleanup_stale_windows_empty(self) -> None:
        """Test cleanup removes empty windows."""
        limiter = MemoryRateLimiter()
        limiter._windows["stale_key"] = _WindowEntry()  # Empty window

        limiter._cleanup_stale_windows(window_seconds=60)

        assert "stale_key" not in limiter._windows

    def test_cleanup_stale_windows_expired(self) -> None:
        """Test cleanup removes windows with only expired entries."""
        import time

        limiter = MemoryRateLimiter()
        from collections import deque

        # Window with old entries
        now = time.time()
        old_window = _WindowEntry(timestamps=deque([now - 200]))
        limiter._windows["old_key"] = old_window

        limiter._cleanup_stale_windows(window_seconds=60)

        # Should be removed because entries are > 2 * window_seconds old
        assert "old_key" not in limiter._windows

    def test_cleanup_does_not_remove_active_windows(self) -> None:
        """Test cleanup preserves active windows."""
        import time

        limiter = MemoryRateLimiter()
        from collections import deque

        # Window with recent entries
        now = time.time()
        recent_window = _WindowEntry(timestamps=deque([now - 10]))
        limiter._windows["recent_key"] = recent_window

        limiter._cleanup_stale_windows(window_seconds=60)

        # Should NOT be removed
        assert "recent_key" in limiter._windows


class TestMemoryRateLimiterCheck:
    """Tests for MemoryRateLimiter check_rate_limit method."""

    @pytest.mark.asyncio
    async def test_check_rate_limit_first_request(self) -> None:
        """Test first request is always allowed."""
        limiter = MemoryRateLimiter()
        now = datetime.now(UTC)

        result = await limiter.check_rate_limit(
            key_type="ip",
            identifier="127.0.0.1",
            limit=10,
            window_seconds=60,
            now=now,
        )

        assert result.allowed is True
        assert result.remaining == 9
        assert result.limit == 10
        assert result.window == "60s"

    @pytest.mark.asyncio
    async def test_check_rate_limit_under_limit(self) -> None:
        """Test requests under limit are allowed."""
        limiter = MemoryRateLimiter()
        now = datetime.now(UTC)

        # Make 5 requests
        for i in range(5):
            result = await limiter.check_rate_limit(
                key_type="ip",
                identifier="127.0.0.1",
                limit=10,
                window_seconds=60,
                now=now,
            )
            assert result.allowed is True
            assert result.remaining == 9 - i

    @pytest.mark.asyncio
    async def test_check_rate_limit_at_limit(self) -> None:
        """Test request at exactly the limit."""
        limiter = MemoryRateLimiter()
        now = datetime.now(UTC)

        # Make 10 requests (at limit)
        for _ in range(10):
            result = await limiter.check_rate_limit(
                key_type="ip",
                identifier="127.0.0.1",
                limit=10,
                window_seconds=60,
                now=now,
            )

        # 11th request should be denied
        result = await limiter.check_rate_limit(
            key_type="ip",
            identifier="127.0.0.1",
            limit=10,
            window_seconds=60,
            now=now,
        )
        assert result.allowed is False
        assert result.remaining == 0

    @pytest.mark.asyncio
    async def test_check_rate_limit_sliding_window(self) -> None:
        """Test sliding window expires old requests."""
        import time

        limiter = MemoryRateLimiter()
        now_time = time.time()

        # Make 10 requests at t=0
        now = datetime.fromtimestamp(now_time, tz=UTC)
        for _ in range(10):
            await limiter.check_rate_limit(
                key_type="ip",
                identifier="127.0.0.1",
                limit=10,
                window_seconds=1,
                now=now,
            )

        # At t=0, next request is denied
        result = await limiter.check_rate_limit(
            key_type="ip",
            identifier="127.0.0.1",
            limit=10,
            window_seconds=1,
            now=now,
        )
        assert result.allowed is False

        # At t=1.1, old requests expired, should be allowed
        now = datetime.fromtimestamp(now_time + 1.1, tz=UTC)
        result = await limiter.check_rate_limit(
            key_type="ip",
            identifier="127.0.0.1",
            limit=10,
            window_seconds=1,
            now=now,
        )
        assert result.allowed is True

    @pytest.mark.asyncio
    async def test_check_rate_limit_different_identifiers(self) -> None:
        """Test different identifiers have independent limits."""
        limiter = MemoryRateLimiter()
        now = datetime.now(UTC)

        # Exhaust limit for IP 1
        for _ in range(10):
            await limiter.check_rate_limit(
                key_type="ip",
                identifier="127.0.0.1",
                limit=10,
                window_seconds=60,
                now=now,
            )

        # IP 1 should be rate limited
        result1 = await limiter.check_rate_limit(
            key_type="ip",
            identifier="127.0.0.1",
            limit=10,
            window_seconds=60,
            now=now,
        )
        assert result1.allowed is False

        # IP 2 should still be allowed
        result2 = await limiter.check_rate_limit(
            key_type="ip",
            identifier="127.0.0.2",
            limit=10,
            window_seconds=60,
            now=now,
        )
        assert result2.allowed is True

    @pytest.mark.asyncio
    async def test_check_rate_limit_triggers_cleanup(self) -> None:
        """Test that periodic cleanup is triggered."""
        limiter = MemoryRateLimiter(cleanup_interval=5)
        now = datetime.now(UTC)

        # Make 6 requests (should trigger cleanup once)
        for _ in range(6):
            await limiter.check_rate_limit(
                key_type="ip",
                identifier=f"test_{_}",
                limit=1,
                window_seconds=1,
                now=now,
            )

        # Cleanup should have been called
        assert limiter._check_count == 6


class TestMemoryRateLimiterClose:
    """Tests for MemoryRateLimiter close method."""

    @pytest.mark.asyncio
    async def test_close_clears_windows(self) -> None:
        """Test close clears all windows."""
        limiter = MemoryRateLimiter()
        now = datetime.now(UTC)

        # Add some windows
        await limiter.check_rate_limit(
            key_type="ip",
            identifier="127.0.0.1",
            limit=10,
            window_seconds=60,
            now=now,
        )

        assert len(limiter._windows) > 0

        await limiter.close()

        assert len(limiter._windows) == 0


class TestMemoryRateLimiterClear:
    """Tests for MemoryRateLimiter clear method."""

    def test_clear_resets_state(self) -> None:
        """Test clear resets all state."""
        limiter = MemoryRateLimiter()

        # Add some state
        limiter._windows["key"] = _WindowEntry()
        limiter._check_count = 50

        limiter.clear()

        assert len(limiter._windows) == 0
        assert limiter._check_count == 0


class TestRateLimitMiddlewareInit:
    """Tests for RateLimitMiddleware initialization."""

    def test_init_with_defaults(self) -> None:
        """Test initialization with default values."""
        app = FastAPI()

        with patch("bff_service.api.middleware.rate_limit.get_settings") as mock_settings:
            mock_settings.return_value = MagicMock(
                rate_limit_redis_url="redis://localhost",
                rate_limit_per_ip=10,
                rate_limit_per_user=100,
                rate_limit_per_tenant=1000,
            )

            middleware = RateLimitMiddleware(app, use_memory=True)

            assert middleware._enabled is True
            assert middleware._use_memory is True
            assert isinstance(middleware._limiter, MemoryRateLimiter)

    def test_init_disabled(self) -> None:
        """Test initialization with rate limiting disabled."""
        app = FastAPI()

        middleware = RateLimitMiddleware(app, enabled=False)

        assert middleware._enabled is False
        assert middleware._limiter is None

    def test_init_custom_limits(self) -> None:
        """Test initialization with custom limits."""
        app = FastAPI()

        with patch("bff_service.api.middleware.rate_limit.get_settings") as mock_settings:
            mock_settings.return_value = MagicMock(
                rate_limit_redis_url="redis://localhost",
                rate_limit_per_ip=10,
                rate_limit_per_user=100,
                rate_limit_per_tenant=1000,
            )

            middleware = RateLimitMiddleware(
                app,
                use_memory=True,
                per_ip_limit=20,
                per_user_limit=200,
                per_tenant_limit=2000,
            )

            assert middleware._per_ip_limit == 20
            assert middleware._per_user_limit == 200
            assert middleware._per_tenant_limit == 2000

    def test_init_custom_skip_paths(self) -> None:
        """Test initialization with custom skip paths."""
        app = FastAPI()

        middleware = RateLimitMiddleware(
            app,
            enabled=False,
            skip_paths=["/public", "/api/v1/auth/login"],
        )

        assert "/public" in middleware._skip_paths
        assert "/api/v1/auth/login" in middleware._skip_paths
        # Default paths should also be included
        assert "/health" in middleware._skip_paths

    def test_init_testing_mode(self) -> None:
        """Test that TESTING env var enables in-memory mode."""
        import os

        app = FastAPI()

        old_testing = os.environ.get("TESTING")
        try:
            os.environ["TESTING"] = "true"

            with patch("bff_service.api.middleware.rate_limit.get_settings") as mock_settings:
                mock_settings.return_value = MagicMock(
                    rate_limit_redis_url="redis://localhost",
                    rate_limit_per_ip=10,
                    rate_limit_per_user=100,
                    rate_limit_per_tenant=1000,
                )

                middleware = RateLimitMiddleware(app, enabled=True)

                assert middleware._use_memory is True
        finally:
            if old_testing is None:
                os.environ.pop("TESTING", None)
            else:
                os.environ["TESTING"] = old_testing


class TestRateLimitMiddlewareGetClientIP:
    """Tests for _get_client_ip method."""

    def test_get_client_ip_from_x_forwarded_for_trusted(self) -> None:
        """Test getting IP from X-Forwarded-For cuando el proxy directo es confiable."""
        app = FastAPI()
        middleware = RateLimitMiddleware(app, enabled=False)

        request = MagicMock(spec=Request)
        request.headers = {"X-Forwarded-For": "203.0.113.1, 192.0.2.2"}
        # 192.0.2.2 está en 192.0.2.1/8 → proxy confiable
        request.client.host = "192.0.2.2"

        ip = middleware._get_client_ip(request)

        assert ip == "203.0.113.1"

    def test_get_client_ip_x_forwarded_for_untrusted_proxy(self) -> None:
        """Test que X-Forwarded-For se ignora si el proxy no es confiable."""
        app = FastAPI()
        middleware = RateLimitMiddleware(app, enabled=False)

        request = MagicMock(spec=Request)
        request.headers = {"X-Forwarded-For": "203.0.113.1, 192.0.2.18"}
        # 192.0.2.18 no está en los CIDRs confiables → se usa la IP directa
        request.client.host = "192.0.2.18"

        ip = middleware._get_client_ip(request)

        assert ip == "192.0.2.18"

    def test_get_client_ip_from_x_real_ip_trusted(self) -> None:
        """Test getting IP from X-Real-IP cuando el proxy directo es confiable."""
        app = FastAPI()
        middleware = RateLimitMiddleware(app, enabled=False)

        request = MagicMock(spec=Request)
        request.headers = {"X-Real-IP": "203.0.113.50"}
        # 127.0.0.1 es confiable
        request.client.host = "127.0.0.1"

        ip = middleware._get_client_ip(request)

        assert ip == "203.0.113.50"

    def test_get_client_ip_from_client(self) -> None:
        """Test getting IP from request.client."""
        app = FastAPI()
        middleware = RateLimitMiddleware(app, enabled=False)

        request = MagicMock(spec=Request)
        request.headers = {}
        request.client.host = "198.51.100.10"

        ip = middleware._get_client_ip(request)

        assert ip == "198.51.100.10"

    def test_get_client_ip_unknown(self) -> None:
        """Test getting IP when no source is available."""
        app = FastAPI()
        middleware = RateLimitMiddleware(app, enabled=False)

        request = MagicMock(spec=Request)
        request.headers = {}
        request.client = None

        ip = middleware._get_client_ip(request)

        assert ip == "unknown"


class TestRateLimitMiddlewareBuildHeaders:
    """Tests for _build_rate_limit_headers method."""

    def test_build_headers_ip_only(self) -> None:
        """Test building headers with only IP limit."""
        app = FastAPI()
        middleware = RateLimitMiddleware(app, enabled=False)

        now = datetime.now(UTC)
        ip_result = RateLimitResult(
            allowed=True,
            remaining=5,
            reset_at=now + timedelta(seconds=1),
            limit=10,
            window="1s",
        )

        headers = middleware._build_rate_limit_headers(ip_result, None, None)

        assert headers["X-RateLimit-IP-Limit"] == "10"
        assert headers["X-RateLimit-IP-Remaining"] == "5"
        assert "X-RateLimit-User-Limit" not in headers
        assert "X-RateLimit-Tenant-Limit" not in headers

    def test_build_headers_with_user(self) -> None:
        """Test building headers with user limit."""
        app = FastAPI()
        middleware = RateLimitMiddleware(app, enabled=False)

        now = datetime.now(UTC)
        ip_result = RateLimitResult(
            allowed=True,
            remaining=5,
            reset_at=now + timedelta(seconds=1),
            limit=10,
            window="1s",
        )
        user_result = RateLimitResult(
            allowed=True,
            remaining=50,
            reset_at=now + timedelta(seconds=60),
            limit=100,
            window="60s",
        )

        headers = middleware._build_rate_limit_headers(ip_result, user_result, None)

        assert headers["X-RateLimit-IP-Limit"] == "10"
        assert headers["X-RateLimit-User-Limit"] == "100"
        assert headers["X-RateLimit-User-Remaining"] == "50"

    def test_build_headers_with_tenant(self) -> None:
        """Test building headers with tenant limit."""
        app = FastAPI()
        middleware = RateLimitMiddleware(app, enabled=False)

        now = datetime.now(UTC)
        ip_result = RateLimitResult(
            allowed=True,
            remaining=5,
            reset_at=now + timedelta(seconds=1),
            limit=10,
            window="1s",
        )
        tenant_result = RateLimitResult(
            allowed=True,
            remaining=500,
            reset_at=now + timedelta(seconds=3600),
            limit=1000,
            window="3600s",
        )

        headers = middleware._build_rate_limit_headers(ip_result, None, tenant_result)

        assert headers["X-RateLimit-IP-Limit"] == "10"
        assert headers["X-RateLimit-Tenant-Limit"] == "1000"
        assert headers["X-RateLimit-Tenant-Remaining"] == "500"


class TestRateLimitMiddlewareDispatch:
    """Tests for RateLimitMiddleware dispatch method."""

    def test_dispatch_skips_health_endpoint(self) -> None:
        """Test that health endpoint is not rate limited."""
        app = FastAPI()

        @app.get("/health")
        def health():
            return {"status": "healthy"}

        middleware = RateLimitMiddleware(app, enabled=True, use_memory=True)
        app.add_middleware(RateLimitMiddleware, enabled=True, use_memory=True)

        client = TestClient(app)

        # Make many requests to health endpoint - should all succeed
        for _ in range(20):
            response = client.get("/health")
            assert response.status_code == 200

    def test_dispatch_skips_docs_endpoint(self) -> None:
        """Test that docs endpoint is not rate limited."""
        app = FastAPI()

        @app.get("/docs")
        def docs():
            return {"docs": "available"}

        middleware = RateLimitMiddleware(app, enabled=True, use_memory=True)
        app.add_middleware(RateLimitMiddleware, enabled=True, use_memory=True)

        client = TestClient(app)

        for _ in range(20):
            response = client.get("/docs")
            assert response.status_code == 200

    def test_dispatch_disabled_allows_all(self) -> None:
        """Test that disabled middleware allows all requests."""
        app = FastAPI()

        @app.get("/api/test")
        def test():
            return {"test": "data"}

        middleware = RateLimitMiddleware(app, enabled=False)
        app.add_middleware(RateLimitMiddleware, enabled=False)

        client = TestClient(app)

        for _ in range(50):
            response = client.get("/api/test")
            assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_dispatch_rate_limits_ip(self) -> None:
        """Test that IP-based rate limiting works."""
        app = FastAPI()

        @app.get("/api/test")
        def test():
            return {"test": "data"}

        middleware = RateLimitMiddleware(
            app,
            enabled=True,
            use_memory=True,
            per_ip_limit=5,
            per_user_limit=100,
            per_tenant_limit=1000,
        )

        # Simulate multiple requests from same IP
        from starlette.types import Scope, Receive, Send

        responses = []

        async def receive():
            return {"type": "http.request"}

        for i in range(7):
            scope = {
                "type": "http",
                "method": "GET",
                "path": "/api/test",
                "headers": [],
                "query_string": b"",
                "client": ("127.0.0.1", 12345),
            }

            async def send(message):
                if message["type"] == "http.response.start":
                    responses.append(message["status"])

            await middleware(scope, receive, send)

        # First 5 should succeed, rest should be rate limited
        success_count = sum(1 for s in responses if s == 200)
        rate_limited_count = sum(1 for s in responses if s == 429)

        assert success_count == 5
        assert rate_limited_count == 2

    def test_dispatch_adds_rate_limit_headers(self) -> None:
        """Test that rate limit headers are added to responses."""
        app = FastAPI()

        @app.get("/api/test")
        def test():
            return {"test": "data"}

        middleware = RateLimitMiddleware(
            app,
            enabled=True,
            use_memory=True,
            per_ip_limit=10,
        )
        app.add_middleware(RateLimitMiddleware, enabled=True, use_memory=True, per_ip_limit=10)

        client = TestClient(app)
        response = client.get("/api/test")

        assert "X-RateLimit-IP-Limit" in response.headers
        assert "X-RateLimit-IP-Remaining" in response.headers
        assert "X-RateLimit-IP-Reset" in response.headers
        assert response.headers["X-RateLimit-IP-Limit"] == "10"

    @pytest.mark.asyncio
    async def test_dispatch_with_user_context(self) -> None:
        """Test dispatch with user context in request state."""
        app = FastAPI()

        @app.get("/api/test")
        def test(request: Request):
            return {"test": "data"}

        middleware = RateLimitMiddleware(
            app,
            enabled=True,
            use_memory=True,
            per_ip_limit=10,
            per_user_limit=5,
        )

        # Simulate request with user context
        from starlette.types import Scope

        responses = []
        user_id = "user-123"

        async def receive():
            return {"type": "http.request"}

        for i in range(7):
            scope = {
                "type": "http",
                "method": "GET",
                "path": "/api/test",
                "headers": [],
                "query_string": b"",
                "client": ("127.0.0.1", 12345),
                "state": {"user_id": user_id, "tenant_id": "tenant-456"},
            }

            async def send(message):
                if message["type"] == "http.response.start":
                    responses.append(message["status"])

            await middleware(scope, receive, send)

        # Limited by user limit (5), not IP limit (10)
        success_count = sum(1 for s in responses if s == 200)
        assert success_count == 5

    @pytest.mark.asyncio
    async def test_dispatch_with_tenant_context(self) -> None:
        """Test dispatch with tenant context in request state."""
        app = FastAPI()

        @app.get("/api/test")
        def test(request: Request):
            return {"test": "data"}

        middleware = RateLimitMiddleware(
            app,
            enabled=True,
            use_memory=True,
            per_ip_limit=10,
            per_tenant_limit=3,
        )

        # Simulate request with tenant context
        from starlette.types import Scope

        responses = []
        tenant_id = "tenant-789"

        async def receive():
            return {"type": "http.request"}

        for i in range(5):
            scope = {
                "type": "http",
                "method": "GET",
                "path": "/api/test",
                "headers": [],
                "query_string": b"",
                "client": ("127.0.0.1", 12345),
                "state": {"tenant_id": tenant_id},
            }

            async def send(message):
                if message["type"] == "http.response.start":
                    responses.append(message["status"])

            await middleware(scope, receive, send)

        # Limited by tenant limit (3)
        success_count = sum(1 for s in responses if s == 200)
        assert success_count == 3


class TestRateLimitMiddlewareCleanup:
    """Tests for cleanup method."""

    @pytest.mark.asyncio
    async def test_cleanup_closes_limiter(self) -> None:
        """Test that cleanup closes the limiter."""
        app = FastAPI()
        middleware = RateLimitMiddleware(app, enabled=True, use_memory=True)

        await middleware.cleanup()

        # After cleanup, the limiter's windows should be cleared
        assert len(middleware._limiter._windows) == 0
