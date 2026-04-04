"""API route handlers."""

from bff_service.api.routes.batch import router as batch_router
from bff_service.api.routes.health import router as health_router

__all__ = ["health_router", "batch_router"]
