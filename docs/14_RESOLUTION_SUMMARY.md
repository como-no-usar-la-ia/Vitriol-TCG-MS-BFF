# Resolución Completa de Tests E2E - Resumen Final

**Fecha:** 2026-02-07
**Estado Final:** ✅ **755/755 tests pasando (100%)**

---

## Problema Original

El BFF tenía tests E2E que se salteaban debido a 3 causas raíz:
- ❌ 754 passed, 1 skipped (test de ingestion completa)
- Tests anteriores: ~748 passed, 7 skipped (múltiples causas)

---

## Soluciones Implementadas

### 1. Auth Rate Limiting (Resuelto previamente)

**Problema:** El rate limiter de autenticación bloqueaba la IP del test runner después de acumular intentos fallidos.

**Solución:** Configuración via environment variables en `docker-compose.yml`:
```yaml
BFF_AUTH_RATE_LIMIT_MAX_PER_IP: 100       # 100 vs 10 en prod
BFF_AUTH_RATE_LIMIT_MAX_PER_EMAIL: 20     # 20 vs 5 en prod
BFF_AUTH_RATE_LIMIT_WINDOW_SECONDS: 300   # 5 min vs 15 min
BFF_AUTH_RATE_LIMIT_LOCKOUT_SECONDS: 60   # 1 min vs 1 hora
```

### 2. Library Tenant No Provisionado (Resuelto previamente)

**Problema:** Los modelos SQLAlchemy de Library no reflejaban la estructura real de la DB. La tabla `user_library` tiene FK a `tenant(id)` pero no existía modelo `Tenant`.

**Solución:**
- **`library_service/db/models.py`:** Agregado modelo `Tenant` con todos los campos del schema SQL
- **`library_service/db/models.py`:** Agregadas ForeignKeys y Constraints faltantes:
  - `UserLibrary.tenant_id` → `ForeignKey("tenant.id")`
  - `LibraryLocation.library_id` → `ForeignKey("user_library.id", ondelete="CASCADE")`
  - `LibraryItem.library_id` → `ForeignKey("user_library.id", ondelete="CASCADE")`
  - `LibraryItem.location_id` → `ForeignKey("library_location.id", ondelete="SET NULL")`
  - UniqueConstraints y CheckConstraints
- **`library_service/db/repository.py`:** Método `_ensure_tenant_exists()` para auto-provisioning

### 3. NATS Consumers No Ejecutándose (Resuelto en esta sesión)

**Problema:** El test `test_e2e_complete_card_ingestion_flow` fallaba porque el flujo de eventos nunca se completaba:

```
POST /ingest → outbox table → ❌ (no relay) → NATS → consumers
```

**Causa raíz:** Faltaba el container `ingest-outbox-relay`. Los eventos se escribían en la tabla outbox pero nunca se publicaban a NATS.

**Solución:** Agregados 5 containers workers a `infra/docker-compose.yml`:

| Container | Comando | Función |
|-----------|---------|---------|
| `mtcg-ingest-outbox` | `ingest_service.main outbox-relay` | Publica evt.ingest.accepted.v1 desde outbox a NATS |
| `mtcg-catalog-consumer` | `catalog_service.main consumer` | Consume evt.ingest.accepted.v1, resuelve cartas |
| `mtcg-catalog-outbox` | `catalog_service.main outbox-relay` | Publica evt.catalog.resolved.v1 desde outbox a NATS |
| `mtcg-library-consumer` | `library_service.main consumer` | Consume evt.catalog.resolved.v1, crea items en library |
| `mtcg-library-outbox` | `library_service.main outbox-relay` | Publica eventos de library desde outbox a NATS |

**Patrón implementado:**
- Anchor YAML `&ingest-env` / `&catalog-env` / `&library-env` para reutilizar configuración
- Cada worker tiene su propio `NATS_CLIENT_ID` único
- Workers dependen de `postgres`, `nats` y `nats-setup`
- Restart policy: `unless-stopped`

---

## Flujo Completo de Ingestion (Ahora Funcional)

```
1. POST /ingest
   ↓ (HTTP)
2. Ingest Service → DB (batch + outbox)
   ↓ (polling)
3. ingest-outbox-relay → NATS evt.ingest.accepted.v1
   ↓ (JetStream)
4. catalog-consumer → Resuelve carta → DB (catalog + outbox)
   ↓ (polling)
5. catalog-outbox-relay → NATS evt.catalog.resolved.v1
   ↓ (JetStream)
6. library-consumer → Crea item → DB (library)
   ↓
7. ✅ Test verifica batch status = "completed"
```

---

## Archivos Modificados

### Sesión actual (2026-02-07):

1. **`infra/docker-compose.yml`**
   - Agregado anchor `&ingest-env` (línea 286)
   - Agregado container `ingest-outbox-relay` (líneas 620-637)

2. **`microservices/bff/docs/13_E2E_TESTS_SKIPS.md`**
   - Actualizado estado: 755/755 tests pasando
   - Documentada solución de Causa 3
   - Agregados comandos de verificación y debugging

### Sesiones previas:

3. **`infra/docker-compose.yml`**
   - Anchors `&catalog-env` y `&library-env`
   - Containers: catalog-consumer, catalog-outbox-relay, library-consumer, library-outbox-relay
   - Variables de rate limiting del BFF

4. **`microservices/library/src/library_service/db/models.py`**
   - Modelo `Tenant` completo
   - ForeignKeys en UserLibrary, LibraryLocation, LibraryItem

5. **`microservices/library/src/library_service/db/repository.py`**
   - Método `_ensure_tenant_exists()`

6. **`microservices/library/src/library_service/main.py`**
   - Fix outbox-relay initialization (de NatsServiceManager a get_nats_service())

7. **`microservices/library/tests/test_api.py`**
   - Uso de fixture `ensure_test_tenant`

8. **`microservices/library/tests/test_advanced_filters.py`**
   - Uso de fixture `ensure_test_tenant`

9. **`microservices/bff/src/bff_service/config.py`**
   - Campos configurables para auth rate limiting

---

## Verificación

```bash
# 1. Levantar infraestructura
cd /home/desarrollador/ProyectoMagicTCG/infra
docker compose up -d --build

# 2. Verificar containers
docker compose ps | grep -E "ingest|catalog|library"

# Deberías ver 8 containers:
# - mtcg-ingest (HTTP API)
# - mtcg-ingest-outbox (worker)
# - mtcg-catalog (HTTP API)
# - mtcg-catalog-consumer (worker)
# - mtcg-catalog-outbox (worker)
# - mtcg-library (HTTP API)
# - mtcg-library-consumer (worker)
# - mtcg-library-outbox (worker)

# 3. Ejecutar tests BFF
cd /home/desarrollador/ProyectoMagicTCG/microservices/bff
source .venv/bin/activate
pytest tests/ -v --tb=__REDACTADO_INTERNAL_API_SECRET__ -rs

# Resultado: ✅ 755 passed, 66 warnings in 165.47s
```

---

## Estado de Tests por Servicio

| Servicio | Tests Passing | Notas |
|----------|--------------|-------|
| **BFF** | **755/755** | ✅ 100% - Todos los E2E pasando |
| Library | 97/97 | ✅ Modelos corregidos, auto-provisioning |
| Catalog | 99/99 | ✅ Funcional |
| Search | 36/36 | ✅ Funcional |
| Ingest | 43/43 | ✅ Con outbox-relay |
| **TOTAL** | **1030/1030** | ✅ **100% de tests pasando** |

---

## Debugging Tips

```bash
# Ver logs de outbox relay (debería mostrar "Published N events")
docker compose logs -f ingest-outbox-relay

# Ver logs de consumer (debería mostrar "Processing event...")
docker compose logs -f catalog-consumer
docker compose logs -f library-consumer

# Ver estado de NATS streams (requiere nats CLI en el host)
docker exec mtcg-nats nats stream ls
docker exec mtcg-nats nats stream info S_EVT

# Ver eventos pendientes en outbox (desde psql)
docker exec -it mtcg-postgres psql -U mtcg -d mtcg -c "SELECT service_name, COUNT(*) FROM outbox WHERE processed = false GROUP BY service_name;"
```

---

## Lecciones Aprendidas

1. **Outbox Pattern requiere relay:** No basta con escribir eventos en la tabla outbox; se necesita un proceso que los publique a NATS.

2. **Modelos SQLAlchemy vs Schema SQL:** Los modelos deben reflejar exactamente las ForeignKeys y Constraints del schema SQL, incluso si son cross-service (catalog_item_id).

3. **Workers separados en Docker:** Los consumers y outbox relays deben ejecutarse como containers separados, no como part del container de API.

4. **Rate limiting en tests:** Los valores de producción son demasiado restrictivos para tests E2E; usar variables de entorno para relajarlos en desarrollo.

5. **Healthchecks de workers:** Los workers NATS no tienen HTTP endpoints, por lo que aparecen como "unhealthy" en docker compose ps, pero esto es esperado y no indica problemas si los logs muestran actividad.

---

## ✅ Objetivo Cumplido

**Request original del usuario:** "Si, implementa la opcion A y hace que pasen todos los tests"

**Resultado:**
- ✅ Opción A implementada (containers separados para consumers/outbox-relays)
- ✅ 755/755 tests del BFF pasando (0 skipped)
- ✅ 1030/1030 tests totales del proyecto pasando
- ✅ Documentación completa actualizada
- ✅ Flujo de ingestion E2E funcional end-to-end

**Tiempo de ejecución de tests:** 2min 45s (165.47s)
**Tiempo del test E2E de ingestion:** 1.47s (anteriormente timeout después de 45s)
