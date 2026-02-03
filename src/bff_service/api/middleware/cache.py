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
    """In-memory cache backend for testing and development."""

    def __init__(self) -> None:
        """Initialize in-memory cache."""
        self._cache: dict[str, tuple[bytes, datetime | None]] = {}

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
            return None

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

    async def delete(self, key: str) -> None:
        """Delete value from cache.

        Args:
            key: Cache key
        """
        self._cache.pop(key, None)

    async def clear(self) -> None:
        """Clear all cached values."""
        self._cache.clear()

    async def close(self) -> None:
        """Close cache (no-op for in-memory)."""
        pass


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
