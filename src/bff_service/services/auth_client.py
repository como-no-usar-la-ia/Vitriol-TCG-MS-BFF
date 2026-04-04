"""HTTP client for Auth Service.

Cliente para delegar operaciones de autenticación al Auth Service.
El BFF solo hace validación local de JWT (misma secret key).
Este client se usa para operaciones que requieren comunicación con el Auth Service
(e.g., validar tokens remotamente, obtener info de usuario).
"""

from typing import Any
from uuid import UUID

from bff_service.config import get_settings
from bff_service.services.base_client import BaseServiceClient


class AuthServiceClient(BaseServiceClient):
    """HTTP client for Auth Service.

    Extiende BaseServiceClient para comunicarse con el microservicio de Auth.
    """

    def __init__(self) -> None:
        """Initialize Auth Service client."""
        settings = get_settings()
        super().__init__(
            base_url=settings.auth_service_url,
            service_name="auth",
        )

    async def get_user_profile(
        self,
        user_id: UUID | str,
        *,
        tenant_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Obtener perfil de usuario del Auth Service.

        Args:
            user_id: ID del usuario
            tenant_id: Tenant ID para header de contexto

        Returns:
            Perfil del usuario
        """
        return await self.get(
            "/api/v1/auth/me",
            tenant_id=tenant_id,
            user_id=user_id,
        )

    async def validate_token_remotely(
        self,
        token: str,
        *,
        tenant_id: UUID | str | None = None,
        user_id: UUID | str | None = None,
    ) -> dict[str, Any]:
        """Validar token JWT remotamente contra el Auth Service.

        Útil cuando se necesita verificación inmediata de revocación.

        Args:
            token: JWT access token
            tenant_id: Tenant ID para header de contexto
            user_id: User ID para header de contexto

        Returns:
            Datos del token validado
        """
        return await self.get(
            "/api/v1/auth/me",
            tenant_id=tenant_id,
            user_id=user_id,
            headers={"Authorization": f"Bearer {token}"},
        )

    async def health(self) -> dict[str, Any]:
        """Verificar health del Auth Service.

        Returns:
            Health check response
        """
        return await self.get("/health")
