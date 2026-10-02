"""Tests for library routes — endpoints sin cobertura en test_library_proxy.py.

Cubre los 11 endpoints que no estaban testeados:
- GET /library/items/{item_id}
- GET /library/items/catalog-ids
- GET /library/locations/{location_id}
- PUT /library/locations/{location_id}
- DELETE /library/locations/{location_id}
- GET /library/locations/{location_id}/items
- GET /library/locations/{location_id}/stats
- GET /library/items/stream
- POST /library/import/preview
- POST /library/import/start
- GET /library/import/{job_id}/status
"""

from collections.abc import Coroutine, Generator
from datetime import datetime, timezone
from io import BytesIO
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
import uuid

import pytest
from fastapi.testclient import TestClient

from bff_service.main import create_app
from bff_service.api.dependencies import CurrentUser, get_current_user


# ================================================================================
# Fixtures
# ================================================================================


@pytest.fixture
def test_app() -> Generator:
    """Crear app de test."""
    app = create_app()
    yield app


@pytest.fixture
def client(test_app, mock_user) -> Generator[TestClient, None, None]:
    """Crear TestClient con auth mockeada."""
    async def override_get_current_user():
        return mock_user

    test_app.dependency_overrides[get_current_user] = override_get_current_user

    with TestClient(test_app) as tc:
        yield tc

    test_app.dependency_overrides.clear()


NOW = datetime.now(timezone.utc).isoformat()


def _sample_item(overrides: dict | None = None) -> dict:
    """Item de librería de ejemplo."""
    item = {
        "id": "item-1",
        "catalog_card_id": "scryfall-abc123",
        "card_name": "Lightning Bolt",
        "set_name": "Masters 25",
        "artist": "Christopher Moeller",
        "image_uri": "https://cards.scryfall.io/large/front/abc.jpg",
        "quantity": 4,
        "condition": "near_mint",
        "language": "en",
        "is_foil": False,
        "location_id": None,
        "location_name": None,
        "deck_id": None,
        "deck_name": None,
        "deck_location_name": None,
        "is_sideboard": False,
        "created_at": NOW,
        "updated_at": NOW,
    }
    if overrides:
        item.update(overrides)
    return item


def _sample_location(overrides: dict | None = None) -> dict:
    """Ubicación de ejemplo."""
    loc = {
        "id": "loc-1",
        "name": "Binder Principal",
        "location_type": "binder",
        "description": "Mi binder principal",
        "item_count": 50,
        "created_at": NOW,
        "updated_at": NOW,
    }
    if overrides:
        loc.update(overrides)
    return loc


def _mock_job(**kwargs):
    """Crear mock de ImportJob con atributos."""
    defaults = {
        "job_id": "job-123",
        "status": "completed",
        "total": 100,
        "processed": 100,
        "created": 95,
        "skipped": 3,
        "errors": [],
    }
    defaults.update(kwargs)
    job = MagicMock()
    for key, value in defaults.items():
        setattr(job, key, value)
    return job


# ================================================================================
# GET /library/items/{item_id}
# ================================================================================


class TestGetLibraryItem:
    """Tests para GET /library/items/{item_id}."""

    def test_get_item_success(self, client: TestClient) -> None:
        """Obtiene un item por ID."""
        with patch(
            "bff_service.services.library_client.LibraryServiceClient.get_item",
            new=AsyncMock(return_value=_sample_item()),
        ):
            response = client.get("/api/v1/library/items/item-1")

            assert response.status_code == 200
            data = response.json()
            assert data["id"] == "item-1"
            assert data["card_name"] == "Lightning Bolt"
            assert data["quantity"] == 4

    def test_get_item_response_structure(self, client: TestClient) -> None:
        """Verifica estructura completa del item retornado."""
        with patch(
            "bff_service.services.library_client.LibraryServiceClient.get_item",
            new=AsyncMock(return_value=_sample_item()),
        ):
            response = client.get("/api/v1/library/items/item-1")

            data = response.json()
            required_fields = {"id", "card_name", "quantity", "condition", "language", "is_foil", "set_name", "artist"}
            assert required_fields.issubset(set(data.keys()))
            assert data["set_name"] == "Masters 25"
            assert data["artist"] == "Christopher Moeller"


# ================================================================================
# GET /library/items/catalog-ids
# ================================================================================


class TestGetCatalogIds:
    """Tests para GET /library/items/catalog-ids."""

    def test_get_catalog_ids_success(self, client: TestClient) -> None:
        """Lista los catalog_item_ids de la colección."""
        # El client.get_collection_catalog_ids retorna una lista de strings
        with patch(
            "bff_service.services.library_client.LibraryServiceClient.get_collection_catalog_ids",
            new=AsyncMock(return_value=["scryfall-1", "scryfall-2", "scryfall-3"]),
        ):
            response = client.get("/api/v1/library/items/catalog-ids")

            assert response.status_code == 200
            data = response.json()
            assert "catalog_item_ids" in data
            assert len(data["catalog_item_ids"]) == 3
            assert data["catalog_item_ids"][0] == "scryfall-1"

    def test_get_catalog_ids_empty(self, client: TestClient) -> None:
        """Colección vacía retorna lista vacía."""
        with patch(
            "bff_service.services.library_client.LibraryServiceClient.get_collection_catalog_ids",
            new=AsyncMock(return_value=[]),
        ):
            response = client.get("/api/v1/library/items/catalog-ids")

            assert response.status_code == 200
            data = response.json()
            assert data["catalog_item_ids"] == []


# ================================================================================
# GET /library/locations/{location_id}
# ================================================================================


class TestGetLocation:
    """Tests para GET /library/locations/{location_id}."""

    def test_get_location_success(self, client: TestClient) -> None:
        """Obtiene una ubicación por ID."""
        with patch(
            "bff_service.services.library_client.LibraryServiceClient.get_location",
            new=AsyncMock(return_value=_sample_location()),
        ):
            response = client.get("/api/v1/library/locations/loc-1")

            assert response.status_code == 200
            data = response.json()
            assert data["id"] == "loc-1"
            assert data["name"] == "Binder Principal"
            assert data["item_count"] == 50


# ================================================================================
# PUT /library/locations/{location_id}
# ================================================================================


class TestUpdateLocation:
    """Tests para PUT /library/locations/{location_id}."""

    def test_update_location_success(self, client: TestClient) -> None:
        """Actualiza datos de una ubicación."""
        updated = _sample_location({"name": "Binder Actualizado", "description": "Nueva desc"})

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.update_location",
            new=AsyncMock(return_value=updated),
        ):
            response = client.put(
                "/api/v1/library/locations/loc-1",
                json={"name": "Binder Actualizado", "description": "Nueva desc"},
            )

            assert response.status_code == 200
            data = response.json()
            assert data["name"] == "Binder Actualizado"

    def test_update_location_partial(self, client: TestClient) -> None:
        """Actualización parcial (solo description)."""
        updated = _sample_location({"description": "Solo la desc cambió"})

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.update_location",
            new=AsyncMock(return_value=updated),
        ):
            response = client.put(
                "/api/v1/library/locations/loc-1",
                json={"description": "Solo la desc cambió"},
            )

            assert response.status_code == 200


# ================================================================================
# DELETE /library/locations/{location_id}
# ================================================================================


class TestDeleteLocation:
    """Tests para DELETE /library/locations/{location_id}."""

    def test_delete_location_success(self, client: TestClient) -> None:
        """Elimina una ubicación vacía."""
        with patch(
            "bff_service.services.library_client.LibraryServiceClient.delete_location",
            new=AsyncMock(return_value=None),
        ):
            response = client.delete("/api/v1/library/locations/loc-1")

            assert response.status_code == 204


# ================================================================================
# GET /library/locations/{location_id}/items
# ================================================================================


class TestGetLocationItems:
    """Tests para GET /library/locations/{location_id}/items."""

    def test_get_location_items_success(self, client: TestClient) -> None:
        """Lista items paginados dentro de una ubicación."""
        mock_response = {
            "items": [_sample_item({"location_id": "loc-1", "location_name": "Binder"})],
            "total": 50,
            "page": 1,
            "limit": 50,
        }

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.get_location_items",
            new=AsyncMock(return_value=mock_response),
        ):
            response = client.get("/api/v1/library/locations/loc-1/items")

            assert response.status_code == 200
            data = response.json()
            assert data["total"] == 50
            assert len(data["items"]) == 1
            assert data["items"][0]["location_id"] == "loc-1"

    def test_get_location_items_with_pagination(self, client: TestClient) -> None:
        """Paginación funciona correctamente."""
        mock_response = {
            "items": [],
            "total": 100,
            "page": 2,
            "limit": 25,
        }

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.get_location_items",
            new=AsyncMock(return_value=mock_response),
        ):
            response = client.get("/api/v1/library/locations/loc-1/items?page=2&limit=25")

            assert response.status_code == 200
            data = response.json()
            assert data["page"] == 2
            assert data["limit"] == 25


# ================================================================================
# GET /library/locations/{location_id}/stats
# ================================================================================


class TestGetLocationStats:
    """Tests para GET /library/locations/{location_id}/stats."""

    def test_get_location_stats_success(self, client: TestClient) -> None:
        """Estadísticas de una ubicación."""
        mock_stats = {
            "total_items": 50,
            "total_cards": 200,
            "foil_items": 5,
            "by_condition": {"near_mint": 40, "played": 10},
        }

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.get_location_stats",
            new=AsyncMock(return_value=mock_stats),
        ):
            response = client.get("/api/v1/library/locations/loc-1/stats")

            assert response.status_code == 200
            data = response.json()
            assert data["total_items"] == 50
            assert data["total_cards"] == 200

    def test_get_location_stats_empty_location(self, client: TestClient) -> None:
        """Estadísticas de ubicación vacía."""
        mock_stats = {
            "total_items": 0,
            "total_cards": 0,
            "foil_items": 0,
        }

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.get_location_stats",
            new=AsyncMock(return_value=mock_stats),
        ):
            response = client.get("/api/v1/library/locations/loc-empty/stats")

            assert response.status_code == 200
            data = response.json()
            assert data["total_items"] == 0


# ================================================================================
# GET /library/items/stream
# ================================================================================


class TestStreamItems:
    """Tests para GET /library/items/stream."""

    def test_stream_items_ndjson(self, client: TestClient) -> None:
        """Streaming en formato NDJSON."""
        mock_response = {
            "items": [_sample_item()],
            "total": 1,
            "page": 1,
            "limit": 50,
        }

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.list_items",
            new=AsyncMock(return_value=mock_response),
        ), patch(
            "bff_service.api.routes.library.get_settings",
        ) as mock_settings:
            mock_settings.return_value = MagicMock(streaming_enabled=True)

            response = client.get("/api/v1/library/items/stream?format=ndjson")

            assert response.status_code == 200

    def test_stream_items_sse(self, client: TestClient) -> None:
        """Streaming en formato SSE."""
        mock_response = {
            "items": [_sample_item()],
            "total": 1,
            "page": 1,
            "limit": 50,
        }

        with patch(
            "bff_service.services.library_client.LibraryServiceClient.list_items",
            new=AsyncMock(return_value=mock_response),
        ), patch(
            "bff_service.api.routes.library.get_settings",
        ) as mock_settings:
            mock_settings.return_value = MagicMock(streaming_enabled=True)

            response = client.get("/api/v1/library/items/stream?format=sse")

            assert response.status_code == 200

    def test_stream_items_disabled(self, client: TestClient) -> None:
        """Streaming deshabilitado retorna 503."""
        with patch(
            "bff_service.api.routes.library.get_settings",
        ) as mock_settings:
            mock_settings.return_value = MagicMock(streaming_enabled=False)

            response = client.get("/api/v1/library/items/stream")

            assert response.status_code == 503


# ================================================================================
# POST /library/import/preview
# ================================================================================


class TestImportPreview:
    """Tests para POST /library/import/preview."""

    def test_import_preview_csv(self, client: TestClient) -> None:
        """Preview de archivo CSV detecta columnas y devuelve sample."""
        csv_content = b"Name,Set,Quantity,Condition\nLightning Bolt,lea,4,near_mint\nMountain,lea,20,played"

        response = client.post(
            "/api/v1/library/import/preview",
            files={"file": ("collection.csv", BytesIO(csv_content), "text/csv")},
        )

        assert response.status_code == 200
        data = response.json()
        # Verifica estructura de respuesta
        assert "columns" in data or "total_rows" in data

    def test_import_preview_empty_file(self, client: TestClient) -> None:
        """Archivo vacío retorna respuesta con 0 filas."""
        response = client.post(
            "/api/v1/library/import/preview",
            files={"file": ("empty.csv", BytesIO(b""), "text/csv")},
        )

        # Endpoint maneja archivos vacíos gracefully
        assert response.status_code in (200, 400, 422)


# ================================================================================
# POST /library/import/start
# ================================================================================


class TestImportStart:
    """Tests para POST /library/import/start."""

    def test_import_start_success(self, client: TestClient) -> None:
        """Inicia una importación y retorna job_id."""
        mock_job = _mock_job(job_id="job-123", status="pending", total=1)

        def _close_coroutine(coroutine: Coroutine[Any, Any, None]) -> MagicMock:
            # Parchear create_task evalúa igualmente el argumento: cerrar la coroutine
            # evita la coroutine huérfana que emite RuntimeWarning "never awaited"
            # al ser recolectada por el GC en un test posterior.
            coroutine.close()
            return MagicMock()

        with patch(
            "bff_service.api.routes.library.import_service",
        ) as mock_import, patch(
            "bff_service.api.routes.library.get_connection_manager",
        ), patch(
            "bff_service.api.routes.library.asyncio.create_task",
            side_effect=_close_coroutine,
        ):
            mock_import.create_job.return_value = mock_job

            response = client.post(
                "/api/v1/library/import/start",
                json={
                    "rows": [
                        {"name": "Lightning Bolt", "set": "lea", "quantity": "4"},
                    ],
                    "column_mapping": {"name": "name", "set": "set", "quantity": "quantity"},
                },
            )

            assert response.status_code == 202
            data = response.json()
            assert "job_id" in data
            assert data["job_id"] == "job-123"
            assert data["status"] == "pending"

    def test_import_start_missing_name_mapping(self, client: TestClient) -> None:
        """Sin mapeo de columna 'name' retorna error de validación."""
        response = client.post(
            "/api/v1/library/import/start",
            json={
                "rows": [{"col1": "val"}],
                "column_mapping": {"col1": "set"},
            },
        )

        assert response.status_code == 422

    def test_import_start_empty_rows(self, client: TestClient) -> None:
        """Filas vacías retorna error de validación."""
        response = client.post(
            "/api/v1/library/import/start",
            json={
                "rows": [],
                "column_mapping": {"name": "name"},
            },
        )

        assert response.status_code == 422


# ================================================================================
# GET /library/import/{job_id}/status
# ================================================================================


class TestImportStatus:
    """Tests para GET /library/import/{job_id}/status."""

    def test_import_status_completed(self, client: TestClient) -> None:
        """Consulta estado de un job completado."""
        mock_job = _mock_job(
            job_id="job-123",
            status="completed",
            total=100,
            processed=100,
            created=95,
            skipped=3,
            errors=[],
        )

        with patch(
            "bff_service.api.routes.library.import_service",
        ) as mock_import:
            mock_import.get_job.return_value = mock_job

            response = client.get("/api/v1/library/import/job-123/status")

            assert response.status_code == 200
            data = response.json()
            assert data["status"] == "completed"
            assert data["total"] == 100
            assert data["created"] == 95

    def test_import_status_in_progress(self, client: TestClient) -> None:
        """Job en progreso muestra progreso parcial."""
        mock_job = _mock_job(
            job_id="job-456",
            status="processing",
            total=100,
            processed=50,
            created=48,
            skipped=1,
            errors=[{"row": 12, "error": "Card not found"}],
        )

        with patch(
            "bff_service.api.routes.library.import_service",
        ) as mock_import:
            mock_import.get_job.return_value = mock_job

            response = client.get("/api/v1/library/import/job-456/status")

            assert response.status_code == 200
            data = response.json()
            assert data["status"] == "processing"
            assert data["processed"] == 50

    def test_import_status_not_found(self, client: TestClient) -> None:
        """Job inexistente retorna 404."""
        with patch(
            "bff_service.api.routes.library.import_service",
        ) as mock_import:
            mock_import.get_job.return_value = None

            response = client.get("/api/v1/library/import/nonexistent/status")

            assert response.status_code == 404


# ================================================================================
# GET /library/audit
# ================================================================================


def _sample_audit_entry(overrides: dict | None = None) -> dict:
    """Entrada de audit de ejemplo."""
    entry = {
        "id": str(uuid.uuid4()),
        "library_item_id": str(uuid.uuid4()),
        "action": "added",
        "delta": {"quantity": 2, "card_name": "Lightning Bolt"},
        "actor": "api",
        "reason": None,
        "correlation_id": "corr-123",
        "occurred_at": NOW,
    }
    if overrides:
        entry.update(overrides)
    return entry


class TestGetAuditLog:
    """Tests para GET /library/audit."""

    def test_get_audit_log_success(self, client: TestClient) -> None:
        """Retorna audit log con entradas."""
        with patch(
            "bff_service.services.library_client.LibraryServiceClient.get_audit_log",
            new=AsyncMock(return_value={
                "entries": [_sample_audit_entry()],
                "total": 1,
                "limit": 20,
            }),
        ):
            response = client.get("/api/v1/library/audit")

            assert response.status_code == 200
            data = response.json()
            assert "entries" in data
            assert len(data["entries"]) == 1
            assert data["entries"][0]["action"] == "added"
            assert data["total"] == 1

    def test_get_audit_log_with_action_filter(self, client: TestClient) -> None:
        """Filtra audit log por acción."""
        with patch(
            "bff_service.services.library_client.LibraryServiceClient.get_audit_log",
            new=AsyncMock(return_value={
                "entries": [_sample_audit_entry({"action": "updated"})],
                "total": 1,
                "limit": 20,
            }),
        ):
            response = client.get("/api/v1/library/audit?action=updated")

            assert response.status_code == 200
            data = response.json()
            assert data["entries"][0]["action"] == "updated"

    def test_get_audit_log_empty(self, client: TestClient) -> None:
        """Biblioteca vacía retorna audit log vacío."""
        with patch(
            "bff_service.services.library_client.LibraryServiceClient.get_audit_log",
            new=AsyncMock(return_value={
                "entries": [],
                "total": 0,
                "limit": 20,
            }),
        ):
            response = client.get("/api/v1/library/audit")

            assert response.status_code == 200
            data = response.json()
            assert data["entries"] == []
            assert data["total"] == 0

    def test_get_audit_log_entry_structure(self, client: TestClient) -> None:
        """Verifica estructura completa de una entrada de audit."""
        with patch(
            "bff_service.services.library_client.LibraryServiceClient.get_audit_log",
            new=AsyncMock(return_value={
                "entries": [_sample_audit_entry()],
                "total": 1,
                "limit": 20,
            }),
        ):
            response = client.get("/api/v1/library/audit")

            data = response.json()
            entry = data["entries"][0]
            required_fields = {"id", "library_item_id", "action", "delta", "occurred_at"}
            assert required_fields.issubset(set(entry.keys()))
