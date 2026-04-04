"""Tests for audit service."""

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID

import pytest

from bff_service.services.audit_service import AuditService


@pytest.fixture
def audit_service() -> AuditService:
    """Crear instancia de AuditService."""
    return AuditService()


@pytest.fixture
def mock_session():
    """Crear mock de AsyncSession."""
    session = MagicMock()
    session.add = MagicMock()
    session.flush = AsyncMock()
    return session


SAMPLE_TENANT_ID = "00000000-0000-0000-0000-000000000001"
SAMPLE_USER_ID = UUID("00000000-0000-0000-0000-000000000002")


# ================================================================================
# log_event
# ================================================================================


class TestLogEvent:
    """Tests para log_event()."""

    @pytest.mark.asyncio
    async def test_log_event_creates_audit_log(
        self, audit_service: AuditService, mock_session
    ) -> None:
        """log_event agrega AuditLog a la sesión con campos correctos."""
        result = await audit_service.log_event(
            session=mock_session,
            event_type="login_success",
            event_category="auth",
            tenant_id=SAMPLE_TENANT_ID,
            user_id=SAMPLE_USER_ID,
            success=True,
        )

        mock_session.add.assert_called_once()
        audit_log = mock_session.add.call_args[0][0]

        assert audit_log.event_type == "login_success"
        assert audit_log.event_category == "auth"
        assert audit_log.tenant_id == SAMPLE_TENANT_ID
        assert audit_log.user_id == SAMPLE_USER_ID
        assert audit_log.success is True

    @pytest.mark.asyncio
    async def test_log_event_returns_audit_log(
        self, audit_service: AuditService, mock_session
    ) -> None:
        """log_event retorna la instancia creada."""
        result = await audit_service.log_event(
            session=mock_session,
            event_type="item_added",
            event_category="workflow",
            tenant_id=SAMPLE_TENANT_ID,
        )

        assert result is not None
        assert result.event_type == "item_added"
        assert result.event_category == "workflow"

    @pytest.mark.asyncio
    async def test_log_event_with_details(
        self, audit_service: AuditService, mock_session
    ) -> None:
        """log_event persiste detalles adicionales como JSON."""
        details = {"ip": "192.0.2.18", "method": "POST"}

        result = await audit_service.log_event(
            session=mock_session,
            event_type="item_added",
            event_category="workflow",
            tenant_id=SAMPLE_TENANT_ID,
            details=details,
        )

        assert result.details == details

    @pytest.mark.asyncio
    async def test_log_event_with_error_message(
        self, audit_service: AuditService, mock_session
    ) -> None:
        """log_event persiste error_message cuando se provee."""
        result = await audit_service.log_event(
            session=mock_session,
            event_type="login_failed",
            event_category="auth",
            tenant_id=SAMPLE_TENANT_ID,
            success=False,
            error_message="Invalid credentials",
        )

        assert result.success is False
        assert result.error_message == "Invalid credentials"

    @pytest.mark.asyncio
    async def test_log_event_with_request_context(
        self, audit_service: AuditService, mock_session
    ) -> None:
        """log_event persiste request_id, correlation_id, ip, user_agent."""
        result = await audit_service.log_event(
            session=mock_session,
            event_type="item_deleted",
            event_category="workflow",
            tenant_id=SAMPLE_TENANT_ID,
            request_id="req-123",
            correlation_id="corr-456",
            ip_address="192.0.2.2",
            user_agent="Mozilla/5.0",
        )

        assert result.request_id == "req-123"
        assert result.correlation_id == "corr-456"
        assert result.ip_address == "192.0.2.2"
        assert result.user_agent == "Mozilla/5.0"

    @pytest.mark.asyncio
    async def test_log_event_default_retention(
        self, audit_service: AuditService, mock_session
    ) -> None:
        """log_event usa 90 días de retención por defecto."""
        before = datetime.now(UTC)

        result = await audit_service.log_event(
            session=mock_session,
            event_type="test_event",
            event_category="test",
            tenant_id=SAMPLE_TENANT_ID,
        )

        after = datetime.now(UTC)
        assert result.expires_at > before + timedelta(days=89)
        assert result.expires_at < after + timedelta(days=91)

    @pytest.mark.asyncio
    async def test_log_event_custom_retention(
        self, audit_service: AuditService, mock_session
    ) -> None:
        """log_event respeta retention_days custom."""
        result = await audit_service.log_event(
            session=mock_session,
            event_type="test_event",
            event_category="test",
            tenant_id=SAMPLE_TENANT_ID,
            retention_days=30,
        )

        before = datetime.now(UTC) + timedelta(days=29)
        after = datetime.now(UTC) + timedelta(days=31)
        assert result.expires_at > before
        assert result.expires_at < after

    @pytest.mark.asyncio
    async def test_log_event_without_optional_fields(
        self, audit_service: AuditService, mock_session
    ) -> None:
        """log_event funciona sin campos opcionales."""
        result = await audit_service.log_event(
            session=mock_session,
            event_type="test_event",
            event_category="test",
            tenant_id=SAMPLE_TENANT_ID,
        )

        assert result.user_id is None
        assert result.details is None
        assert result.error_message is None
        assert result.request_id is None
        assert result.correlation_id is None
        assert result.ip_address is None
        assert result.user_agent is None


# ================================================================================
# log_and_flush
# ================================================================================


class TestLogAndFlush:
    """Tests para log_and_flush()."""

    @pytest.mark.asyncio
    async def test_log_and_flush_calls_log_and_flush(
        self, audit_service: AuditService, mock_session
    ) -> None:
        """log_and_flush escribe el log y hace flush de la sesión."""
        await audit_service.log_and_flush(
            session=mock_session,
            event_type="login_success",
            event_category="auth",
            tenant_id=SAMPLE_TENANT_ID,
        )

        mock_session.add.assert_called_once()
        mock_session.flush.assert_called_once()

    @pytest.mark.asyncio
    async def test_log_and_flush_swallows_flush_error(
        self, audit_service: AuditService, mock_session
    ) -> None:
        """Si flush falla, log_and_flush no propaga la excepción."""
        mock_session.flush.side_effect = Exception("DB connection lost")

        # No debe lanzar excepción
        await audit_service.log_and_flush(
            session=mock_session,
            event_type="login_success",
            event_category="auth",
            tenant_id=SAMPLE_TENANT_ID,
        )

        mock_session.add.assert_called_once()
        mock_session.flush.assert_called_once()


# ================================================================================
# log_auth_event
# ================================================================================


class TestLogAuthEvent:
    """Tests para log_auth_event()."""

    @pytest.mark.asyncio
    async def test_log_auth_event_success(
        self, audit_service: AuditService, mock_session
    ) -> None:
        """Log de evento auth exitoso con categoría correcta."""
        with patch("bff_service.services.audit_service.log_audit_event"):
            await audit_service.log_auth_event(
                session=mock_session,
                event_type="login_success",
                tenant_id=SAMPLE_TENANT_ID,
                user_id=SAMPLE_USER_ID,
                success=True,
            )

        # Verifica que se creó el log con categoría "auth"
        audit_log = mock_session.add.call_args[0][0]
        assert audit_log.event_category == "auth"
        assert audit_log.event_type == "login_success"
        assert audit_log.success is True

    @pytest.mark.asyncio
    async def test_log_auth_event_failure(
        self, audit_service: AuditService, mock_session
    ) -> None:
        """Log de evento auth fallido con error_message."""
        with patch("bff_service.services.audit_service.log_audit_event"):
            await audit_service.log_auth_event(
                session=mock_session,
                event_type="login_failed",
                tenant_id=SAMPLE_TENANT_ID,
                success=False,
                error_message="Invalid password",
            )

        audit_log = mock_session.add.call_args[0][0]
        assert audit_log.success is False
        assert audit_log.error_message == "Invalid password"

    @pytest.mark.asyncio
    async def test_log_auth_event_passes_details(
        self, audit_service: AuditService, mock_session
    ) -> None:
        """Los kwargs extra se pasan como details."""
        with patch("bff_service.services.audit_service.log_audit_event"):
            await audit_service.log_auth_event(
                session=mock_session,
                event_type="login_success",
                tenant_id=SAMPLE_TENANT_ID,
                method="password",
                mfa_used=False,
            )

        audit_log = mock_session.add.call_args[0][0]
        assert audit_log.details == {"method": "password", "mfa_used": False}

    @pytest.mark.asyncio
    async def test_log_auth_event_calls_log_audit_event(
        self, audit_service: AuditService, mock_session
    ) -> None:
        """Verifica que llama a log_audit_event para stdout."""
        with patch(
            "bff_service.services.audit_service.log_audit_event"
        ) as mock_log:
            await audit_service.log_auth_event(
                session=mock_session,
                event_type="logout",
                tenant_id=SAMPLE_TENANT_ID,
                user_id=SAMPLE_USER_ID,
            )

            mock_log.assert_called_once()
            call_kwargs = mock_log.call_args.kwargs
            assert call_kwargs["event"] == "logout"
            assert call_kwargs["event_category"] == "auth"


# ================================================================================
# log_workflow_event
# ================================================================================


class TestLogWorkflowEvent:
    """Tests para log_workflow_event()."""

    @pytest.mark.asyncio
    async def test_log_workflow_event_success(
        self, audit_service: AuditService, mock_session
    ) -> None:
        """Log de evento workflow con entity_type y entity_id."""
        with patch(
            "bff_service.observability.logging_config.log_workflow_event"
        ) as mock_log_wf:
            await audit_service.log_workflow_event(
                session=mock_session,
                event_type="item_added",
                tenant_id=SAMPLE_TENANT_ID,
                user_id=SAMPLE_USER_ID,
                entity_type="library_item",
                entity_id="item-123",
            )

        audit_log = mock_session.add.call_args[0][0]
        assert audit_log.event_category == "workflow"
        assert audit_log.event_type == "item_added"
        assert audit_log.details["entity_type"] == "library_item"
        assert audit_log.details["entity_id"] == "item-123"

    @pytest.mark.asyncio
    async def test_log_workflow_event_includes_extra_details(
        self, audit_service: AuditService, mock_session
    ) -> None:
        """Los kwargs extra se mergean en details."""
        with patch(
            "bff_service.observability.logging_config.log_workflow_event"
        ) as mock_log_wf:
            await audit_service.log_workflow_event(
                session=mock_session,
                event_type="item_updated",
                tenant_id=SAMPLE_TENANT_ID,
                user_id=SAMPLE_USER_ID,
                entity_type="library_item",
                quantity_before=1,
                quantity_after=4,
            )

        audit_log = mock_session.add.call_args[0][0]
        assert audit_log.details["quantity_before"] == 1
        assert audit_log.details["quantity_after"] == 4

    @pytest.mark.asyncio
    async def test_log_workflow_event_calls_log_workflow_event(
        self, audit_service: AuditService, mock_session
    ) -> None:
        """Verifica que llama a log_workflow_event para stdout."""
        with patch(
            "bff_service.observability.logging_config.log_workflow_event"
        ) as mock_log_wf:
            await audit_service.log_workflow_event(
                session=mock_session,
                event_type="item_added",
                tenant_id=SAMPLE_TENANT_ID,
                user_id=SAMPLE_USER_ID,
                entity_type="library_item",
            )

            mock_log_wf.assert_called_once()
            call_kwargs = mock_log_wf.call_args.kwargs
            assert call_kwargs["event"] == "item_added"
            assert call_kwargs["entity_type"] == "library_item"

    @pytest.mark.asyncio
    async def test_log_workflow_event_failure(
        self, audit_service: AuditService, mock_session
    ) -> None:
        """Log de workflow con error."""
        with patch(
            "bff_service.observability.logging_config.log_workflow_event"
        ) as mock_log_wf:
            await audit_service.log_workflow_event(
                session=mock_session,
                event_type="item_delete_failed",
                tenant_id=SAMPLE_TENANT_ID,
                user_id=SAMPLE_USER_ID,
                success=False,
                error_message="Item not found",
            )

        audit_log = mock_session.add.call_args[0][0]
        assert audit_log.success is False
        assert audit_log.error_message == "Item not found"
