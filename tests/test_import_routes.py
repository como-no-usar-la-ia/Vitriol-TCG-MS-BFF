"""Tests for library import routes (preview, start, status)."""

import io
import json
import time
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from bff_service.main import create_app
from bff_service.api.dependencies import CurrentUser, get_current_user


@pytest.fixture
def client(mock_user: CurrentUser):
    app = create_app()

    async def override_user():
        return mock_user

    app.dependency_overrides[get_current_user] = override_user

    with TestClient(app) as tc:
        yield tc

    app.dependency_overrides.clear()


# ============================================================
# Import Preview
# ============================================================


class TestImportPreviewCSV:
    def test_import_preview_detects_columns(self, client: TestClient) -> None:
        csv_content = b"Name,Quantity,Condition\nLightning Bolt,4,near_mint\nBlack Lotus,1,mint\n"
        response = client.post(
            "/api/v1/library/import/preview",
            files={"file": ("cards.csv", io.BytesIO(csv_content), "text/csv")},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["columns"] == ["Name", "Quantity", "Condition"]
        assert data["detected_mapping"]["name"] == "Name"
        assert data["detected_mapping"]["quantity"] == "Quantity"
        assert data["detected_mapping"]["condition"] == "Condition"
        assert data["total_rows"] == 2
        assert len(data["sample_rows"]) == 2
        assert len(data["all_rows"]) == 2

    def test_import_preview_limits_sample_to_5_rows(self, client: TestClient) -> None:
        header = "Name,Qty\n"
        rows = "".join(f"Card {i},{i}\n" for i in range(10))
        csv_content = (header + rows).encode()
        response = client.post(
            "/api/v1/library/import/preview",
            files={"file": ("cards.csv", io.BytesIO(csv_content), "text/csv")},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["total_rows"] == 10
        assert len(data["sample_rows"]) == 5
        # all_rows contiene las 10 filas completas para el import
        assert len(data["all_rows"]) == 10

    def test_import_preview_all_rows_contains_full_data(self, client: TestClient) -> None:
        """all_rows debe contener todas las filas, no solo la muestra."""
        header = "Name,Qty\n"
        rows = "".join(f"Card {i},1\n" for i in range(20))
        csv_content = (header + rows).encode()
        response = client.post(
            "/api/v1/library/import/preview",
            files={"file": ("cards.csv", io.BytesIO(csv_content), "text/csv")},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["total_rows"] == 20
        assert len(data["sample_rows"]) == 5       # solo 5 para mostrar
        assert len(data["all_rows"]) == 20         # todas para importar
        # las primeras 5 de all_rows coinciden con sample_rows
        assert data["all_rows"][:5] == data["sample_rows"]

    def test_import_preview_rejects_over_1000_rows(self, client: TestClient) -> None:
        header = "Name,Qty\n"
        rows = "".join(f"Card {i},1\n" for i in range(1001))
        csv_content = (header + rows).encode()
        response = client.post(
            "/api/v1/library/import/preview",
            files={"file": ("cards.csv", io.BytesIO(csv_content), "text/csv")},
        )
        assert response.status_code == 422

    def test_import_preview_detects_spanish_aliases(self, client: TestClient) -> None:
        csv_content = b"nombre,cantidad,condicion\nBolido Rel\xc3\xa1mpago,4,near_mint\n"
        response = client.post(
            "/api/v1/library/import/preview",
            files={"file": ("cards.csv", io.BytesIO(csv_content), "text/csv")},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["detected_mapping"]["name"] == "nombre"
        assert data["detected_mapping"]["quantity"] == "cantidad"
        assert data["detected_mapping"]["condition"] == "condicion"

    def test_import_preview_undetected_columns_are_null(self, client: TestClient) -> None:
        csv_content = b"card_name,copies\nLightning Bolt,4\n"
        response = client.post(
            "/api/v1/library/import/preview",
            files={"file": ("cards.csv", io.BytesIO(csv_content), "text/csv")},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["detected_mapping"]["name"] == "card_name"
        assert data["detected_mapping"]["quantity"] == "copies"
        assert data["detected_mapping"]["condition"] is None


# ============================================================
# Import Start
# ============================================================


class TestImportStart:
    def test_import_start_returns_job_id(self, client: TestClient) -> None:
        with patch(
            "bff_service.api.routes.library.import_service.start_import",
            new_callable=AsyncMock,
        ):
            response = client.post(
                "/api/v1/library/import/start",
                json={
                    "rows": [{"Name": "Lightning Bolt", "Qty": "4"}],
                    "column_mapping": {"name": "Name", "quantity": "Qty"},
                    "location_id": None,
                    "deck_id": None,
                },
            )
        assert response.status_code == 202
        data = response.json()
        assert "job_id" in data
        assert data["status"] == "pending"
        assert data["total"] == 1

    def test_import_start_runs_background_task_to_completion(self, client: TestClient) -> None:
        """La task de import corre en background hasta done y sale del tracking.

        Regresión del anti-patrón asyncio: create_task sin referencia fuerte puede
        ser GC'eada a mitad de ejecución porque el loop solo la referencia débil.
        El test verifica el flujo completo con start_import real y los clientes
        downstream mockeados, y que la task se descarta del set al terminar.
        """
        from bff_service.api.routes import library as library_routes
        from bff_service.services import import_service

        user_id = "00000000-0000-0000-0000-000000000001"  # coincide con mock_user

        with patch(
            "bff_service.api.routes.library.LibraryServiceClient",
        ) as mock_library_cls, patch(
            "bff_service.api.routes.library.SearchServiceClient",
        ) as mock_search_cls:
            library_client = AsyncMock()
            library_client.batch_add_items.return_value = {"created": 1, "skipped": 0, "errors": []}
            mock_library_cls.return_value = library_client

            search_client = AsyncMock()
            search_client.find_by_any_translated_name.return_value = {"id": "cat-1"}
            mock_search_cls.return_value = search_client

            response = client.post(
                "/api/v1/library/import/start",
                json={
                    "rows": [{"Name": "Lightning Bolt", "Qty": "4"}],
                    "column_mapping": {"name": "Name", "quantity": "Qty"},
                    "location_id": None,
                    "deck_id": None,
                },
            )
            assert response.status_code == 202
            job_id = response.json()["job_id"]

            deadline = time.monotonic() + 5
            job = import_service.get_job(job_id, user_id)
            while (
                job is not None
                and job.status not in ("done", "failed")
                and time.monotonic() < deadline
            ):
                time.sleep(0.01)
                job = import_service.get_job(job_id, user_id)

            assert job is not None
            assert job.status == "done"
            assert job.processed == 1
            assert job.created == 1
            assert library_client.batch_add_items.await_count == 1

            # la task terminó y fue descartada del set de referencias fuertes
            deadline = time.monotonic() + 5
            while library_routes._import_background_tasks and time.monotonic() < deadline:
                time.sleep(0.01)
            assert not library_routes._import_background_tasks

        import_service._import_jobs.pop(job_id, None)

    def test_import_start_empty_rows_returns_error(self, client: TestClient) -> None:
        response = client.post(
            "/api/v1/library/import/start",
            json={
                "rows": [],
                "column_mapping": {"name": "Name"},
            },
        )
        assert response.status_code == 422

    def test_import_start_missing_name_mapping_returns_error(self, client: TestClient) -> None:
        response = client.post(
            "/api/v1/library/import/start",
            json={
                "rows": [{"Qty": "4"}],
                "column_mapping": {"quantity": "Qty"},
            },
        )
        assert response.status_code == 422


# ============================================================
# Import Status
# ============================================================


class TestImportStatus:
    def test_import_status_returns_job_info(self, client: TestClient) -> None:
        from bff_service.services import import_service

        job_id = str(uuid.uuid4())
        import_service._import_jobs[job_id] = import_service.ImportJob(
            job_id=job_id,
            user_id="00000000-0000-0000-0000-000000000001",  # coincide con mock_user
            status="running",
            total=10,
            processed=5,
            created=4,
            skipped=1,
            errors=[],
        )

        response = client.get(f"/api/v1/library/import/{job_id}/status")
        assert response.status_code == 200
        data = response.json()
        assert data["job_id"] == job_id
        assert data["status"] == "running"
        assert data["total"] == 10
        assert data["processed"] == 5

        del import_service._import_jobs[job_id]

    def test_import_status_404_unknown_job(self, client: TestClient) -> None:
        response = client.get(f"/api/v1/library/import/{uuid.uuid4()}/status")
        assert response.status_code == 404

    def test_import_status_403_other_user_job(self, client: TestClient) -> None:
        from bff_service.services import import_service

        job_id = str(uuid.uuid4())
        import_service._import_jobs[job_id] = import_service.ImportJob(
            job_id=job_id,
            user_id="other-user-id",
            status="done",
            total=5,
            processed=5,
            created=5,
            skipped=0,
            errors=[],
        )

        response = client.get(f"/api/v1/library/import/{job_id}/status")
        assert response.status_code == 404  # returns 404 to avoid leaking job existence

        del import_service._import_jobs[job_id]
