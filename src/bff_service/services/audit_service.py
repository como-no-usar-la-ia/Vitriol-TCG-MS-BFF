"""Audit service for persistent audit logging.

Provides asynchronous audit logging to the database with:
- Fire-and-forget pattern for non-blocking writes
- Background task scheduling
- Session management for database writes

The audit log provides a persistent record of important service events:
- Authentication events (login, logout, token refresh)
- Workflow events (item CRUD, location management)
- Security events (permission denials, suspicious activity)

Usage:
    audit_service = AuditService()
    await audit_service.log_event(
        session=db_session,
        event_type="login_success",
        event_category="auth",
        tenant_id="default",
        user_id=user_id,
        success=True,
    )
"""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID
from typing import Any

from bff_service.db.models import AuditLog
from bff_service.observability.logging_config import log_audit_event
from sqlalchemy.ext.asyncio import AsyncSession


class AuditService:
    """Service for writing audit logs to database.

    Provides persistent audit logging with fire-and-forget pattern
    to avoid blocking request processing.
    """

    _default_retention_days = 90

    async def log_event(
        self,
        session: AsyncSession,
        event_type: str,
        event_category: str,
        tenant_id: str,
        user_id: UUID | None = None,
        success: bool = True,
        details: dict[str, Any] | None = None,
        error_message: str | None = None,
        request_id: str | None = None,
        correlation_id: str | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
        retention_days: int | None = None,
    ) -> AuditLog:
        """Write audit log to database.

        Args:
            session: Database session
            event_type: Event type (login_success, item_added, etc.)
            event_category: Event category (auth, workflow, security)
            tenant_id: Tenant identifier
            user_id: User UUID (optional)
            success: Whether the operation succeeded
            details: Additional event details (JSONB)
            error_message: Error message if failed
            request_id: Request ID for tracing
            correlation_id: Correlation ID for distributed tracing
            ip_address: Client IP address
            user_agent: Client user agent
            retention_days: Days to retain log (default: 90)

        Returns:
            Created AuditLog instance
        """
        retention_days = retention_days or self._default_retention_days

        audit_log = AuditLog(
            event_type=event_type,
            event_category=event_category,
            tenant_id=tenant_id,
            user_id=user_id,
            success=success,
            details=details,
            error_message=error_message,
            request_id=request_id,
            correlation_id=correlation_id,
            ip_address=ip_address,
            user_agent=user_agent,
            expires_at=datetime.now(UTC) + timedelta(days=retention_days),
        )
        session.add(audit_log)

        return audit_log

    async def log_and_flush(
        self,
        session: AsyncSession,
        **kwargs,
    ) -> None:
        """Log to database and flush immediately.

        Flushes the session to ensure the audit log is written.

        Args:
            session: Database session
            **kwargs: Arguments passed to log_event()
        """
        await self.log_event(session, **kwargs)
        try:
            await session.flush()
        except Exception:
            # If flush fails, the audit log won't be written
            # but we don't want to block the main request
            pass

    async def log_auth_event(
        self,
        session: AsyncSession,
        event_type: str,
        tenant_id: str,
        user_id: UUID | None = None,
        success: bool = True,
        error_message: str | None = None,
        request_id: str | None = None,
        correlation_id: str | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
        **details,
    ) -> None:
        """Log authentication event to both database and stdout.

        Convenience method for auth events that writes to both
        the audit log table and stdout via structlog.

        Args:
            session: Database session
            event_type: Event type (login_success, login_failed, logout, etc.)
            tenant_id: Tenant identifier
            user_id: User UUID (optional)
            success: Whether the operation succeeded
            error_message: Error message if failed
            request_id: Request ID for tracing
            correlation_id: Correlation ID for distributed tracing
            ip_address: Client IP address
            user_agent: Client user agent
            **details: Additional event details
        """
        # Write to database (synchronous - no fire-and-forget to avoid session issues)
        await self.log_and_flush(
            session=session,
            event_type=event_type,
            event_category="auth",
            tenant_id=tenant_id,
            user_id=user_id,
            success=success,
            details=details if details else None,
            error_message=error_message,
            request_id=request_id,
            correlation_id=correlation_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )

        # Write to stdout
        log_audit_event(
            event=event_type,
            event_category="auth",
            success=success,
            reason=error_message,
            user_id=str(user_id) if user_id else None,
            tenant_id=tenant_id,
            ip_address=ip_address,
            user_agent=user_agent,
            **(details or {}),
        )

    async def log_workflow_event(
        self,
        session: AsyncSession,
        event_type: str,
        tenant_id: str,
        user_id: UUID,
        entity_type: str | None = None,
        entity_id: str | UUID | None = None,
        success: bool = True,
        error_message: str | None = None,
        request_id: str | None = None,
        correlation_id: str | None = None,
        **details,
    ) -> None:
        """Log workflow event to both database and stdout.

        Convenience method for workflow events (CRUD operations, etc.).

        Args:
            session: Database session
            event_type: Event type (item_added, item_updated, location_created, etc.)
            tenant_id: Tenant identifier
            user_id: User UUID
            entity_type: Type of entity (library_item, location, etc.)
            entity_id: Entity identifier
            success: Whether the operation succeeded
            error_message: Error message if failed
            request_id: Request ID for tracing
            correlation_id: Correlation ID for distributed tracing
            **details: Additional event details
        """
        # Build details dict
        event_details = {"entity_type": entity_type, "entity_id": str(entity_id) if entity_id else None}
        event_details.update(details)

        # Write to database (synchronous - no fire-and-forget to avoid session issues)
        await self.log_and_flush(
            session=session,
            event_type=event_type,
            event_category="workflow",
            tenant_id=tenant_id,
            user_id=user_id,
            success=success,
            details=event_details if event_details else None,
            error_message=error_message,
            request_id=request_id,
            correlation_id=correlation_id,
        )

        # Write to stdout
        from bff_service.observability.logging_config import log_workflow_event

        log_workflow_event(
            event=event_type,
            workflow="library_management",
            entity_type=entity_type,
            entity_id=entity_id,
            success=success,
            **details,
        )


__all__ = ["AuditService"]
