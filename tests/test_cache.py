"""Tests for cache service and backends."""

from collections.abc import Generator
from datetime import UTC as datetime_UTC
from datetime import datetime, timedelta
import os
from unittest.mock import patch

import pytest

from bff_service.api.middleware.cache import (
    CacheService,
    MemoryCacheBackend,
    RedisCacheBackend,
)


@pytest.fixture
def memory_backend(monkeypatch) -> MemoryCacheBackend:
    """Create in-memory cache backend for testing."""
    monkeypatch.setenv("TESTING", "false")
    backend = MemoryCacheBackend()
    yield backend
    import asyncio
    asyncio.run(backend.clear())


@pytest.fixture
def memory_cache(monkeypatch) -> CacheService:
    """Create cache service with in-memory backend."""
    monkeypatch.setenv("TESTING", "false")
    backend = MemoryCacheBackend()
    cache = CacheService(backend=backend, default_ttl=60)
    yield cache
    import asyncio
    asyncio.run(backend.clear())


class TestMemoryCacheBackend:
    """Test MemoryCacheBackend class."""

    @pytest.mark.asyncio
    async def test_get_missing_key(self, memory_backend):
        """Test getting a missing key returns None."""
        value = await memory_backend.get("nonexistent")
        assert value is None

    @pytest.mark.asyncio
    async def test_set_and_get(self, memory_backend):
        """Test setting and getting a value."""
        await memory_backend.set("key1", b"value1")
        value = await memory_backend.get("key1")
        assert value == b"value1"

    @pytest.mark.asyncio
    async def test_set_with_ttl(self, memory_backend):
        """Test setting a value with TTL."""
        await memory_backend.set("key2", b"value2", ttl_seconds=1)
        value = await memory_backend.get("key2")
        assert value == b"value2"

        # Simular paso del tiempo sin sleep
        with patch("bff_service.api.middleware.cache.datetime") as mock_dt:
            mock_dt.now.return_value = datetime.now(datetime_UTC) + timedelta(seconds=2)
            mock_dt.UTC = datetime_UTC
            value = await memory_backend.get("key2")
            assert value is None

    @pytest.mark.asyncio
    async def test_delete(self, memory_backend):
        """Test deleting a key."""
        await memory_backend.set("key3", b"value3")
        await memory_backend.delete("key3")
        value = await memory_backend.get("key3")
        assert value is None

    @pytest.mark.asyncio
    async def test_clear(self, memory_backend):
        """Test clearing all keys."""
        await memory_backend.set("key4", b"value4")
        await memory_backend.set("key5", b"value5")
        await memory_backend.clear()
        assert await memory_backend.get("key4") is None
        assert await memory_backend.get("key5") is None

    @pytest.mark.asyncio
    async def test_close(self, memory_backend):
        """Test closing backend."""
        await memory_backend.close()


class TestCacheService:
    """Test CacheService class."""

    @pytest.mark.asyncio
    async def test_make_key(self, memory_cache):
        """Test cache key generation."""
        key = memory_cache.make_key("catalog", "cards", "search", "Lightning Bolt")
        assert key == "catalog:cards:search:Lightning Bolt"

        # With None values (should be filtered out)
        key = memory_cache.make_key("catalog", "cards", None, "search")
        assert key == "catalog:cards:search"

    @pytest.mark.asyncio
    async def test_get_set_simple(self, memory_cache):
        """Test getting and setting __REDACTADO_PASSWORDS__ values."""
        await memory_cache.set("test:key", {"data": "value"})
        value = await memory_cache.get("test:key")
        assert value == {"data": "value"}

    @pytest.mark.asyncio
    async def test_get_missing(self, memory_cache):
        """Test getting a missing key returns None."""
        value = await memory_cache.get("missing:key")
        assert value is None

    @pytest.mark.asyncio
    async def test_set_with_custom_ttl(self, memory_cache):
        """Test setting a value with custom TTL."""
        await memory_cache.set("ttl:key", {"data": "value"}, ttl_seconds=1)
        value = await memory_cache.get("ttl:key")
        assert value == {"data": "value"}

        # Simular paso del tiempo sin sleep
        with patch("bff_service.api.middleware.cache.datetime") as mock_dt:
            mock_dt.now.return_value = datetime.now(datetime_UTC) + timedelta(seconds=2)
            mock_dt.UTC = datetime_UTC
            value = await memory_cache.get("ttl:key")
            assert value is None

    @pytest.mark.asyncio
    async def test_delete(self, memory_cache):
        """Test deleting a key."""
        await memory_cache.set("delete:key", {"data": "value"})
        await memory_cache.delete("delete:key")
        value = await memory_cache.get("delete:key")
        assert value is None

    @pytest.mark.asyncio
    async def test_clear(self, memory_cache):
        """Test clearing all keys."""
        await memory_cache.set("clear:key1", {"data": "value1"})
        await memory_cache.set("clear:key2", {"data": "value2"})
        await memory_cache.clear()
        assert await memory_cache.get("clear:key1") is None
        assert await memory_cache.get("clear:key2") is None

    @pytest.mark.asyncio
    async def test_cache_disabled(self, memory_cache):
        """Test cache when disabled."""
        cache = CacheService(backend=MemoryCacheBackend(), enabled=False)
        await cache.set("disabled:key", {"data": "value"})
        value = await cache.get("disabled:key")
        assert value is None

    @pytest.mark.asyncio
    async def test_complex_data_types(self, memory_cache):
        """Test caching complex data types."""
        complex_data = {
            "cards": [
                {
                    "id": "123",
                    "name": "Lightning Bolt",
                    "set": "LEA",
                    "colors": ["R"],
                    "cmc": 1.0,
                    "types": ["Instant"],
                }
            ],
            "total": 1,
            "page": 1,
        }

        await memory_cache.set("complex:key", complex_data)
        value = await memory_cache.get("complex:key")
        assert value == complex_data
        assert value["cards"][0]["name"] == "Lightning Bolt"

    @pytest.mark.asyncio
    async def test_list_data(self, memory_cache):
        """Test caching list data."""
        list_data = ["item1", "item2", "item3"]
        await memory_cache.set("list:key", list_data)
        value = await memory_cache.get("list:key")
        assert value == list_data

    @pytest.mark.asyncio
    async def test_numeric_key_parts(self, memory_cache):
        """Test cache key with numeric parts."""
        key = memory_cache.make_key("catalog", "cards", 123, 456)
        assert key == "catalog:cards:123:456"


class TestCacheIntegration:
    """Integration tests for cache with realistic data."""

    @pytest.mark.asyncio
    async def test_catalog_cards_cache(self, memory_cache):
        """Test caching catalog card search results."""
        # Simulate catalog search response
        search_results = [
            {
                "id": "__REDACTADO_TOKEN__",
                "canonical_name": "Lightning Bolt",
                "set_code": "LEA",
                "collector_number": "235",
                "rarity": "common",
                "type_line": "Instant",
                "image_uri": "https://example.com/image.jpg",
            }
        ]

        # Cache with catalog-specific key
        key = memory_cache.make_key("catalog", "cards", "Lightning Bolt", 10)
        await memory_cache.set(key, search_results, ttl_seconds=300)

        # Retrieve from cache
        cached = await memory_cache.get(key)
        assert cached == search_results
        assert len(cached) == 1
        assert cached[0]["canonical_name"] == "Lightning Bolt"

    @pytest.mark.asyncio
    async def test_cache_miss_fallback(self, memory_cache):
        """Test fallback when cache misses."""
        key = memory_cache.make_key("catalog", "cards", "missing")

        # Cache miss returns None
        cached = await memory_cache.get(key)
        assert cached is None

        # Simulate fetching from service
        from_service = [{"id": "xyz", "name": "Black Lotus"}]

        # Store in cache
        await memory_cache.set(key, from_service)

        # Next call hits cache
        cached = await memory_cache.get(key)
        assert cached == from_service
