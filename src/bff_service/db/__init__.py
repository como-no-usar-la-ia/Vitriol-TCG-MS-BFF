"""Database package for BFF Service."""

# Re-export modelos compartidos desde mtcg_common
# Modelos propios del BFF
from bff_service.db.models import AuditLog
from bff_service.db.session import (
    async_session_maker,
    close_db,
    get_async_session,
    get_engine,
    get_session_maker,
    init_db,
)
from mtcg_common.db.models import AuthUser, Base, Tenant, TokenType, UserRole

__all__ = [
    # Modelos compartidos (de mtcg_common)
    "AuthUser",
    "Tenant",
    "UserRole",
    "TokenType",
    "Base",
    # Modelos propios del BFF
    "AuditLog",
    # Session management
    "async_session_maker",
    "get_async_session",
    "get_engine",
    "get_session_maker",
    "init_db",
    "close_db",
]
