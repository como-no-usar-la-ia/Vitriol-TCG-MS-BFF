"""Tests para el servicio de email."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bff_service.config import Settings
from bff_service.services.email_service import (
    ResendEmailBackend,
    SMTPEmailBackend,
    get_email_service,
)


def _make_settings(**overrides) -> Settings:
    """Crea un Settings con valores mínimos para tests."""
    base = {
        "BFF_DATABASE_URL": "postgresql+asyncpg://u:p@localhost/db",
        "BFF_JWT_SECRET_KEY": "a-very-long-secret-key-for-testing-purposes-only",
        "EMAIL_PROVIDER": "smtp",
        "EMAIL_FROM": "correo-redactado@example.invalid",
        "EMAIL_SMTP_HOST": "localhost",
        "EMAIL_SMTP_PORT": "1025",
        "FRONTEND_BASE_URL": "http://localhost:3000",
    }
    base.update({k.upper(): v for k, v in overrides.items()})

    import os
    old = {k: os.environ.get(k) for k in base}
    for k, v in base.items():
        os.environ[k] = str(v)

    Settings.model_rebuild()
    settings = Settings()

    for k, v in old.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v

    return settings


class TestGetEmailService:
    def test_returns_smtp_backend_by_default(self):
        settings = _make_settings(email_provider="smtp")
        service = get_email_service(settings)
        assert isinstance(service, SMTPEmailBackend)

    def test_returns_resend_backend_when_configured(self):
        settings = _make_settings(email_provider="resend", resend_api_key="re_test_key")
        service = get_email_service(settings)
        assert isinstance(service, ResendEmailBackend)


class TestSMTPEmailBackend:
    @pytest.mark.asyncio
    async def test_send_password_reset_calls_smtp(self):
        settings = _make_settings()
        service = SMTPEmailBackend(settings)

        with patch("bff_service.services.email_service._send_smtp") as mock_smtp:
            with patch("asyncio.to_thread", new_callable=AsyncMock) as mock_thread:
                mock_thread.side_effect = lambda fn, **kwargs: None
                await service.send_password_reset("user@example.com", "test-token-123")
                mock_thread.assert_called_once()

    @pytest.mark.asyncio
    async def test_send_email_verification_calls_smtp(self):
        settings = _make_settings()
        service = SMTPEmailBackend(settings)

        with patch("asyncio.to_thread", new_callable=AsyncMock) as mock_thread:
            mock_thread.side_effect = lambda fn, **kwargs: None
            await service.send_email_verification("user@example.com", "verify-token-456")
            mock_thread.assert_called_once()

    @pytest.mark.asyncio
    async def test_reset_url_contains_token(self):
        settings = _make_settings(frontend_base_url="http://localhost:3000")
        service = SMTPEmailBackend(settings)

        sent_html = []

        async def capture(*args, **kwargs):
            pass

        with patch.object(service, "_send", new_callable=AsyncMock) as mock_send:
            await service.send_password_reset("user@example.com", "my-token")
            call_kwargs = mock_send.call_args[1]
            assert "my-token" in call_kwargs["html"]
            assert "http://localhost:3000/reset-password" in call_kwargs["html"]

    @pytest.mark.asyncio
    async def test_verify_url_contains_token(self):
        settings = _make_settings(frontend_base_url="http://localhost:3000")
        service = SMTPEmailBackend(settings)

        with patch.object(service, "_send", new_callable=AsyncMock) as mock_send:
            await service.send_email_verification("user@example.com", "verify-tok")
            call_kwargs = mock_send.call_args[1]
            assert "verify-tok" in call_kwargs["html"]
            assert "http://localhost:3000/verify-email" in call_kwargs["html"]


class TestResendEmailBackend:
    @pytest.mark.asyncio
    async def test_send_calls_resend_api(self):
        settings = _make_settings(email_provider="resend", resend_api_key="__REDACTADO_RESEND_API_KEY__")
        service = ResendEmailBackend(settings)

        mock_response = MagicMock()
        mock_response.raise_for_status = MagicMock()

        with patch("httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.post = AsyncMock(return_value=mock_response)
            mock_client_cls.return_value = mock_client

            await service.send_password_reset("user@example.com", "tok")

            mock_client.post.assert_called_once()
            call_kwargs = mock_client.post.call_args
            assert "api.resend.com" in call_kwargs[0][0]
            assert call_kwargs[1]["headers"]["Authorization"] == "Bearer __REDACTADO_RESEND_API_KEY__"
