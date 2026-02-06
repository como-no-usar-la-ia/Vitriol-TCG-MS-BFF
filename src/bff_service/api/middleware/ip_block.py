"""IP blocking service for temporary blocking of abusive IPs.

Provides distributed IP blocking with configurable durations:
- Automatic blocking on rate limit violations
- Manual blocking via API
- Temporary blocks with automatic expiration
- Integration with rate limiting middleware

Uses Redis for distributed state (in-memory fallback for development).
"""

import ipaddress
import os
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from threading import Lock
from typing import Literal

from structlog import get_logger

logger = get_logger(__name__)


@dataclass
class BlockEntry:
    """Entry for a blocked IP."""

    ip: str
    blocked_at: datetime
    expires_at: datetime | None
    reason: str
    block_count: int = 1  # Number of times this IP has been blocked


@dataclass
class BlockResult:
    """Result of a block check."""

    is_blocked: bool
    reason: str | None = None
    expires_at: datetime | None = None
    remaining_seconds: int | None = None


class MemoryIPBlockStore:
    """In-memory IP block store for development/testing.

    Features:
    - Automatic expiration of old blocks
    - Per-block tracking with reasons
    - Configurable block durations
    """

    def __init__(self, default_block_seconds: int = 3600) -> None:
        """Initialize in-memory block store.

        Args:
            default_block_seconds: Default block duration in seconds (1 hour)
        """
        self._blocks: dict[str, BlockEntry] = {}
        self._lock = Lock()
        self._default_block_seconds = default_block_seconds
        self._cleanup_interval = 100

    def _is_expired(self, entry: BlockEntry) -> bool:
        """Check if a block entry has expired.

        Args:
            entry: Block entry to check

        Returns:
            True if expired, False otherwise
        """
        if entry.expires_at is None:
            return False
        return datetime.now(UTC) > entry.expires_at

    def _cleanup_expired(self) -> None:
        """Remove expired block entries."""
        now = datetime.now(UTC)
        expired_keys = [
            ip for ip, entry in self._blocks.items()
            if entry.expires_at and now > entry.expires_at
        ]
        for ip in expired_keys:
            self._blocks.pop(ip, None)
            logger.debug("Expired IP block", ip=ip)

    async def block_ip(
        self,
        ip: str,
        reason: str = "manual",
        duration_seconds: int | None = None,
    ) -> BlockEntry:
        """Block an IP address.

        Args:
            ip: IP address to block
            reason: Reason for blocking
            duration_seconds: Block duration (uses default if None)

        Returns:
            BlockEntry for the blocked IP
        """
        with self._lock:
            duration = duration_seconds or self._default_block_seconds
            now = datetime.now(UTC)

            # Check if already blocked
            if ip in self._blocks:
                existing = self._blocks[ip]
                if not self._is_expired(existing):
                    # Extend existing block
                    existing.expires_at = now + timedelta(seconds=duration)
                    existing.block_count += 1
                    existing.reason = reason  # Update reason
                    logger.info(
                        "Extended existing IP block",
                        ip=ip,
                        reason=reason,
                        expires_at=existing.expires_at,
                    )
                    return existing

            # Create new block
            entry = BlockEntry(
                ip=ip,
                blocked_at=now,
                expires_at=now + timedelta(seconds=duration),
                reason=reason,
            )
            self._blocks[ip] = entry

            logger.warning(
                "IP blocked",
                ip=ip,
                reason=reason,
                duration_seconds=duration,
                expires_at=entry.expires_at,
            )

            return entry

    async def unblock_ip(self, ip: str) -> bool:
        """Unblock an IP address.

        Args:
            ip: IP address to unblock

        Returns:
            True if was blocked, False otherwise
        """
        with self._lock:
            if ip in self._blocks:
                del self._blocks[ip]
                logger.info("IP unblocked", ip=ip)
                return True
            return False

    async def is_blocked(self, ip: str) -> BlockResult:
        """Check if an IP is blocked.

        Args:
            ip: IP address to check

        Returns:
            BlockResult with block status
        """
        with self._lock:
            # Periodic cleanup
            if len(self._blocks) % self._cleanup_interval == 0:
                self._cleanup_expired()

            entry = self._blocks.get(ip)
            if entry is None:
                return BlockResult(is_blocked=False)

            if self._is_expired(entry):
                # Clean up expired entry
                del self._blocks[ip]
                return BlockResult(is_blocked=False)

            remaining = None
            if entry.expires_at:
                remaining = int((entry.expires_at - datetime.now(UTC)).total_seconds())

            return BlockResult(
                is_blocked=True,
                reason=entry.reason,
                expires_at=entry.expires_at,
                remaining_seconds=remaining,
            )

    async def list_blocked(self) -> list[BlockEntry]:
        """List all currently blocked IPs.

        Returns:
            List of BlockEntry for blocked IPs
        """
        with self._lock:
            self._cleanup_expired()
            return list(self._blocks.values())

    def clear(self) -> None:
        """Clear all blocks (useful for testing)."""
        with self._lock:
            self._blocks.clear()


class RedisIPBlockStore:
    """Redis-backed IP block store for production.

    Uses Redis sorted sets with timestamps for automatic expiration.
    """

    def __init__(self, redis_url: str, key_prefix: str = "ipblock:") -> None:
        """Initialize Redis block store.

        Args:
            redis_url: Redis connection URL
            key_prefix: Prefix for block keys
        """
        try:
            import redis.asyncio as redis
        except ImportError as e:
            raise ImportError(
                "Redis is required for distributed IP blocking. "
                "Install with: pip install redis"
            ) from e

        self._redis = redis.from_url(redis_url, decode_responses=True)
        self._key_prefix = key_prefix
        self._default_block_seconds = 3600

    def _make_key(self, ip: str) -> str:
        """Create Redis key for blocked IP.

        Args:
            ip: IP address

        Returns:
            Redis key
        """
        return f"{self._key_prefix}{ip}"

    async def block_ip(
        self,
        ip: str,
        reason: str = "manual",
        duration_seconds: int | None = None,
    ) -> BlockEntry:
        """Block an IP address.

        Args:
            ip: IP address to block
            reason: Reason for blocking
            duration_seconds: Block duration

        Returns:
            BlockEntry for the blocked IP
        """
        duration = duration_seconds or self._default_block_seconds
        now = datetime.now(UTC)
        expires_at = now + timedelta(seconds=duration)

        key = self._make_key(ip)

        # Store block data as hash
        import json

        block_data = {
            "ip": ip,
            "blocked_at": now.isoformat(),
            "expires_at": expires_at.isoformat(),
            "reason": reason,
            "block_count": "1",  # Simplified for Redis
        }

        # Use pipeline for atomic operations
        async with self._redis.pipeline(transaction=True) as pipe:
            await pipe.hset(key, mapping=block_data)
            await pipe.expire(key, duration + 60)  # Extra buffer
            await pipe.execute()

        logger.warning(
            "IP blocked (Redis)",
            ip=ip,
            reason=reason,
            duration_seconds=duration,
        )

        return BlockEntry(
            ip=ip,
            blocked_at=now,
            expires_at=expires_at,
            reason=reason,
            block_count=1,
        )

    async def unblock_ip(self, ip: str) -> bool:
        """Unblock an IP address.

        Args:
            ip: IP address to unblock

        Returns:
            True if was blocked, False otherwise
        """
        key = self._make_key(ip)
        result = await self._redis.delete(key)

        if result:
            logger.info("IP unblocked (Redis)", ip=ip)
            return True
        return False

    async def is_blocked(self, ip: str) -> BlockResult:
        """Check if an IP is blocked.

        Args:
            ip: IP address to check

        Returns:
            BlockResult with block status
        """
        key = self._make_key(ip)
        data = await self._redis.hgetall(key)

        if not data:
            return BlockResult(is_blocked=False)

        # Parse expiration
        try:
            expires_at = datetime.fromisoformat(data.get("expires_at", ""))
            if datetime.now(UTC) > expires_at:
                # Expired, clean up
                await self._redis.delete(key)
                return BlockResult(is_blocked=False)
        except (ValueError, TypeError):
            # Invalid data, remove it
            await self._redis.delete(key)
            return BlockResult(is_blocked=False)

        remaining = int((expires_at - datetime.now(UTC)).total_seconds())

        return BlockResult(
            is_blocked=True,
            reason=data.get("reason", "unknown"),
            expires_at=expires_at,
            remaining_seconds=remaining,
        )

    async def list_blocked(self) -> list[BlockEntry]:
        """List all currently blocked IPs.

        Returns:
            List of BlockEntry for blocked IPs
        """
        import json

        # Scan for block keys
        pattern = f"{self._key_prefix}*"
        blocked = []

        async for key in self._redis.scan_iter(match=pattern):
            data = await self._redis.hgetall(key)
            if data:
                try:
                    expires_at = datetime.fromisoformat(data.get("expires_at", ""))
                    if datetime.now(UTC) < expires_at:
                        blocked.append(
                            BlockEntry(
                                ip=data["ip"],
                                blocked_at=datetime.fromisoformat(data["blocked_at"]),
                                expires_at=expires_at,
                                reason=data.get("reason", "unknown"),
                                block_count=int(data.get("block_count", 1)),
                            )
                        )
                except (ValueError, TypeError, KeyError):
                    # Invalid entry, skip
                    continue

        return blocked

    async def close(self) -> None:
        """Close Redis connection."""
        await self._redis.close()


class IPBlockService:
    """IP blocking service with automatic and manual blocking.

    Integrates with rate limiting middleware to automatically
    block IPs that repeatedly exceed limits.

    Features:
    - Automatic blocking after N rate limit violations
    - Configurable block durations
    - Manual block/unblock API
    - Distributed state via Redis (or in-memory fallback)
    """

    def __init__(
        self,
        redis_url: str | None = None,
        auto_block_threshold: int = 5,
        auto_block_duration: int = 3600,
    ) -> None:
        """Initialize IP block service.

        Args:
            redis_url: Redis URL (None for in-memory)
            auto_block_threshold: Auto-block after N violations
            auto_block_duration: Duration for auto-blocked IPs
        """
        self._auto_block_threshold = auto_block_threshold
        self._auto_block_duration = auto_block_duration

        # Track violations per IP (in-memory for quick access)
        self._violations: dict[str, deque] = {}
        self._violations_lock = Lock()

        # Create store
        use_redis = bool(redis_url and not os.environ.get("TESTING", "").lower() == "true")

        if use_redis:
            self._store = RedisIPBlockStore(redis_url)
            logger.info(
                "IP block service initialized (Redis)",
                auto_block_threshold=auto_block_threshold,
            )
        else:
            self._store = MemoryIPBlockStore(default_block_seconds=auto_block_duration)
            logger.info(
                "IP block service initialized (in-memory)",
                auto_block_threshold=auto_block_threshold,
            )

        self._is_redis = use_redis

    async def check_ip(self, ip: str) -> BlockResult:
        """Check if an IP is blocked.

        Args:
            ip: IP address to check

        Returns:
            BlockResult with block status
        """
        # Validate IP address
        try:
            ipaddress.ip_address(ip)
        except ValueError:
            logger.warning("Invalid IP address", ip=ip)
            return BlockResult(is_blocked=False)

        # Always use await now since both stores have async methods
        return await self._store.is_blocked(ip)

    async def block_ip(
        self,
        ip: str,
        reason: str = "manual",
        duration_seconds: int | None = None,
    ) -> BlockEntry:
        """Block an IP address.

        Args:
            ip: IP address to block
            reason: Reason for blocking
            duration_seconds: Block duration

        Returns:
            BlockEntry for the blocked IP
        """
        # Always use await now since both stores have async methods
        return await self._store.block_ip(ip, reason, duration_seconds)

    async def unblock_ip(self, ip: str) -> bool:
        """Unblock an IP address.

        Args:
            ip: IP address to unblock

        Returns:
            True if was blocked, False otherwise
        """
        # Always use await now since both stores have async methods
        return await self._store.unblock_ip(ip)

    def record_violation(self, ip: str, violation_type: str = "rate_limit") -> bool:
        """Record a rate limit violation for an IP.

        Args:
            ip: IP address that violated limits
            violation_type: Type of violation

        Returns:
            True if IP should be auto-blocked
        """
        with self._violations_lock:
            now = time.time()

            if ip not in self._violations:
                self._violations[ip] = deque(maxlen=self._auto_block_threshold)

            # Add violation timestamp
            self._violations[ip].append(now)

            # Check if threshold exceeded
            if len(self._violations[ip]) >= self._auto_block_threshold:
                # Clean up violations entry
                self._violations.pop(ip, None)
                return True

            return False

    async def list_blocked(self) -> list[BlockEntry]:
        """List all currently blocked IPs.

        Returns:
            List of BlockEntry for blocked IPs
        """
        # Always use await now since both stores have async methods
        return await self._store.list_blocked()

    async def close(self) -> None:
        """Close the service and release resources."""
        if self._is_redis:
            await self._store.close()

    def clear(self) -> None:
        """Clear all state (for testing)."""
        if not self._is_redis and hasattr(self._store, "clear"):
            self._store.clear()
        self._violations.clear()


# Global instance (will be initialized at startup)
_ip_block_service: IPBlockService | None = None


def get_ip_block_service() -> IPBlockService | None:
    """Get the global IP block service instance.

    Returns:
        IPBlockService instance or None if not initialized
    """
    return _ip_block_service


def set_ip_block_service(service: IPBlockService) -> None:
    """Set the global IP block service instance.

    Args:
        service: IP block service to set as global
    """
    global _ip_block_service
    _ip_block_service = service


__all__ = [
    "IPBlockService",
    "MemoryIPBlockStore",
    "RedisIPBlockStore",
    "BlockEntry",
    "BlockResult",
    "get_ip_block_service",
    "set_ip_block_service",
]
