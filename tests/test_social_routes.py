"""Tests for BFF Social routes."""

import uuid
from collections.abc import Generator
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from bff_service.api.dependencies import get_current_user
from bff_service.main import create_app


@pytest.fixture
def test_app():
    app = create_app()
    yield app


@pytest.fixture
def client(test_app, mock_user) -> Generator[TestClient, None, None]:
    async def override_get_current_user():
        return mock_user

    test_app.dependency_overrides[get_current_user] = override_get_current_user
    with TestClient(test_app) as tc:
        yield tc
    test_app.dependency_overrides.clear()


INVITE_RESPONSE = {"code": "VIT-ABC123", "user_id": "u1", "is_active": True}
FRIENDSHIP_LIST = [{"user_id_1": "u1", "user_id_2": "u2", "status": "accepted"}]
FRIEND_PROFILE = {"full_name": "Bob", "avatar_id": "mercury", "total_decks": 3}


class TestSocialInviteRoutes:
    """Tests para /api/v1/social/invite*"""

    def test_get_invite(self, client):
        with patch(
            "bff_service.api.routes.social.SocialServiceClient"
        ) as MockClient:
            instance = MockClient.return_value
            instance.get_invite = AsyncMock(return_value=INVITE_RESPONSE)
            instance.close = AsyncMock()

            resp = client.get("/api/v1/social/invite")
            assert resp.status_code == 200
            assert resp.json()["code"] == "VIT-ABC123"

    def test_regenerate_invite(self, client):
        with patch(
            "bff_service.api.routes.social.SocialServiceClient"
        ) as MockClient:
            instance = MockClient.return_value
            instance.regenerate_invite = AsyncMock(return_value=INVITE_RESPONSE)
            instance.close = AsyncMock()

            resp = client.post("/api/v1/social/invite/regenerate")
            assert resp.status_code == 200

    def test_scan_invite(self, client):
        with patch(
            "bff_service.api.routes.social.SocialServiceClient"
        ) as MockClient:
            instance = MockClient.return_value
            instance.scan_invite = AsyncMock(
                return_value={"profile": FRIEND_PROFILE, "request_sent": True}
            )
            instance.close = AsyncMock()

            resp = client.post(
                "/api/v1/social/invite/scan", json={"code": "VIT-ABC123"}
            )
            assert resp.status_code == 200
            assert resp.json()["request_sent"] is True

    def test_get_invite_unauthorized(self, test_app):
        with TestClient(test_app) as unauth:
            resp = unauth.get("/api/v1/social/invite")
            assert resp.status_code == 401


class TestSocialRequestRoutes:
    """Tests para /api/v1/social/requests*"""

    def test_get_pending_requests(self, client):
        with patch(
            "bff_service.api.routes.social.SocialServiceClient"
        ) as MockClient:
            instance = MockClient.return_value
            instance.get_pending_requests = AsyncMock(return_value=FRIENDSHIP_LIST)
            instance.close = AsyncMock()

            resp = client.get("/api/v1/social/requests/pending")
            assert resp.status_code == 200
            assert isinstance(resp.json(), list)

    def test_accept_request(self, client):
        sender_id = str(uuid.uuid4())
        with patch(
            "bff_service.api.routes.social.SocialServiceClient"
        ) as MockClient:
            instance = MockClient.return_value
            instance.accept_request = AsyncMock(return_value={"status": "accepted"})
            instance.close = AsyncMock()

            resp = client.post(f"/api/v1/social/requests/{sender_id}/accept")
            assert resp.status_code == 200

    def test_reject_request(self, client):
        sender_id = str(uuid.uuid4())
        with patch(
            "bff_service.api.routes.social.SocialServiceClient"
        ) as MockClient:
            instance = MockClient.return_value
            instance.reject_request = AsyncMock(return_value=None)
            instance.close = AsyncMock()

            resp = client.post(f"/api/v1/social/requests/{sender_id}/reject")
            assert resp.status_code == 204

    def test_cancel_request(self, client):
        target_id = str(uuid.uuid4())
        with patch(
            "bff_service.api.routes.social.SocialServiceClient"
        ) as MockClient:
            instance = MockClient.return_value
            instance.cancel_request = AsyncMock(return_value=None)
            instance.close = AsyncMock()

            resp = client.delete(f"/api/v1/social/requests/{target_id}")
            assert resp.status_code == 204


class TestSocialFriendRoutes:
    """Tests para /api/v1/social/friends*"""

    def test_list_friends(self, client):
        with patch(
            "bff_service.api.routes.social.SocialServiceClient"
        ) as MockClient:
            instance = MockClient.return_value
            instance.list_friends = AsyncMock(return_value=FRIENDSHIP_LIST)
            instance.close = AsyncMock()

            resp = client.get("/api/v1/social/friends")
            assert resp.status_code == 200

    def test_delete_friend(self, client):
        friend_id = str(uuid.uuid4())
        with patch(
            "bff_service.api.routes.social.SocialServiceClient"
        ) as MockClient:
            instance = MockClient.return_value
            instance.delete_friend = AsyncMock(return_value=None)
            instance.close = AsyncMock()

            resp = client.delete(f"/api/v1/social/friends/{friend_id}")
            assert resp.status_code == 204

    def test_get_friend_profile(self, client):
        friend_id = str(uuid.uuid4())
        with patch(
            "bff_service.api.routes.social.SocialServiceClient"
        ) as MockClient:
            instance = MockClient.return_value
            instance.get_friend_profile = AsyncMock(return_value=FRIEND_PROFILE)
            instance.close = AsyncMock()

            resp = client.get(f"/api/v1/social/friends/{friend_id}/profile")
            assert resp.status_code == 200
            assert resp.json()["full_name"] == "Bob"


class TestSocialOrchestratedRoutes:
    """Tests para endpoints orquestados del BFF (check friendship + Library)."""

    def test_get_friend_decks_success(self, client):
        friend_id = str(uuid.uuid4())
        decks_response = {"items": [{"id": "deck-1", "name": "My Deck", "is_visible": True}], "total": 1}
        with (
            patch("bff_service.api.routes.social.SocialServiceClient") as MockSocial,
            patch("bff_service.api.routes.social.LibraryServiceClient") as MockLibrary,
        ):
            social_inst = MockSocial.return_value
            social_inst.check_friendship = AsyncMock(return_value=True)
            social_inst.close = AsyncMock()

            lib_inst = MockLibrary.return_value
            lib_inst.list_decks = AsyncMock(return_value=decks_response)
            lib_inst.close = AsyncMock()

            resp = client.get(f"/api/v1/social/friends/{friend_id}/decks")
            assert resp.status_code == 200
            assert resp.json()["total"] == 1

            # Verificar que se llamó con is_visible=True
            lib_inst.list_decks.assert_called_once()
            call_kwargs = lib_inst.list_decks.call_args.kwargs
            assert call_kwargs.get("is_visible") is True

    def test_get_friend_decks_not_friends(self, client):
        friend_id = str(uuid.uuid4())
        with (
            patch("bff_service.api.routes.social.SocialServiceClient") as MockSocial,
            patch("bff_service.api.routes.social.LibraryServiceClient") as MockLibrary,
        ):
            social_inst = MockSocial.return_value
            social_inst.check_friendship = AsyncMock(return_value=False)
            social_inst.close = AsyncMock()

            lib_inst = MockLibrary.return_value
            lib_inst.close = AsyncMock()

            resp = client.get(f"/api/v1/social/friends/{friend_id}/decks")
            assert resp.status_code == 403
            lib_inst.list_decks.assert_not_called()

    def test_get_friend_for_sale_success(self, client):
        friend_id = str(uuid.uuid4())
        items_response = {"items": [{"id": "item-1", "is_for_sale": True}], "total": 1, "page": 1, "limit": 50}
        with (
            patch("bff_service.api.routes.social.SocialServiceClient") as MockSocial,
            patch("bff_service.api.routes.social.LibraryServiceClient") as MockLibrary,
        ):
            social_inst = MockSocial.return_value
            social_inst.check_friendship = AsyncMock(return_value=True)
            social_inst.close = AsyncMock()

            lib_inst = MockLibrary.return_value
            lib_inst.list_items = AsyncMock(return_value=items_response)
            lib_inst.close = AsyncMock()

            resp = client.get(f"/api/v1/social/friends/{friend_id}/for-sale")
            assert resp.status_code == 200

            # Verificar que se llamó con is_for_sale=True
            lib_inst.list_items.assert_called_once()
            call_kwargs = lib_inst.list_items.call_args.kwargs
            assert call_kwargs.get("is_for_sale") is True

    def test_get_friend_for_sale_not_friends(self, client):
        friend_id = str(uuid.uuid4())
        with (
            patch("bff_service.api.routes.social.SocialServiceClient") as MockSocial,
            patch("bff_service.api.routes.social.LibraryServiceClient") as MockLibrary,
        ):
            social_inst = MockSocial.return_value
            social_inst.check_friendship = AsyncMock(return_value=False)
            social_inst.close = AsyncMock()

            lib_inst = MockLibrary.return_value
            lib_inst.close = AsyncMock()

            resp = client.get(f"/api/v1/social/friends/{friend_id}/for-sale")
            assert resp.status_code == 403
            lib_inst.list_items.assert_not_called()
