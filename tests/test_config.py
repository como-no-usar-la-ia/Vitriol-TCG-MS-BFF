"""Tests para la configuración del BFF."""

import pytest

from bff_service.config import Settings


@pytest.fixture
def env_testing(monkeypatch: pytest.MonkeyPatch) -> None:
    """Entorno hermético: sin .env ni secretos heredados del shell."""
    monkeypatch.setenv("ENVIRONMENT", "testing")
    monkeypatch.delenv("BFF_INTERNAL_API_SECRET", raising=False)
    monkeypatch.delenv("INTERNAL_API_SECRET", raising=False)


class TestInternalApiSecret:
    """El shared secret inter-servicio se lee sin prefijo (VIT-88).

    La convención del proyecto inyecta INTERNAL_API_SECRET (sin prefijo) en
    los contenedores — mismo patrón que social_service/config.py (VIT-83).
    Sin override, pydantic solo buscaría BFF_INTERNAL_API_SECRET y el BFF
    saldría a producción sin X-Internal-Token.
    """

    def test_lee_internal_api_secret_sin_prefijo(
        self, env_testing: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("INTERNAL_API_SECRET", "shared-secret-prod")

        settings = Settings(_env_file=None)

        assert settings.internal_api_secret == "shared-secret-prod"

    def test_bff_internal_api_secret_tiene_precedencia(
        self, env_testing: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("BFF_INTERNAL_API_SECRET", "__REDACTADO_BFF_INTERNAL_API_SECRET__")
        monkeypatch.setenv("INTERNAL_API_SECRET", "__REDACTADO_INTERNAL_API_SECRET__")

        settings = Settings(_env_file=None)

        assert settings.internal_api_secret == "__REDACTADO_BFF_INTERNAL_API_SECRET__"

    def test_vacio_si_no_hay_ninguna_variable(
        self, env_testing: None
    ) -> None:
        settings = Settings(_env_file=None)

        assert settings.internal_api_secret == ""
