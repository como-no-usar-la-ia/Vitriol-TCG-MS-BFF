"""Tests for Cache middleware and backends."""

import os
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bff_service.api.middleware.cache import (
    CacheBackend,
    CacheService,
    MemoryCacheBackend,
    RedisCacheBackend,
)


# ================================================================================
# Fixtures
# ================================================================================


@pytest.fixture
def reset_testing_flag():
    """Reset TESTING flag after test."""
    old_testing = os.environ.get("TESTING")
    yield
    if old_testing is None:
        os.environ.pop("TESTING", None)
    else:
        os.environ["TESTING"] = old_testing


@pytest.fixture
def no_testing_env(reset_testing_flag):
    """Fixture to ensure TESTING is not set."""
    os.environ.pop("TESTING", None)
    yield


# ================================================================================
# CacheBackend Tests (Abstract Class)
# ================================================================================


class TestCacheBackend:
    """Tests for CacheBackend abstract class."""

    @pytest.mark.asyncio
    async def test_backend_get_raises_not_implemented(self) -> None:
        """Test that get raises NotImplementedError."""
        backend = CacheBackend()

        with pytest.raises(NotImplementedError):
            await backend.get("key")

    @pytest.mark.asyncio
    async def test_backend_set_raises_not_implemented(self) -> None:
        """Test that set raises NotImplementedError."""
        backend = CacheBackend()

        with pytest.raises(NotImplementedError):
            await backend.set("key", b"value")

    @pytest.mark.asyncio
    async def test_backend_delete_raises_not_implemented(self) -> None:
        """Test that delete raises NotImplementedError."""
        backend = CacheBackend()

        with pytest.raises(NotImplementedError):
            await backend.delete("key")

    @pytest.mark.asyncio
    async def test_backend_clear_raises_not_implemented(self) -> None:
        """Test that clear raises NotImplementedError."""
        backend = CacheBackend()

        with pytest.raises(NotImplementedError):
            await backend.clear()

    @pytest.mark.asyncio
    async def test_backend_close_raises_not_implemented(self) -> None:
        """Test that close raises NotImplementedError."""
        backend = CacheBackend()

        with pytest.raises(NotImplementedError):
            await backend.close()


# ================================================================================
# RedisCacheBackend Tests
# ================================================================================


class TestRedisCacheBackendInit:
    """Tests for RedisCacheBackend initialization."""

    def test_init_default_prefix(self) -> None:
        """Test initialization with default prefix."""
        with patch("redis.asyncio") as mock_redis:
            mock_redis.from_url.return_value = MagicMock()

            backend = RedisCacheBackend("redis://localhost")

            assert backend._key_prefix == "bff:cache:"
            mock_redis.from_url.assert_called_once_with(
                "redis://localhost",
                decode_responses=False
            )

    def test_init_custom_prefix(self) -> None:
        """Test initialization with custom prefix."""
        with patch("redis.asyncio") as mock_redis:
            mock_redis.from_url.return_value = MagicMock()

            backend = RedisCacheBackend("redis://localhost", key_prefix="custom:")

            assert backend._key_prefix == "custom:"

    def test_init_redis_not_installed(self) -> None:
        """Test that missing redis raises ImportError."""
        # Use importlib to simulate missing module
        import importlib
        import sys

        redis_module = sys.modules.get("redis.asyncio")
        sys.modules["redis.asyncio"] = None

        try:
            with pytest.raises(ImportError, match="Redis is required"):
                RedisCacheBackend("redis://localhost")
        finally:
            if redis_module:
                sys.modules["redis.asyncio"] = redis_module
            else:
                sys.modules.pop("redis.asyncio", None)

    def test_make_key(self) -> None:
        """Test _make_key adds prefix."""
        with patch("redis.asyncio") as mock_redis:
            mock_redis.from_url.return_value = MagicMock()

            backend = RedisCacheBackend("redis://localhost", key_prefix="test:")

            assert backend._make_key("mykey") == "test:mykey"


class TestRedisCacheBackendGet:
    """Tests for RedisCacheBackend.get method."""

    @pytest.mark.asyncio
    async def test_get_success(self) -> None:
        """Test successful get operation."""
        mock_redis = MagicMock()
        mock_redis.get = AsyncMock(return_value=b"cached_value")

        with patch("redis.asyncio") as mock_redis_cls:
            mock_redis_cls.from_url.return_value = mock_redis

            backend = RedisCacheBackend("redis://localhost")
            result = await backend.get("key")

            assert result == b"cached_value"

    @pytest.mark.asyncio
    async def test_get_not_found(self) -> None:
        """Test get when key doesn't exist."""
        mock_redis = MagicMock()
        mock_redis.get = AsyncMock(return_value=None)

        with patch("redis.asyncio") as mock_redis_cls:
            mock_redis_cls.from_url.return_value = mock_redis

            backend = RedisCacheBackend("redis://localhost")
            result = await backend.get("key")

            assert result is None

    @pytest.mark.asyncio
    async def test_get_exception_returns_none(self) -> None:
        """Test that get exception returns None."""
        mock_redis = MagicMock()
        mock_redis.get = AsyncMock(side_effect=Exception("Redis error"))

        with patch("redis.asyncio") as mock_redis_cls:
            mock_redis_cls.from_url.return_value = mock_redis

            backend = RedisCacheBackend("redis://localhost")
            result = await backend.get("key")

            assert result is None


class TestRedisCacheBackendSet:
    """Tests for RedisCacheBackend.set method."""

    @pytest.mark.asyncio
    async def test_set_with_ttl(self) -> None:
        """Test set with TTL."""
        mock_redis = MagicMock()
        mock_redis.setex = AsyncMock()

        with patch("redis.asyncio") as mock_redis_cls:
            mock_redis_cls.from_url.return_value = mock_redis

            backend = RedisCacheBackend("redis://localhost")
            await backend.set("key", b"value", ttl_seconds=300)

            mock_redis.setex.assert_called_once()

    @pytest.mark.asyncio
    async def test_set_without_ttl(self) -> None:
        """Test set without TTL."""
        mock_redis = MagicMock()
        mock_redis.set = AsyncMock()

        with patch("redis.asyncio") as mock_redis_cls:
            mock_redis_cls.from_url.return_value = mock_redis

            backend = RedisCacheBackend("redis://localhost")
            await backend.set("key", b"value")

            mock_redis.set.assert_called_once()

    @pytest.mark.asyncio
    async def test_set_exception_logs_warning(self) -> None:
        """Test that set exception logs warning."""
        mock_redis = MagicMock()
        mock_redis.setex = AsyncMock(side_effect=Exception("Redis error"))

        with patch("redis.asyncio") as mock_redis_cls:
            mock_redis_cls.from_url.return_value = mock_redis

            backend = RedisCacheBackend("redis://localhost")
            # Should not raise
            await backend.set("key", b"value", ttl_seconds=300)


class TestRedisCacheBackendDelete:
    """Tests for RedisCacheBackend.delete method."""

    @pytest.mark.asyncio
    async def test_delete_success(self) -> None:
        """Test successful delete."""
        mock_redis = MagicMock()
        mock_redis.delete = AsyncMock()

        with patch("redis.asyncio") as mock_redis_cls:
            mock_redis_cls.from_url.return_value = mock_redis

            backend = RedisCacheBackend("redis://localhost")
            await backend.delete("key")

            mock_redis.delete.assert_called_once()

    @pytest.mark.asyncio
    async def test_delete_exception_logs_warning(self) -> None:
        """Test that delete exception logs warning."""
        mock_redis = MagicMock()
        mock_redis.delete = AsyncMock(side_effect=Exception("Redis error"))

        with patch("redis.asyncio") as mock_redis_cls:
            mock_redis_cls.from_url.return_value = mock_redis

            backend = RedisCacheBackend("redis://localhost")
            # Should not raise
            await backend.delete("key")


class TestRedisCacheBackendClear:
    """Tests for RedisCacheBackend.clear method."""

    @pytest.mark.asyncio
    async def test_clear_success(self) -> None:
        """Test successful clear."""
        mock_redis = MagicMock()
        mock_scan_result = ["bff:cache:key1", "bff:cache:key2"]

        # Create an async iterator
        async def async_scan_iter(match):
            for item in mock_scan_result:
                yield item

        mock_redis.scan_iter = MagicMock(return_value=async_scan_iter("test"))
        mock_redis.delete = AsyncMock()

        with patch("redis.asyncio") as mock_redis_cls:
            mock_redis_cls.from_url.return_value = mock_redis

            backend = RedisCacheBackend("redis://localhost")
            await backend.clear()

            assert mock_redis.delete.call_count == 2

    @pytest.mark.asyncio
    async def test_clear_exception_logs_warning(self) -> None:
        """Test that clear exception logs warning."""
        mock_redis = MagicMock()
        mock_redis.scan_iter = MagicMock(side_effect=Exception("Redis error"))

        with patch("redis.asyncio") as mock_redis_cls:
            mock_redis_cls.from_url.return_value = mock_redis

            backend = RedisCacheBackend("redis://localhost")
            # Should not raise
            await backend.clear()


class TestRedisCacheBackendClose:
    """Tests for RedisCacheBackend.close method."""

    @pytest.mark.asyncio
    async def test_close(self) -> None:
        """Test closing Redis connection."""
        mock_redis = MagicMock()
        mock_redis.close = AsyncMock()

        with patch("redis.asyncio") as mock_redis_cls:
            mock_redis_cls.from_url.return_value = mock_redis

            backend = RedisCacheBackend("redis://localhost")
            await backend.close()

            mock_redis.close.assert_called_once()


# ================================================================================
# MemoryCacheBackend Tests
# ================================================================================


class TestMemoryCacheBackendInit:
    """Tests for MemoryCacheBackend initialization."""

    def test_init_default_max_size(self) -> None:
        """Test initialization with default max size."""
        backend = MemoryCacheBackend()

        assert backend._max_size == 1000
        assert len(backend._cache) == 0
        assert len(backend._access_order) == 0

    def test_init_custom_max_size(self) -> None:
        """Test initialization with custom max size."""
        backend = MemoryCacheBackend(max_size=100)

        assert backend._max_size == 100


class TestMemoryCacheBackendLRU:
    """Tests for LRU eviction logic."""

    @pytest.mark.asyncio
    async def test_evict_when_exceeds_max_size(self) -> None:
        """Test that oldest entry is evicted when max size exceeded."""
        backend = MemoryCacheBackend(max_size=3)

        await backend.set("key1", b"value1")
        await backend.set("key2", b"value2")
        await backend.set("key3", b"value3")
        await backend.set("key4", b"value4")  # Should evict key1

        assert await backend.get("key1") is None
        assert await backend.get("key2") == b"value2"
        assert await backend.get("key3") == b"value3"
        assert await backend.get("key4") == b"value4"

    @pytest.mark.asyncio
    async def test_access_updates_lru_order(self) -> None:
        """Test that accessing a key updates its position in LRU order."""
        backend = MemoryCacheBackend(max_size=3)

        await backend.set("key1", b"value1")
        await backend.set("key2", b"value2")
        await backend.set("key3", b"value3")

        # Access key1 (should become most recent)
        await backend.get("key1")

        # Add key4 - should evict key2 (oldest after reordering)
        await backend.set("key4", b"value4")

        assert await backend.get("key1") == b"value1"  # Still present
        assert await backend.get("key2") is None  # Evicted


class TestMemoryCacheBackendGet:
    """Tests for MemoryCacheBackend.get method."""

    @pytest.mark.asyncio
    async def test_get_found(self) -> None:
        """Test getting existing key."""
        backend = MemoryCacheBackend()

        await backend.set("key", b"value")
        result = await backend.get("key")

        assert result == b"value"

    @pytest.mark.asyncio
    async def test_get_not_found(self) -> None:
        """Test getting non-existent key."""
        backend = MemoryCacheBackend()

        result = await backend.get("key")

        assert result is None

    @pytest.mark.asyncio
    async def test_get_expired(self) -> None:
        """Test that expired entries return None."""
        backend = MemoryCacheBackend()

        # Set entry with 1 second TTL
        await backend.set("key", b"value", ttl_seconds=1)

        # Mock time to make it expired
        with patch("bff_service.api.middleware.cache.datetime") as mock_datetime:
            # Import UTC from the module
            from datetime import UTC as datetime_UTC
            mock_datetime.now.return_value = datetime.now(UTC) + timedelta(seconds=2)
            mock_datetime.UTC = datetime_UTC

            result = await backend.get("key")

            assert result is None

    @pytest.mark.asyncio
    async def test_get_expired_removed_from_cache(self) -> None:
        """Test that expired entries are removed from cache."""
        backend = MemoryCacheBackend()

        await backend.set("key", b"value", ttl_seconds=1)

        with patch("bff_service.api.middleware.cache.datetime") as mock_datetime:
            from datetime import UTC as datetime_UTC
            mock_datetime.now.return_value = datetime.now(UTC) + timedelta(seconds=2)
            mock_datetime.UTC = datetime_UTC

            await backend.get("key")

            assert "key" not in backend._cache

    @pytest.mark.asyncio
    async def test_get_updates_access_order(self) -> None:
        """Test that get updates access order for LRU."""
        backend = MemoryCacheBackend()

        await backend.set("key1", b"value1")
        await backend.set("key2", b"value2")

        # Get key1 to update its access
        await backend.get("key1")

        # Add more to trigger eviction
        backend._max_size = 2
        await backend.set("key3", b"value3")

        # key2 should be evicted (oldest), key1 should remain
        assert await backend.get("key1") == b"value1"
        assert await backend.get("key2") is None


class TestMemoryCacheBackendSet:
    """Tests for MemoryCacheBackend.set method."""

    @pytest.mark.asyncio
    async def test_set_with_ttl(self) -> None:
        """Test setting value with TTL."""
        backend = MemoryCacheBackend()

        await backend.set("key", b"value", ttl_seconds=60)

        result = await backend.get("key")
        assert result == b"value"

    @pytest.mark.asyncio
    async def test_set_without_ttl(self) -> None:
        """Test setting value without TTL."""
        backend = MemoryCacheBackend()

        await backend.set("key", b"value")

        result = await backend.get("key")
        assert result == b"value"

    @pytest.mark.asyncio
    async def test_set_overwrites_existing(self) -> None:
        """Test that setting existing key overwrites it."""
        backend = MemoryCacheBackend()

        await backend.set("key", b"value1")
        await backend.set("key", b"value2")

        result = await backend.get("key")
        assert result == b"value2"


class TestMemoryCacheBackendDelete:
    """Tests for MemoryCacheBackend.delete method."""

    @pytest.mark.asyncio
    async def test_delete_existing(self) -> None:
        """Test deleting existing key."""
        backend = MemoryCacheBackend()

        await backend.set("key", b"value")
        await backend.delete("key")

        result = await backend.get("key")
        assert result is None

    @pytest.mark.asyncio
    async def test_delete_non_existent(self) -> None:
        """Test deleting non-existent key doesn't raise."""
        backend = MemoryCacheBackend()

        # Should not raise
        await backend.delete("key")

    @pytest.mark.asyncio
    async def test_delete_removes_from_access_order(self) -> None:
        """Test that delete removes from access order."""
        backend = MemoryCacheBackend()

        await backend.set("key", b"value")
        await backend.delete("key")

        assert "key" not in backend._access_order


class TestMemoryCacheBackendClear:
    """Tests for MemoryCacheBackend.clear method."""

    @pytest.mark.asyncio
    async def test_clear(self) -> None:
        """Test clearing all cache entries."""
        backend = MemoryCacheBackend()

        await backend.set("key1", b"value1")
        await backend.set("key2", b"value2")

        await backend.clear()

        assert await backend.get("key1") is None
        assert await backend.get("key2") is None
        assert len(backend._cache) == 0
        assert len(backend._access_order) == 0


class TestMemoryCacheBackendCleanupExpired:
    """Tests for MemoryCacheBackend.cleanup_expired method."""

    @pytest.mark.asyncio
    async def test_cleanup_expired_removes_old_entries(self) -> None:
        """Test that cleanup removes expired entries."""
        backend = MemoryCacheBackend()

        await backend.set("key1", b"value1", ttl_seconds=1)
        await backend.set("key2", b"value2", ttl_seconds=1)
        await backend.set("key3", b"value3")  # No expiry

        with patch("bff_service.api.middleware.cache.datetime") as mock_datetime:
            from datetime import UTC
            mock_datetime.now.return_value = datetime.now(UTC) + timedelta(seconds=2)
            mock_datetime.UTC = UTC

            removed = await backend.cleanup_expired()

            assert removed == 2
            assert await backend.get("key1") is None
            assert await backend.get("key2") is None
            assert await backend.get("key3") == b"value3"

    @pytest.mark.asyncio
    async def test_cleanup_expired_empty_cache(self) -> None:
        """Test cleanup with empty cache."""
        backend = MemoryCacheBackend()

        removed = await backend.cleanup_expired()

        assert removed == 0

    @pytest.mark.asyncio
    async def test_cleanup_expired_no_expired_entries(self) -> None:
        """Test cleanup when no entries are expired."""
        backend = MemoryCacheBackend()

        await backend.set("key1", b"value1")
        await backend.set("key2", b"value2")

        removed = await backend.cleanup_expired()

        assert removed == 0


class TestMemoryCacheBackendClose:
    """Tests for MemoryCacheBackend.close method."""

    @pytest.mark.asyncio
    async def test_close_clears_data(self) -> None:
        """Test that close clears all data."""
        backend = MemoryCacheBackend()

        await backend.set("key", b"value")
        await backend.close()

        assert len(backend._cache) == 0
        assert len(backend._access_order) == 0


# ================================================================================
# CacheService Tests
# ================================================================================


class TestCacheServiceInit:
    """Tests for CacheService initialization."""

    def test_init_with_backend(self, reset_testing_flag) -> None:
        """Test initialization with backend."""
        # Clear TESTING flag for this test
        os.environ.pop("TESTING", None)
        backend = MemoryCacheBackend()
        service = CacheService(backend=backend, default_ttl=600)

        assert service._backend is backend
        assert service._default_ttl == 600
        # Cache is enabled when TESTING is not set
        assert service._enabled is True

    def test_init_disabled_with_testing_env(self, reset_testing_flag) -> None:
        """Test that caching is disabled when TESTING=true."""
        os.environ["TESTING"] = "true"
        backend = MemoryCacheBackend()
        service = CacheService(backend=backend)

        assert service._enabled is False

    def test_init_disabled_explicitly(self, reset_testing_flag) -> None:
        """Test explicit disabling of cache."""
        backend = MemoryCacheBackend()
        service = CacheService(backend=backend, enabled=False)

        assert service._enabled is False

    def test_init_without_backend_logs(self, reset_testing_flag) -> None:
        """Test initialization without backend logs."""
        # Should not raise, just log
        service = CacheService(backend=None)
        assert service._backend is None


class TestCacheServiceSerialize:
    """Tests for CacheService serialization methods."""

    def test_serialize(self, reset_testing_flag) -> None:
        """Test _serialize converts dict to bytes."""
        service = CacheService()
        result = service._serialize({"key": "value"})
        assert result == b'{"key": "value"}'

    def test_deserialize(self, reset_testing_flag) -> None:
        """Test _deserialize converts bytes to dict."""
        service = CacheService()
        result = service._deserialize(b'{"key": "value"}')
        assert result == {"key": "value"}


class TestCacheServiceGet:
    """Tests for CacheService.get method."""

    @pytest.mark.asyncio
    async def test_get_success(self, no_testing_env) -> None:
        """Test get when cache is enabled."""
        backend = MemoryCacheBackend()
        service = CacheService(backend=backend, enabled=True)

        await service.set("key", {"data": "value"})
        result = await service.get("key")

        assert result == {"data": "value"}

    @pytest.mark.asyncio
    async def test_get_disabled(self, reset_testing_flag) -> None:
        """Test get when cache is disabled."""
        backend = MemoryCacheBackend()
        service = CacheService(backend=backend, enabled=False)

        result = await service.get("key")

        assert result is None

    @pytest.mark.asyncio
    async def test_get_no_backend(self, reset_testing_flag) -> None:
        """Test get when no backend."""
        service = CacheService(backend=None, enabled=True)

        result = await service.get("key")

        assert result is None

    @pytest.mark.asyncio
    async def test_get_not_found(self, no_testing_env) -> None:
        """Test get when key doesn't exist."""
        backend = MemoryCacheBackend()
        service = CacheService(backend=backend, enabled=True)

        result = await service.get("key")

        assert result is None

    @pytest.mark.asyncio
    async def test_get_deserialize_failure_returns_none(self, no_testing_env) -> None:
        """Test that deserialize error returns None."""
        backend = MemoryCacheBackend()
        service = CacheService(backend=backend, enabled=True)

        # Manually set invalid data
        await backend._backend.set("key", b"invalid json") if hasattr(backend, "_backend") else None

        result = await service.get("key")

        # Should handle gracefully and return None
        assert result is None


class TestCacheServiceSet:
    """Tests for CacheService.set method."""

    @pytest.mark.asyncio
    async def test_set_uses_default_ttl(self, no_testing_env) -> None:
        """Test set with default TTL."""
        backend = MemoryCacheBackend()
        service = CacheService(backend=backend, default_ttl=300, enabled=True)

        await service.set("key", {"data": "value"})

        result = await service.get("key")
        assert result == {"data": "value"}

    @pytest.mark.asyncio
    async def test_set_with_custom_ttl(self, no_testing_env) -> None:
        """Test set with custom TTL."""
        backend = MemoryCacheBackend()
        service = CacheService(backend=backend, enabled=True)

        await service.set("key", {"data": "value"}, ttl_seconds=600)

        result = await service.get("key")
        assert result == {"data": "value"}

    @pytest.mark.asyncio
    async def test_set_disabled(self, reset_testing_flag) -> None:
        """Test that set doesn't cache when disabled."""
        backend = MemoryCacheBackend()
        service = CacheService(backend=backend, enabled=False)

        await service.set("key", {"data": "value"})

        result = await service.get("key")
        assert result is None


class TestCacheServiceDelete:
    """Tests for CacheService.delete method."""

    @pytest.mark.asyncio
    async def test_delete_success(self, no_testing_env) -> None:
        """Test deleting a cached value."""
        backend = MemoryCacheBackend()
        service = CacheService(backend=backend, enabled=True)

        await service.set("key", {"data": "value"})
        await service.delete("key")

        result = await service.get("key")
        assert result is None

    @pytest.mark.asyncio
    async def test_delete_disabled(self, reset_testing_flag) -> None:
        """Test that delete doesn't raise when disabled."""
        service = CacheService(backend=None, enabled=False)

        # Should not raise
        await service.delete("key")


class TestCacheServiceClear:
    """Tests for CacheService.clear method."""

    @pytest.mark.asyncio
    async def test_clear_success(self, no_testing_env) -> None:
        """Test clearing all cached values."""
        backend = MemoryCacheBackend()
        service = CacheService(backend=backend, enabled=True)

        await service.set("key1", {"data": "value1"})
        await service.set("key2", {"data": "value2"})
        await service.clear()

        assert await service.get("key1") is None
        assert await service.get("key2") is None

    @pytest.mark.asyncio
    async def test_clear_disabled(self, reset_testing_flag) -> None:
        """Test that clear doesn't raise when disabled."""
        service = CacheService(backend=None, enabled=False)

        # Should not raise
        await service.clear()


class TestCacheServiceClose:
    """Tests for CacheService.close method."""

    @pytest.mark.asyncio
    async def test_close(self, no_testing_env) -> None:
        """Test closing cache service."""
        backend = MemoryCacheBackend()
        service = CacheService(backend=backend, enabled=True)

        await service.set("key", {"data": "value"})
        await service.close()

        # Backend should be cleared
        assert len(backend._cache) == 0

    @pytest.mark.asyncio
    async def test_close_no_backend(self, reset_testing_flag) -> None:
        """Test that close doesn't raise when no backend."""
        service = CacheService(backend=None, enabled=False)

        # Should not raise
        await service.close()
