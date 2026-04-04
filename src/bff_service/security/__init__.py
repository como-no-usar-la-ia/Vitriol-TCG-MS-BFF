"""Security package for BFF Service.

JWT validation para el gateway (token creation en Auth Service).
"""

from bff_service.security.jwt import JWTService

__all__ = ["JWTService"]
