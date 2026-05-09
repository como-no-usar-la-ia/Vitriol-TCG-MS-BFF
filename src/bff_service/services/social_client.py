"""Social Service client.

Provides HTTP client for communicating with the Social Service.
Handles friend requests, invitations, and friendship management.
"""

from typing import Any
from uuid import UUID

from structlog import get_logger

from bff_service.config import get_settings
from bff_service.services.base_client import BaseServiceClient

logger = get_logger(__name__)


class SocialServiceClient(BaseServiceClient):
    """HTTP client for Social Service."""

    def __init__(self) -> None:
        """Initialize Social Service client."""
        settings = get_settings()
        super().__init__(
            base_url=settings.social_service_url,
            service_name="social",
        )

    # ========================================================================
    # Invite / QR
    # ========================================================================

    async def get_invite(
        self,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Get my invite code."""
        return await self.get(  # type: ignore[no-any-return]
            "/api/v1/social/invite",
            tenant_id=tenant_id,
            user_id=user_id,
        )

    async def regenerate_invite(
        self,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Regenerate invite code (invalidates previous one)."""
        return await self.post(  # type: ignore[no-any-return]
            "/api/v1/social/invite/regenerate",
            tenant_id=tenant_id,
            user_id=user_id,
        )

    async def scan_invite(
        self,
        code: str,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Scan invite code — returns profile and sends friend request."""
        return await self.post(  # type: ignore[no-any-return]
            "/api/v1/social/invite/scan",
            tenant_id=tenant_id,
            user_id=user_id,
            json_data={"code": code},
        )

    # ========================================================================
    # Friend Requests
    # ========================================================================

    async def get_pending_requests(
        self,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> list[dict[str, Any]]:
        """Get pending friend requests received by the user."""
        return await self.get(  # type: ignore[no-any-return]
            "/api/v1/social/requests/pending",
            tenant_id=tenant_id,
            user_id=user_id,
        )

    async def get_sent_requests(
        self,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> list[dict[str, Any]]:
        """Get pending friend requests sent by the user."""
        return await self.get(  # type: ignore[no-any-return]
            "/api/v1/social/requests/sent",
            tenant_id=tenant_id,
            user_id=user_id,
        )

    async def accept_request(
        self,
        sender_id: str,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Accept a friend request."""
        return await self.post(  # type: ignore[no-any-return]
            f"/api/v1/social/requests/{sender_id}/accept",
            tenant_id=tenant_id,
            user_id=user_id,
        )

    async def reject_request(
        self,
        sender_id: str,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> None:
        """Reject a friend request."""
        await self.post(
            f"/api/v1/social/requests/{sender_id}/reject",
            tenant_id=tenant_id,
            user_id=user_id,
        )

    async def cancel_request(
        self,
        target_id: str,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> None:
        """Cancel a sent friend request."""
        await self.delete(
            f"/api/v1/social/requests/{target_id}",
            tenant_id=tenant_id,
            user_id=user_id,
        )

    # ========================================================================
    # Friends
    # ========================================================================

    async def list_friends(
        self,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> list[dict[str, Any]]:
        """List accepted friends."""
        return await self.get(  # type: ignore[no-any-return]
            "/api/v1/social/friends",
            tenant_id=tenant_id,
            user_id=user_id,
        )

    async def delete_friend(
        self,
        friend_id: str,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> None:
        """Remove a friend."""
        await self.delete(
            f"/api/v1/social/friends/{friend_id}",
            tenant_id=tenant_id,
            user_id=user_id,
        )

    async def block_user(
        self,
        target_id: str,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Block a user."""
        return await self.post(  # type: ignore[no-any-return]
            f"/api/v1/social/friends/{target_id}/block",
            tenant_id=tenant_id,
            user_id=user_id,
        )

    async def unblock_user(
        self,
        target_id: str,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> None:
        """Unblock a user."""
        await self.delete(
            f"/api/v1/social/friends/{target_id}/block",
            tenant_id=tenant_id,
            user_id=user_id,
        )

    async def get_friend_profile(
        self,
        friend_id: str,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Get a friend's public profile."""
        return await self.get(  # type: ignore[no-any-return]
            f"/api/v1/social/friends/{friend_id}/profile",
            tenant_id=tenant_id,
            user_id=user_id,
        )

    # ========================================================================
    # Internal (BFF → Social)
    # ========================================================================

    async def check_friendship(
        self,
        user_a: str,
        user_b: str,
    ) -> bool:
        """Check if two users are friends. Uses internal endpoint."""
        result: dict[str, Any] = await self.get(
            "/internal/friends/check",
            params={"user_a": user_a, "user_b": user_b},
        )
        return bool(result.get("are_friends", False))


__all__ = ["SocialServiceClient"]
