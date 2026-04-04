"""SQLAlchemy models for BFF Service.

Modelos compartidos (AuthUser, Tenant, UserRole, TokenType) se importan
de mtcg_common. Este módulo contiene modelos propios del BFF.
"""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import Boolean, DateTime, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from mtcg_common.db.models import Base


def utc_now() -> datetime:
    """Return current UTC datetime (timezone-aware)."""
    return datetime.now(UTC)


__all__ = [
    "Base",
    "AuditLog",
]


class AuditLog(Base):
    """General audit log for BFF service events.

    Provides persistent audit trail for all important service events including:
    - Workflow events (item CRUD, location management)
    - Security events (permission denials, suspicious activity)

    Maps to: audit_log
    """

    __tablename__ = "audit_log"

    # Primary key
    id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, default=uuid4
    )

    # Service identification
    service_name: Mapped[str] = mapped_column(
        String(100), nullable=False, default="bff-service"
    )

    # Event details
    event_type: Mapped[str] = mapped_column(
        String(100), nullable=False
    )
    event_category: Mapped[str] = mapped_column(
        String(50), nullable=False
    )
    success: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    # Context
    tenant_id: Mapped[str] = mapped_column(String(255), nullable=False)
    user_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))

    # Request info
    request_id: Mapped[str | None] = mapped_column(String(100))
    correlation_id: Mapped[str | None] = mapped_column(String(100))
    ip_address: Mapped[str | None] = mapped_column(String(45))
    user_agent: Mapped[str | None] = mapped_column(String(500))

    # Event details
    details: Mapped[dict | None] = mapped_column(JSONB)
    error_message: Mapped[str | None] = mapped_column(Text)

    # Timestamps
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: utc_now() + timedelta(days=90),
    )
