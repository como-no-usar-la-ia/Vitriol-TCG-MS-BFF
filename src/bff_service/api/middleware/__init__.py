"""Middleware package for BFF Service."""

from bff_service.api.middleware.auth import add_auth_middleware

__all__ = ["add_auth_middleware"]
