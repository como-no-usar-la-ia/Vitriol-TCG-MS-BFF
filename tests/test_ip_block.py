"""Tests for IP blocking service."""

import pytest
from datetime import UTC, datetime, timedelta

from bff_service.api.middleware.ip_block import (
    BlockEntry,
    BlockResult,
    IPBlockService,
    MemoryIPBlockStore,
    get_ip_block_service,
    set_ip_block_service,
)


class TestBlockEntry:
    """Test BlockEntry dataclass."""

    def test_create_block_entry(self):
        """Test creating a block entry."""
        now = datetime.now(UTC)
        entry = BlockEntry(
            ip="192.0.2.21",
            blocked_at=now,
            expires_at=now + timedelta(hours=1),
            reason="test",
        )
        assert entry.ip == "192.0.2.21"
        assert entry.blocked_at == now
        assert entry.reason == "test"
        assert entry.block_count == 1


class TestBlockResult:
    """Test BlockResult dataclass."""

    def test_blocked_result(self):
        """Test result for blocked IP."""
        now = datetime.now(UTC)
        result = BlockResult(
            is_blocked=True,
            reason="test",
            expires_at=now + timedelta(hours=1),
            remaining_seconds=3600,
        )
        assert result.is_blocked is True
        assert result.reason == "test"
        assert result.remaining_seconds == 3600

    def test_allowed_result(self):
        """Test result for allowed IP."""
        result = BlockResult(is_blocked=False)
        assert result.is_blocked is False
        assert result.reason is None


class TestMemoryIPBlockStore:
    """Test in-memory IP block store."""

    def test_init_default(self):
        """Test initialization with defaults."""
        store = MemoryIPBlockStore()
        assert store._default_block_seconds == 3600

    def test_init_custom_duration(self):
        """Test initialization with custom duration."""
        store = MemoryIPBlockStore(default_block_seconds=7200)
        assert store._default_block_seconds == 7200

    @pytest.mark.asyncio
    async def test_block_ip(self):
        """Test blocking an IP."""
        store = MemoryIPBlockStore()
        entry = await store.block_ip("192.0.2.21", reason="test")

        assert entry.ip == "192.0.2.21"
        assert entry.reason == "test"
        assert entry.expires_at is not None

    @pytest.mark.asyncio
    async def test_block_ip_custom_duration(self):
        """Test blocking an IP with custom duration."""
        store = MemoryIPBlockStore()
        entry = await store.block_ip("192.0.2.21", reason="test", duration_seconds=300)

        now = datetime.now(UTC)
        expires_in = (entry.expires_at - now).total_seconds()
        assert 295 <= expires_in <= 305  # Allow 5s tolerance

    @pytest.mark.asyncio
    async def test_is_blocked(self):
        """Test checking if IP is blocked."""
        store = MemoryIPBlockStore()
        await store.block_ip("192.0.2.21", reason="test")

        result = await store.is_blocked("192.0.2.21")
        assert result.is_blocked is True
        assert result.reason == "test"
        assert result.remaining_seconds > 0

    @pytest.mark.asyncio
    async def test_is_not_blocked(self):
        """Test checking if non-blocked IP is blocked."""
        store = MemoryIPBlockStore()
        result = await store.is_blocked("192.0.2.21")
        assert result.is_blocked is False

    @pytest.mark.asyncio
    async def test_unblock_ip(self):
        """Test unblocking an IP."""
        store = MemoryIPBlockStore()
        await store.block_ip("192.0.2.21", reason="test")

        result = await store.unblock_ip("192.0.2.21")
        assert result is True

        # Verify it's no longer blocked
        check_result = await store.is_blocked("192.0.2.21")
        assert check_result.is_blocked is False

    @pytest.mark.asyncio
    async def test_unblock_nonexistent_ip(self):
        """Test unblocking a non-blocked IP."""
        store = MemoryIPBlockStore()
        result = await store.unblock_ip("192.0.2.21")
        assert result is False

    @pytest.mark.asyncio
    async def test_expired_block(self):
        """Test that expired blocks are not considered blocked."""
        store = MemoryIPBlockStore()
        # Block with very __REDACTADO_INTERNAL_API_SECRET__ duration
        await store.block_ip("192.0.2.21", reason="test", duration_seconds=1)

        import time
        time.sleep(2)

        result = await store.is_blocked("192.0.2.21")
        assert result.is_blocked is False

    @pytest.mark.asyncio
    async def test_extend_existing_block(self):
        """Test extending an existing block."""
        store = MemoryIPBlockStore()
        entry1 = await store.block_ip("192.0.2.21", reason="test1", duration_seconds=3600)
        entry2 = await store.block_ip("192.0.2.21", reason="test2", duration_seconds=3600)

        assert entry2.block_count == 2
        assert entry2.reason == "test2"

    @pytest.mark.asyncio
    async def test_list_blocked(self):
        """Test listing all blocked IPs."""
        store = MemoryIPBlockStore()
        await store.block_ip("192.0.2.21", reason="test1")
        await store.block_ip("192.0.2.22", reason="test2")

        blocked = await store.list_blocked()
        assert len(blocked) == 2
        ips = {entry.ip for entry in blocked}
        assert ips == {"192.0.2.21", "192.0.2.22"}

    def test_clear(self):
        """Test clearing all blocks."""
        store = MemoryIPBlockStore()
        # Note: clear() is sync, so we need to handle this specially
        store._blocks["192.0.2.21"] = BlockEntry(
            ip="192.0.2.21",
            blocked_at=datetime.now(UTC),
            expires_at=datetime.now(UTC) + timedelta(hours=1),
            reason="test",
        )

        store.clear()
        assert len(store._blocks) == 0


class TestIPBlockService:
    """Test IP block service."""

    def test_init_in_memory(self):
        """Test initialization with in-memory store."""
        service = IPBlockService(redis_url=None)
        assert service._is_redis is False

    @pytest.mark.asyncio
    async def test_check_ip_not_blocked(self):
        """Test checking a non-blocked IP."""
        service = IPBlockService(redis_url=None)
        result = await service.check_ip("192.0.2.21")
        assert result.is_blocked is False

    @pytest.mark.asyncio
    async def test_check_blocked_ip(self):
        """Test checking a blocked IP."""
        service = IPBlockService(redis_url=None)
        await service.block_ip("192.0.2.21", reason="test")

        result = await service.check_ip("192.0.2.21")
        assert result.is_blocked is True

    def test_record_violation(self):
        """Test recording a violation."""
        service = IPBlockService(
            redis_url=None,
            auto_block_threshold=3,
            auto_block_duration=3600,
        )

        # First violation
        assert service.record_violation("192.0.2.21") is False
        # Second violation
        assert service.record_violation("192.0.2.21") is False
        # Third violation - should trigger block
        assert service.record_violation("192.0.2.21") is True

    def test_violations_tracked_separately(self):
        """Test that violations are tracked per IP."""
        service = IPBlockService(
            redis_url=None,
            auto_block_threshold=2,
            auto_block_duration=3600,
        )

        assert service.record_violation("192.0.2.21") is False
        assert service.record_violation("192.0.2.22") is False

        # Check that neither is blocked (note: record_violation is sync)
        # The actual block happens via block_ip which would be called separately

    @pytest.mark.asyncio
    async def test_invalid_ip_address(self):
        """Test handling of invalid IP address."""
        service = IPBlockService(redis_url=None)
        result = await service.check_ip("not-an-ip")
        assert result.is_blocked is False

    def test_global_instance(self):
        """Test global instance getter/setter."""
        service = IPBlockService(redis_url=None)
        set_ip_block_service(service)

        assert get_ip_block_service() is service

    @pytest.mark.asyncio
    async def test_clear(self):
        """Test clearing service state."""
        service = IPBlockService(redis_url=None)
        service.record_violation("192.0.2.21")
        await service.block_ip("192.0.2.22", reason="test")

        service.clear()

        # Violations should be cleared
        assert service.record_violation("192.0.2.21") is False
        # Blocks should also be cleared (for in-memory store)
        blocked = await service.list_blocked()
        assert len(blocked) == 0
