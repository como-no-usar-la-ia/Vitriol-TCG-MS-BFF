"""Servicio de importación de colecciones en background.

Maneja el job store en memoria y el procesamiento asíncrono de filas CSV/XLSX
resolviéndolas contra el catálogo y agregándolas a la librería del usuario.
"""

import time
from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4

from structlog import get_logger

logger = get_logger(__name__)

# Job store en memoria (no persistente — se pierde al reiniciar el servicio)
_import_jobs: dict[str, "ImportJob"] = {}


@dataclass
class ImportJob:
    """Estado de un trabajo de importación."""

    job_id: str
    user_id: str
    status: str  # "pending" | "running" | "done" | "failed"
    total: int
    processed: int = 0
    created: int = 0
    skipped: int = 0
    errors: list[dict[str, Any]] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)


def create_job(user_id: str, tenant_id: str, total: int) -> "ImportJob":
    """Crea un nuevo job de importación y lo agrega al store.

    También ejecuta limpieza de jobs terminados y viejos.

    Args:
        user_id: ID del usuario propietario
        tenant_id: ID del tenant (no usado en store pero parte del contrato)
        total: Número total de filas a procesar

    Returns:
        El nuevo ImportJob creado
    """
    _cleanup_stale_jobs()
    job_id = str(uuid4())
    job = ImportJob(job_id=job_id, user_id=user_id, status="pending", total=total)
    _import_jobs[job_id] = job
    return job


def _cleanup_stale_jobs(max_age: int = 3600) -> None:
    """Elimina jobs terminados con más de max_age segundos.

    Args:
        max_age: Antigüedad máxima en segundos (default 1 hora)
    """
    cutoff = time.time() - max_age
    to_delete = [
        k for k, v in _import_jobs.items()
        if v.status in {"done", "failed"} and v.created_at < cutoff
    ]
    for k in to_delete:
        del _import_jobs[k]


def get_job(job_id: str, user_id: str) -> "ImportJob | None":
    """Obtiene un job por ID verificando que pertenezca al usuario."""
    job = _import_jobs.get(job_id)
    if job is None or job.user_id != user_id:
        return None
    return job


async def start_import(
    job_id: str,
    user_id: str,
    tenant_id: str,
    library_id: str,
    rows: list[dict[str, Any]],
    column_mapping: dict[str, str | None],
    location_id: str | None,
    deck_id: str | None,
    connection_manager: Any,
    search_client: Any,
    library_client: Any,
) -> None:
    """Procesa las filas del archivo en background.

    Flujo por cada fila:
    1. Extrae el nombre de la carta usando column_mapping["name"]
    2. Busca el catalog_item_id via search_client.find_by_name()
    3. Construye el AddItemRequest y lo encola en lotes de 50
    4. Llama library_client.batch_add_items() por cada lote
    5. Emite mensajes de progreso via WebSocket al usuario
    """
    job = _import_jobs.get(job_id)
    if job is None:
        return

    job.status = "running"
    name_col = column_mapping.get("name")
    quantity_col = column_mapping.get("quantity")
    condition_col = column_mapping.get("condition")
    language_col = column_mapping.get("language")
    foil_col = column_mapping.get("foil")
    set_col = column_mapping.get("set")  # set code para desambiguación futura

    batch: list[dict[str, Any]] = []

    async def flush_batch() -> None:
        if not batch:
            return
        try:
            result = await library_client.batch_add_items(
                library_id=library_id,
                items=batch,
                tenant_id=tenant_id,
                user_id=user_id,
            )
            job.created += result.get("created", 0)
            job.skipped += result.get("skipped", 0)
            for err in result.get("errors", []):
                job.errors.append(err)
        except Exception as exc:
            logger.error("Error en batch_add_items durante importación", error=str(exc))
            job.errors.append({"reason": f"error de lote: {exc}"})
        finally:
            batch.clear()

    try:
        for row in rows:
            # Resolver nombre de carta
            raw_name = (row.get(name_col) if name_col else None) or ""
            raw_name = str(raw_name).strip()
            if not raw_name:
                job.processed += 1
                job.errors.append({"row": row, "reason": "nombre vacío"})
                await _broadcast_progress(connection_manager, user_id, job)
                continue

            # Resolver catalog_item_id via search
            catalog_id: str | None = None
            try:
                search_result = await search_client.find_by_any_translated_name(raw_name)
                catalog_id = search_result.get("id") if search_result else None
            except Exception as exc:
                logger.warning("No se pudo resolver carta", name=raw_name, error=str(exc))

            if not catalog_id:
                job.processed += 1
                job.errors.append({"row": row, "reason": f"carta no encontrada: {raw_name}"})
                await _broadcast_progress(connection_manager, user_id, job)
                continue

            # Construir item request
            qty_raw = row.get(quantity_col) if quantity_col else None
            try:
                quantity = max(1, int(str(qty_raw).strip())) if qty_raw else 1
            except (ValueError, TypeError):
                quantity = 1

            condition = str(row.get(condition_col) or "").strip().lower() or "near_mint"
            language = str(row.get(language_col) or "").strip().lower() or "en"
            foil_raw = str(row.get(foil_col) or "").strip().lower() if foil_col else ""
            is_foil = foil_raw in ("true", "1", "yes", "sí", "si", "foil")
            set_code = str(row.get(set_col) or "").strip().upper() if set_col else None

            item: dict[str, Any] = {
                "catalog_card_id": catalog_id,
                "quantity": quantity,
                "condition": condition,
                "language": language,
                "is_foil": is_foil,
            }
            if location_id:
                item["location_id"] = location_id
            if deck_id:
                item["deck_id"] = deck_id
            if set_code:
                item["set_code"] = set_code

            batch.append(item)
            job.processed += 1

            # Procesar en lotes de 50
            if len(batch) >= 50:
                await flush_batch()

            await _broadcast_progress(connection_manager, user_id, job)

        # Flush remanente
        await flush_batch()

        job.status = "done"

    except Exception as exc:
        logger.error("Error fatal en start_import", job_id=job_id, error=str(exc))
        job.status = "failed"
        job.errors.append({"reason": f"error fatal: {exc}"})

    await _broadcast_progress(connection_manager, user_id, job)


async def _broadcast_progress(
    connection_manager: Any,
    user_id: str,
    job: ImportJob,
) -> None:
    """Emite un mensaje de progreso a todos los WebSockets del usuario."""
    try:
        await connection_manager.broadcast_to_user(
            user_id,
            {
                "type": "import_progress",
                "job_id": job.job_id,
                "status": job.status,
                "total": job.total,
                "processed": job.processed,
                "created": job.created,
                "skipped": job.skipped,
                "errors": job.errors[-10:],  # últimos 10 errores para no saturar el mensaje
            },
        )
    except Exception as exc:
        logger.warning("No se pudo emitir progreso de importación", error=str(exc))


__all__ = ["ImportJob", "start_import", "get_job", "create_job", "_import_jobs"]
