"""Async database session management for BFF Service."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from bff_service.config import get_settings

# Global engine and session maker
_engine = None
_async_session_maker = None


def _create_engine():
    """Create the async database engine."""
    settings = get_settings()
    return create_async_engine(
        settings.database_url,
        echo=settings.log_level == "DEBUG",
        pool_size=5,
        max_overflow=10,
        pool_pre_ping=True,
    )


def get_engine():
    """Get or create the database engine."""
    global _engine
    if _engine is None:
        _engine = _create_engine()
    return _engine


def get_session_maker():
    """Get or create the session maker."""
    global _async_session_maker
    if _async_session_maker is None:
        _async_session_maker = async_sessionmaker(
            get_engine(),
            class_=AsyncSession,
            expire_on_commit=False,
        )
    return _async_session_maker


async def init_db() -> None:
    """Initialize the database connection.

    This function should be called on application startup.
    It verifies the database connection is working.
    """
    from sqlalchemy import text

    engine = get_engine()
    async with engine.connect() as conn:
        # Verify connection
        await conn.execute(text("SELECT 1"))

    # We don't create tables here - they're managed by migrations
    # This just ensures the connection is valid


async def close_db() -> None:
    """Close the database connection.

    This function should be called on application shutdown.
    """
    import asyncio

    global _engine, _async_session_maker
    if _engine is not None:
        try:
            # Add timeout to prevent hanging during dispose
            await asyncio.wait_for(_engine.dispose(), timeout=5.0)
        except (TimeoutError, Exception):
            # Log but don't raise - we're shutting down anyway
            pass
        _engine = None
        _async_session_maker = None


@asynccontextmanager
async def get_async_session() -> AsyncGenerator[AsyncSession, None]:
    """Get an async database session.

    Yields:
        AsyncSession: SQLAlchemy async session

    Example:
        async with get_async_session() as session:
            result = await session.execute(select(User))
    """
    session_maker = get_session_maker()
    async with session_maker() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


# Export async_session_maker as alias for get_session_maker()
# This provides backward compatibility
async_session_maker = get_session_maker


# Export for use in other modules
__all__ = [
    "get_engine",
    "get_session_maker",
    "async_session_maker",
    "get_async_session",
    "init_db",
    "close_db",
]
