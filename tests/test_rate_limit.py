"""Tests for rate limiting middleware."""

from collections.abc import Generator
from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from bff_service.main import create_app
from bff_service.api.dependencies import CurrentUser, get_current_user
from bff_service.api.middleware.rate_limit import MemoryRateLimiter, RateLimitResult


@pytest.fixture
def mock_user() -> CurrentUser:
    """Create mock authenticated user."""
    return CurrentUser(
        tenant_id=UUID("00000000-0000-0000-0000-000000000001"),
        user_id=UUID("00000000-0000-0000-0000-000000000002"),
        email="test@example.com",
        role="user",
    )


@pytest.fixture
def test_app() -> Generator:
    """Create test app without rate limiting."""
    import os
    os.environ["BFF_RATE_LIMIT_ENABLED"] = "false"
    app = create_app()
    yield app


@pytest.fixture
def memory_limiter() -> MemoryRateLimiter:
    """Create in-memory rate limiter for testing."""
    limiter = MemoryRateLimiter()
    yield limiter
    limiter.clear()


class TestMemoryRateLimiter:
    """Test MemoryRateLimiter class."""

    @pytest.mark.asyncio
    async def test_check_rate_limit_under_limit(self, memory_limiter):
        """Test rate limit check when under limit."""
        now = datetime.now(UTC)

        result = await memory_limiter.check_rate_limit(
            key_type="test",
            identifier="user1",
            limit=5,
            window_seconds=60,
            now=now,
        )

        assert result.allowed is True
        assert result.remaining == 4
        assert result.limit == 5
        assert result.window == "60s"

    @pytest.mark.asyncio
    async def test_check_rate_limit_at_limit(self, memory_limiter):
        """Test rate limit check when exactly at limit."""
        now = datetime.now(UTC)
        limit = 3

        # Make exactly limit requests
        for _ in range(limit):
            result = await memory_limiter.check_rate_limit(
                key_type="test",
                identifier="user2",
                limit=limit,
                window_seconds=60,
                now=now,
            )
            # All should be allowed until we hit the limit
            assert result.allowed is True or result.remaining == 0

        # Next request should be denied
        result = await memory_limiter.check_rate_limit(
            key_type="test",
            identifier="user2",
            limit=limit,
            window_seconds=60,
            now=now,
        )

        assert result.allowed is False
        assert result.remaining == 0

    @pytest.mark.asyncio
    async def test_check_rate_limit_sliding_window(self, memory_limiter):
        """Test that sliding window correctly expires old requests."""
        from datetime import timedelta

        now = datetime.now(UTC)
        limit = 2

        # Make limit requests
        for _ in range(limit):
            await memory_limiter.check_rate_limit(
                key_type="test",
                identifier="user3",
                limit=limit,
                window_seconds=1,
                now=now,
            )

        # At limit
        result = await memory_limiter.check_rate_limit(
            key_type="test",
            identifier="user3",
            limit=limit,
            window_seconds=1,
            now=now,
        )
        assert result.allowed is False

        # After window expires, should be allowed again
        later = now + timedelta(seconds=2)
        result = await memory_limiter.check_rate_limit(
            key_type="test",
            identifier="user3",
            limit=limit,
            window_seconds=1,
            now=later,
        )
        assert result.allowed is True

    @pytest.mark.asyncio
    async def test_different_identifiers_independent(self, memory_limiter):
        """Test that different identifiers have independent rate limits."""
        now = datetime.now(UTC)
        limit = 2

        # User A makes limit requests
        for _ in range(limit):
            result = await memory_limiter.check_rate_limit(
                key_type="test",
                identifier="user_a",
                limit=limit,
                window_seconds=60,
                now=now,
            )
            assert result.allowed is True

        # User A should be at limit
        result = await memory_limiter.check_rate_limit(
            key_type="test",
            identifier="user_a",
            limit=limit,
            window_seconds=60,
            now=now,
        )
        assert result.allowed is False

        # User B should still have full allowance
        result = await memory_limiter.check_rate_limit(
            key_type="test",
            identifier="user_b",
            limit=limit,
            window_seconds=60,
            now=now,
        )
        assert result.allowed is True
        assert result.remaining == 1

    @pytest.mark.asyncio
    async def test_clear(self, memory_limiter):
        """Test clearing rate limit state."""
        now = datetime.now(UTC)

        # Make some requests
        await memory_limiter.check_rate_limit(
            key_type="test",
            identifier="user4",
            limit=5,
            window_seconds=60,
            now=now,
        )

        # Clear state
        memory_limiter.clear()

        # Should start fresh
        result = await memory_limiter.check_rate_limit(
            key_type="test",
            identifier="user4",
            limit=5,
            window_seconds=60,
            now=now,
        )
        assert result.remaining == 4

    @pytest.mark.asyncio
    async def test_close(self, memory_limiter):
        """Test closing limiter connection."""
        # Should not raise
        await memory_limiter.close()


class TestRateLimitResult:
    """Test RateLimitResult dataclass."""

    def test_rate_limit_result_creation(self):
        """Test creating a RateLimitResult."""
        now = datetime.now(UTC)
        result = RateLimitResult(
            allowed=True,
            remaining=5,
            reset_at=now,
            limit=10,
            window="60s",
        )

        assert result.allowed is True
        assert result.remaining == 5
        assert result.reset_at == now
        assert result.limit == 10
        assert result.window == "60s"


class TestRateLimitIntegration:
    """Integration tests for rate limiting with app."""

    @pytest.mark.asyncio
    async def test_rate_limit_disabled(self, test_app):
        """Test that app works without rate limiting."""
        with patch(
            "bff_service.services.catalog_client.CatalogServiceClient.health_check",
            new=AsyncMock(return_value={"status": "healthy"}),
        ):
            with TestClient(test_app) as client:
                response = client.get("/api/v1/catalog/health")

                # Should succeed
                assert response.status_code in (200, 401)
                # No rate limit headers when disabled
                assert "X-RateLimit-IP-Limit" not in response.headers
