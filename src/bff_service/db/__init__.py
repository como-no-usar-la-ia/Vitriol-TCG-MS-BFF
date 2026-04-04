"""Database package for BFF Service."""

# Re-export modelos compartidos desde mtcg_common
from mtcg_common.db.models import AuthUser, Base, Tenant, TokenType, UserRole

# Modelos propios del BFF (eventualmente se mueven al Auth Service)
from bff_service.db.models import (
    AuthAuditLog,
    AuthOneTimeToken,
    AuthRefreshToken,
    AuditLog,
)
from bff_service.db.session import (
    async_session_maker,
    close_db,
    get_async_session,
    get_engine,
    get_session_maker,
    init_db,
)

__all__ = [
    # Modelos compartidos (de mtcg_common)
    "AuthUser",
    "Tenant",
    "UserRole",
    "TokenType",
    "Base",
    # Modelos propios del BFF
    "AuthRefreshToken",
    "AuthOneTimeToken",
    "AuthAuditLog",
    "AuditLog",
    # Session management
    "async_session_maker",
    "get_async_session",
    "get_engine",
    "get_session_maker",
    "init_db",
    "close_db",
]
