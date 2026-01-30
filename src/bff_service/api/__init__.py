"""API routes and middleware for BFF Service."""

from bff_service.api.routes.health import router as health_router

__all__ = ["health_router"]
