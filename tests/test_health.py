"""Tests for health check endpoints."""

from unittest.mock import patch

from fastapi.testclient import TestClient

from bff_service.api.routes.health import ServiceHealth


def test_health_check(client: TestClient) -> None:
    """Test health check endpoint returns healthy status."""
    response = client.get("/health")
    assert response.status_code == 200

    data = response.json()
    assert data["status"] == "healthy"
    assert data["service"] == "bff-api-gateway"
    assert "version" in data
    assert "timestamp" in data


async def _fake_check_service(
    client, service_name, base_url, health_path="/health", timeout=2.0
) -> ServiceHealth:
    return ServiceHealth(name=service_name, status="healthy", latency_ms=1.0)


async def _fake_check_redis(redis_url, timeout=2.0) -> ServiceHealth:
    return ServiceHealth(name="redis", status="healthy", latency_ms=1.0)


def test_readiness_check(client: TestClient) -> None:
    """Test readiness check returns ready con downstreams mockeados (sin red)."""
    with (
        patch("bff_service.api.routes.health._check_service", new=_fake_check_service),
        patch("bff_service.api.routes.health._check_redis", new=_fake_check_redis),
    ):
        response = client.get("/ready")

    assert response.status_code == 200

    data = response.json()
    assert data["ready"] is True
    assert "timestamp" in data
    assert all(s["status"] == "healthy" for s in data["services"])


def test_readiness_check_downstream_unavailable(client: TestClient) -> None:
    """Test readiness marca ready=False cuando un servicio critico no responde."""

    async def _unhealthy_service(
        client, service_name, base_url, health_path="/health", timeout=2.0
    ) -> ServiceHealth:
        return ServiceHealth(name=service_name, status="unhealthy", error="connection failed")

    with (
        patch("bff_service.api.routes.health._check_service", new=_unhealthy_service),
        patch("bff_service.api.routes.health._check_redis", new=_fake_check_redis),
    ):
        response = client.get("/ready")

    # El endpoint responde 200 con ready=False (el 503 del decorator no está implementado)
    assert response.status_code == 200

    data = response.json()
    assert data["ready"] is False
    assert any(s["status"] == "unhealthy" for s in data["services"])


def test_liveness_check(client: TestClient) -> None:
    """Test liveness check endpoint returns alive status."""
    response = client.get("/live")
    assert response.status_code == 200

    data = response.json()
    assert data["alive"] is True
    assert "timestamp" in data


def test_health_response_structure(client: TestClient) -> None:
    """Test health check response has correct structure."""
    response = client.get("/health")
    assert response.status_code == 200

    data = response.json()
    # Verify all expected fields are present
    expected_fields = {"status", "version", "timestamp", "service"}
    assert set(data.keys()) == expected_fields


def test_docs_endpoint(client: TestClient) -> None:
    """Test that OpenAPI docs endpoint is accessible."""
    response = client.get("/docs")
    assert response.status_code == 200


def test_redoc_endpoint(client: TestClient) -> None:
    """Test that ReDoc endpoint is accessible."""
    response = client.get("/redoc")
    assert response.status_code == 200


def test_openapi_schema(client: TestClient) -> None:
    """Test that OpenAPI schema is generated correctly."""
    response = client.get("/openapi.json")
    assert response.status_code == 200

    schema = response.json()
    assert schema["info"]["title"] == "Multi-TCG BFF API Gateway"
    assert schema["info"]["version"] == "0.1.0"

    # Check health endpoints are documented
    assert "/health" in schema["paths"]
    assert "/ready" in schema["paths"]
    assert "/live" in schema["paths"]
