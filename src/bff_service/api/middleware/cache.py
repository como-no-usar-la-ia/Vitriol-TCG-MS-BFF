"""Redis caching layer for BFF Service.

Provides cache-aside pattern with TTL support for caching responses
from downstream services (Catalog, Library, etc.).
"""

import json
import os
from datetime import UTC, datetime, timedelta
from typing import Any

from structlog import get_logger

logger = get_logger(__name__)


class CacheBackend:
    """Cache backend interface."""

    async def get(self, key: str) -> bytes | None:
        """Get value from cache.

        Args:
            key: Cache key

        Returns:
            Cached value or None if not found
        """
        raise NotImplementedError

    async def set(
        self, key: str, value: bytes, ttl_seconds: int | None = None
    ) -> None:
        """Set value in cache.

        Args:
            key: Cache key
            value: Value to cache
            ttl_seconds: Time to live in seconds (None = no expiration)
        """
        raise NotImplementedError

    async def delete(self, key: str) -> None:
        """Delete value from cache.

        Args:
            key: Cache key
        """
        raise NotImplementedError

    async def clear(self) -> None:
        """Clear all cached values."""
        raise NotImplementedError

    async def close(self) -> None:
        """Close cache connection."""
        raise NotImplementedError


class RedisCacheBackend(CacheBackend):
    """Redis cache backend implementation."""

    def __init__(self, redis_url: str, key_prefix: str = "bff:cache:") -> None:
        """Initialize Redis cache backend.

        Args:
            redis_url: Redis connection URL
            key_prefix: Prefix for all cache keys
        """
        try:
            import redis.asyncio as redis
        except ImportError as e:
            raise ImportError(
                "Redis is required for caching. Install with: pip install redis"
            ) from e

        self._redis = redis.from_url(redis_url, decode_responses=False)
        self._key_prefix = key_prefix

    def _make_key(self, key: str) -> str:
        """Create full cache key with prefix.

        Args:
            key: Base key

        Returns:
            Full cache key with prefix
        """
        return f"{self._key_prefix}{key}"

    async def get(self, key: str) -> bytes | None:
        """Get value from cache.

        Args:
            key: Cache key

        Returns:
            Cached value or None if not found
        """
        full_key = self._make_key(key)
        try:
            value = await self._redis.get(full_key)
            return value
        except Exception as e:
            logger.warning("Cache get failed", key=key, error=str(e))
            return None

    async def set(
        self, key: str, value: bytes, ttl_seconds: int | None = None
    ) -> None:
        """Set value in cache.

        Args:
            key: Cache key
            value: Value to cache
            ttl_seconds: Time to live in seconds (None = no expiration)
        """
        full_key = self._make_key(key)
        try:
            if ttl_seconds:
                await self._redis.setex(full_key, ttl_seconds, value)
            else:
                await self._redis.set(full_key, value)
        except Exception as e:
            logger.warning("Cache set failed", key=key, error=str(e))

    async def delete(self, key: str) -> None:
        """Delete value from cache.

        Args:
            key: Cache key
        """
        full_key = self._make_key(key)
        try:
            await self._redis.delete(full_key)
        except Exception as e:
            logger.warning("Cache delete failed", key=key, error=str(e))

    async def clear(self) -> None:
        """Clear all cached values with prefix."""
        try:
            # Scan for keys with prefix and delete them
            async for key in self._redis.scan_iter(match=f"{self._key_prefix}*"):
                await self._redis.delete(key)
        except Exception as e:
            logger.warning("Cache clear failed", error=str(e))

    async def close(self) -> None:
        """Close Redis connection."""
        await self._redis.close()


class MemoryCacheBackend(CacheBackend):
    """In-memory cache backend for testing and development.

    Features:
    - TTL-based expiration
    - Size limit with LRU eviction (default: 1000 entries)
    - Automatic cleanup of expired entries on access
    """

    def __init__(self, max_size: int = 1000) -> None:
        """Initialize in-memory cache.

        Args:
            max_size: Maximum number of cache entries (LRU eviction when exceeded)
        """
        self._cache: dict[str, tuple[bytes, datetime | None]] = {}
        self._max_size = max_size
        self._access_order: list[str] = []  # Track access order for LRU

    def _evict_if_needed(self) -> None:
        """Evict oldest entries if cache exceeds max size."""
        while len(self._cache) > self._max_size:
            # Remove oldest entry (LRU)
            if self._access_order:
                oldest_key = self._access_order.pop(0)
                self._cache.pop(oldest_key, None)

    def _track_access(self, key: str) -> None:
        """Track key access for LRU eviction."""
        if key in self._access_order:
            self._access_order.remove(key)
        self._access_order.append(key)

    async def get(self, key: str) -> bytes | None:
        """Get value from cache.

        Args:
            key: Cache key

        Returns:
            Cached value or None if not found/expired
        """
        if key not in self._cache:
            return None

        value, expiry = self._cache[key]

        # Check if expired
        if expiry and datetime.now(UTC) > expiry:
            del self._cache[key]
            if key in self._access_order:
                self._access_order.remove(key)
            return None

        # Track access for LRU
        self._track_access(key)
        return value

    async def set(
        self, key: str, value: bytes, ttl_seconds: int | None = None
    ) -> None:
        """Set value in cache.

        Args:
            key: Cache key
            value: Value to cache
            ttl_seconds: Time to live in seconds (None = no expiration)
        """
        expiry = None
        if ttl_seconds:
            expiry = datetime.now(UTC) + timedelta(seconds=ttl_seconds)

        self._cache[key] = (value, expiry)

        # Track access and evict if needed
        self._track_access(key)
        self._evict_if_needed()

    async def delete(self, key: str) -> None:
        """Delete value from cache.

        Args:
            key: Cache key
        """
        self._cache.pop(key, None)
        if key in self._access_order:
            self._access_order.remove(key)

    async def clear(self) -> None:
        """Clear all cached values."""
        self._cache.clear()
        self._access_order.clear()

    async def cleanup_expired(self) -> int:
        """Clean up expired entries.

        This is a maintenance operation that can be called periodically
        to remove expired entries that haven't been accessed.

        Returns:
            Number of entries removed
        """
        now = datetime.now(UTC)
        expired_keys = [
            key for key, (_, expiry) in self._cache.items()
            if expiry and now > expiry
        ]

        for key in expired_keys:
            self._cache.pop(key, None)
            if key in self._access_order:
                self._access_order.remove(key)

        return len(expired_keys)

    async def close(self) -> None:
        """Close cache (no-op for in-memory)."""
        # Clear all data on close
        self._cache.clear()
        self._access_order.clear()


class CacheService:
    """Cache service with cache-aside pattern.

    Provides get/set/delete with JSON serialization and TTL support.
    """

    def __init__(
        self,
        backend: CacheBackend | None = None,
        default_ttl: int = 300,  # 5 minutes default
        enabled: bool = True,
    ) -> None:
        """Initialize cache service.

        Args:
            backend: Cache backend (auto-created if None)
            default_ttl: Default TTL in seconds
            enabled: Whether caching is enabled
        """
        self._backend = backend
        self._default_ttl = default_ttl
        self._enabled = enabled and not os.environ.get("TESTING", "false").lower() == "true"

        if self._enabled and self._backend is None:
            logger.info("Caching disabled (no backend provided)")

    def _serialize(self, value: Any) -> bytes:
        """Serialize value to bytes using JSON.

        Args:
            value: Value to serialize

        Returns:
            Serialized bytes
        """
        return json.dumps(value).encode("utf-8")

    def _deserialize(self, data: bytes) -> Any:
        """Deserialize bytes to value using JSON.

        Args:
            data: Bytes to deserialize

        Returns:
            Deserialized value
        """
        return json.loads(data.decode("utf-8"))

    def make_key(self, *parts: str | int | None) -> str:
        """Create cache key from parts.

        Args:
            *parts: Key parts (strings, ints, or None)

        Returns:
            Colon-separated cache key
        """
        # Filter out None values and convert to strings
        str_parts = [str(p) for p in parts if p is not None]
        return ":".join(str_parts)

    async def get(self, key: str) -> Any | None:
        """Get value from cache.

        Args:
            key: Cache key

        Returns:
            Cached value or None if not found
        """
        if not self._enabled or not self._backend:
            return None

        data = await self._backend.get(key)
        if data is None:
            return None

        try:
            return self._deserialize(data)
        except Exception as e:
            logger.warning("Cache deserialize failed", key=key, error=str(e))
            return None

    async def set(
        self, key: str, value: Any, ttl_seconds: int | None = None
    ) -> None:
        """Set value in cache.

        Args:
            key: Cache key
            value: Value to cache
            ttl_seconds: Time to live in seconds (uses default if None)
        """
        if not self._enabled or not self._backend:
            return

        ttl = ttl_seconds if ttl_seconds is not None else self._default_ttl

        try:
            data = self._serialize(value)
            await self._backend.set(key, data, ttl)
        except Exception as e:
            logger.warning("Cache serialize/set failed", key=key, error=str(e))

    async def delete(self, key: str) -> None:
        """Delete value from cache.

        Args:
            key: Cache key
        """
        if not self._enabled or not self._backend:
            return

        await self._backend.delete(key)

    async def clear(self) -> None:
        """Clear all cached values."""
        if not self._enabled or not self._backend:
            return

        await self._backend.clear()

    async def close(self) -> None:
        """Close cache connection."""
        if self._backend:
            await self._backend.close()


__all__ = [
    "CacheService",
    "CacheBackend",
    "RedisCacheBackend",
    "MemoryCacheBackend",
]
