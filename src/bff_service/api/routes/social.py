"""Social proxy routes for BFF API Gateway.

Proxies social requests to the Social Service and orchestrates
friend-content endpoints (decks, for-sale items) combining Social + Library.
"""

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Body, HTTPException, status
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel
from structlog import get_logger

from bff_service.api.dependencies import AuthCurrentUser
from bff_service.services.base_client import (
    ForbiddenError,
    InternalServiceError,
    NotFoundError,
    ServiceClientError,
)
from bff_service.services.library_client import LibraryServiceClient
from bff_service.services.social_client import SocialServiceClient

logger = get_logger(__name__)
router = APIRouter()


class ScanInviteRequest(BaseModel):
    code: str


def _service_error_to_response(exc: ServiceClientError) -> JSONResponse:
    """Map ServiceClientError to an HTTP response."""
    if isinstance(exc, NotFoundError):
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={"error": exc.message, "code": "NOT_FOUND"},
        )
    if isinstance(exc, ForbiddenError):
        return JSONResponse(
            status_code=status.HTTP_403_FORBIDDEN,
            content={"error": exc.message, "code": "FORBIDDEN"},
        )
    if isinstance(exc, InternalServiceError):
        return JSONResponse(
            status_code=status.HTTP_502_BAD_GATEWAY,
            content={"error": "Social service unavailable", "code": "SERVICE_ERROR"},
        )
    return JSONResponse(
        status_code=status.HTTP_502_BAD_GATEWAY,
        content={"error": exc.message, "code": "SERVICE_ERROR"},
    )


# ============================================================================
# Invite / QR
# ============================================================================


@router.get("/social/invite", summary="Get my invite code")
async def get_invite(user: AuthCurrentUser) -> Any:
    client = SocialServiceClient()
    try:
        return await client.get_invite(tenant_id=user.tenant_id, user_id=user.user_id)
    except ServiceClientError as exc:
        return _service_error_to_response(exc)
    finally:
        await client.close()


@router.post("/social/invite/regenerate", summary="Regenerate invite code")
async def regenerate_invite(user: AuthCurrentUser) -> Any:
    client = SocialServiceClient()
    try:
        return await client.regenerate_invite(
            tenant_id=user.tenant_id, user_id=user.user_id
        )
    except ServiceClientError as exc:
        return _service_error_to_response(exc)
    finally:
        await client.close()


@router.post("/social/invite/scan", summary="Scan invite code")
async def scan_invite(
    user: AuthCurrentUser,
    body: ScanInviteRequest = Body(...),
) -> Any:
    client = SocialServiceClient()
    try:
        return await client.scan_invite(
            code=body.code, tenant_id=user.tenant_id, user_id=user.user_id
        )
    except ServiceClientError as exc:
        return _service_error_to_response(exc)
    finally:
        await client.close()


# ============================================================================
# Friend Requests
# ============================================================================


@router.get("/social/requests/pending", summary="Get pending friend requests received")
async def get_pending_requests(user: AuthCurrentUser) -> Any:
    client = SocialServiceClient()
    try:
        return await client.get_pending_requests(
            tenant_id=user.tenant_id, user_id=user.user_id
        )
    except ServiceClientError as exc:
        return _service_error_to_response(exc)
    finally:
        await client.close()


@router.get("/social/requests/sent", summary="Get sent friend requests")
async def get_sent_requests(user: AuthCurrentUser) -> Any:
    client = SocialServiceClient()
    try:
        return await client.get_sent_requests(
            tenant_id=user.tenant_id, user_id=user.user_id
        )
    except ServiceClientError as exc:
        return _service_error_to_response(exc)
    finally:
        await client.close()


@router.post(
    "/social/requests/{sender_id}/accept",
    summary="Accept a friend request",
)
async def accept_request(sender_id: UUID, user: AuthCurrentUser) -> Any:
    client = SocialServiceClient()
    try:
        return await client.accept_request(
            sender_id=str(sender_id),
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
    except ServiceClientError as exc:
        return _service_error_to_response(exc)
    finally:
        await client.close()


@router.post(
    "/social/requests/{sender_id}/reject",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Reject a friend request",
)
async def reject_request(sender_id: UUID, user: AuthCurrentUser) -> Response:
    client = SocialServiceClient()
    try:
        await client.reject_request(
            sender_id=str(sender_id),
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    except ServiceClientError as exc:
        return _service_error_to_response(exc)
    finally:
        await client.close()


@router.delete(
    "/social/requests/{target_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Cancel a sent friend request",
)
async def cancel_request(target_id: UUID, user: AuthCurrentUser) -> Response:
    client = SocialServiceClient()
    try:
        await client.cancel_request(
            target_id=str(target_id),
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    except ServiceClientError as exc:
        return _service_error_to_response(exc)
    finally:
        await client.close()


# ============================================================================
# Friends
# ============================================================================


@router.get("/social/friends", summary="List friends")
async def list_friends(user: AuthCurrentUser) -> Any:
    client = SocialServiceClient()
    try:
        return await client.list_friends(
            tenant_id=user.tenant_id, user_id=user.user_id
        )
    except ServiceClientError as exc:
        return _service_error_to_response(exc)
    finally:
        await client.close()


@router.delete(
    "/social/friends/{friend_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a friend",
)
async def delete_friend(friend_id: UUID, user: AuthCurrentUser) -> Response:
    client = SocialServiceClient()
    try:
        await client.delete_friend(
            friend_id=str(friend_id),
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    except ServiceClientError as exc:
        return _service_error_to_response(exc)
    finally:
        await client.close()


@router.post("/social/friends/{target_id}/block", summary="Block a user")
async def block_user(target_id: UUID, user: AuthCurrentUser) -> Any:
    client = SocialServiceClient()
    try:
        return await client.block_user(
            target_id=str(target_id),
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
    except ServiceClientError as exc:
        return _service_error_to_response(exc)
    finally:
        await client.close()


@router.delete(
    "/social/friends/{target_id}/block",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Unblock a user",
)
async def unblock_user(target_id: UUID, user: AuthCurrentUser) -> Response:
    client = SocialServiceClient()
    try:
        await client.unblock_user(
            target_id=str(target_id),
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    except ServiceClientError as exc:
        return _service_error_to_response(exc)
    finally:
        await client.close()


@router.get("/social/friends/{friend_id}/profile", summary="Get friend's public profile")
async def get_friend_profile(friend_id: UUID, user: AuthCurrentUser) -> Any:
    client = SocialServiceClient()
    try:
        return await client.get_friend_profile(
            friend_id=str(friend_id),
            tenant_id=user.tenant_id,
            user_id=user.user_id,
        )
    except ServiceClientError as exc:
        return _service_error_to_response(exc)
    finally:
        await client.close()


# ============================================================================
# Orchestrated: friend content (BFF checks friendship, then calls Library)
# ============================================================================


@router.get(
    "/social/friends/{friend_id}/decks",
    summary="Get friend's visible decks",
)
async def get_friend_decks(friend_id: UUID, user: AuthCurrentUser) -> Any:
    """Returns visible decks of a friend.

    Checks friendship via Social Service internal endpoint, then fetches
    decks from Library Service filtered by is_visible=true.
    """
    social = SocialServiceClient()
    library = LibraryServiceClient()
    try:
        are_friends = await social.check_friendship(
            user_a=user.user_id, user_b=str(friend_id)
        )
        if not are_friends:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="No tienes permiso para ver los mazos de este usuario",
            )

        return await library.list_decks(
            is_visible=True,
            tenant_id=user.tenant_id,
            user_id=str(friend_id),
        )
    except HTTPException:
        raise
    except ServiceClientError as exc:
        return _service_error_to_response(exc)
    finally:
        await social.close()
        await library.close()


@router.get(
    "/social/friends/{friend_id}/for-sale",
    summary="Get friend's items for sale",
)
async def get_friend_for_sale(friend_id: UUID, user: AuthCurrentUser) -> Any:
    """Returns library items marked for sale by a friend.

    Checks friendship via Social Service internal endpoint, then fetches
    items from Library Service filtered by is_for_sale=true.
    """
    social = SocialServiceClient()
    library = LibraryServiceClient()
    try:
        are_friends = await social.check_friendship(
            user_a=user.user_id, user_b=str(friend_id)
        )
        if not are_friends:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="No tienes permiso para ver las cartas en venta de este usuario",
            )

        return await library.list_items(
            is_for_sale=True,
            tenant_id=user.tenant_id,
            user_id=str(friend_id),
        )
    except HTTPException:
        raise
    except ServiceClientError as exc:
        return _service_error_to_response(exc)
    finally:
        await social.close()
        await library.close()
