"""Tests for Social Service client."""

from unittest.mock import AsyncMock, patch

import pytest

from bff_service.services.social_client import SocialServiceClient


@pytest.fixture
def social_client() -> SocialServiceClient:
    return SocialServiceClient()


class TestSocialServiceClient:
    """Tests para SocialServiceClient."""

    # ------------------------------------------------------------------ #
    # Invite                                                               #
    # ------------------------------------------------------------------ #

    @pytest.mark.asyncio
    async def test_get_invite(self, social_client: SocialServiceClient) -> None:
        mock_response = {"code": "VIT-ABC123", "user_id": "user-1", "is_active": True}
        with patch.object(
            social_client, "_request", new=AsyncMock(return_value=mock_response)
        ) as mock_req:
            result = await social_client.get_invite(tenant_id="t1", user_id="u1")
            assert result["code"] == "VIT-ABC123"
            mock_req.assert_called_once()
            call_args = mock_req.call_args
            assert call_args.args[0] == "GET"
            assert "/invite" in call_args.args[1]

    @pytest.mark.asyncio
    async def test_regenerate_invite(self, social_client: SocialServiceClient) -> None:
        mock_response = {"code": "VIT-NEW456", "user_id": "user-1", "is_active": True}
        with patch.object(
            social_client, "_request", new=AsyncMock(return_value=mock_response)
        ) as mock_req:
            result = await social_client.regenerate_invite(tenant_id="t1", user_id="u1")
            assert result["code"] == "VIT-NEW456"
            assert mock_req.call_args.args[0] == "POST"

    @pytest.mark.asyncio
    async def test_scan_invite(self, social_client: SocialServiceClient) -> None:
        mock_response = {"profile": {"full_name": "Bob"}, "request_sent": True}
        with patch.object(
            social_client, "_request", new=AsyncMock(return_value=mock_response)
        ) as mock_req:
            result = await social_client.scan_invite(
                code="VIT-ABC123", tenant_id="t1", user_id="u1"
            )
            assert result["request_sent"] is True
            call_kwargs = mock_req.call_args.kwargs
            assert call_kwargs["json_data"] == {"code": "VIT-ABC123"}

    # ------------------------------------------------------------------ #
    # Requests                                                             #
    # ------------------------------------------------------------------ #

    @pytest.mark.asyncio
    async def test_get_pending_requests(
        self, social_client: SocialServiceClient
    ) -> None:
        mock_response = [{"user_id_1": "a", "user_id_2": "b", "status": "pending"}]
        with patch.object(
            social_client, "_request", new=AsyncMock(return_value=mock_response)
        ):
            result = await social_client.get_pending_requests(user_id="u1")
            assert len(result) == 1

    @pytest.mark.asyncio
    async def test_accept_request(self, social_client: SocialServiceClient) -> None:
        mock_response = {"status": "accepted"}
        with patch.object(
            social_client, "_request", new=AsyncMock(return_value=mock_response)
        ) as mock_req:
            result = await social_client.accept_request(
                sender_id="sender-uuid", user_id="u1"
            )
            assert result["status"] == "accepted"
            assert "accept" in mock_req.call_args.args[1]

    # ------------------------------------------------------------------ #
    # Friends                                                              #
    # ------------------------------------------------------------------ #

    @pytest.mark.asyncio
    async def test_list_friends(self, social_client: SocialServiceClient) -> None:
        mock_response = [{"user_id_1": "a", "user_id_2": "b", "status": "accepted"}]
        with patch.object(
            social_client, "_request", new=AsyncMock(return_value=mock_response)
        ):
            result = await social_client.list_friends(user_id="a")
            assert len(result) == 1

    @pytest.mark.asyncio
    async def test_check_friendship_true(
        self, social_client: SocialServiceClient
    ) -> None:
        with patch.object(
            social_client, "_request", new=AsyncMock(return_value={"are_friends": True})
        ) as mock_req:
            result = await social_client.check_friendship("user-a", "user-b")
            assert result is True
            call_kwargs = mock_req.call_args.kwargs
            assert call_kwargs["params"] == {"user_a": "user-a", "user_b": "user-b"}

    @pytest.mark.asyncio
    async def test_check_friendship_false(
        self, social_client: SocialServiceClient
    ) -> None:
        with patch.object(
            social_client,
            "_request",
            new=AsyncMock(return_value={"are_friends": False}),
        ):
            result = await social_client.check_friendship("user-a", "user-c")
            assert result is False
