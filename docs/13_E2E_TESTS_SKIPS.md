# Tests E2E Salteados - Análisis y Soluciones

**Fecha:** 2026-02-07
**Estado:** ✅ **755 passed, 0 skipped, 0 failed**
**Tests totales BFF:** 755/755 (100%)

## Resumen

Los tests E2E del BFF se ejecutan contra los servicios reales corriendo en Docker. Históricamente algunos tests se salteaban por 3 causas raíz independientes, **todas ahora resueltas**:

| Causa | Tests afectados | Estado |
|-------|----------------|--------|
| Auth Rate Limiting | ~8 tests (variable) | ✅ **RESUELTO** |
| Library tenant no provisionado | 5 tests | ✅ **RESUELTO** |
| NATS consumers no ejecutándose | 1 test | ✅ **RESUELTO** |

---

## Causa 1: Auth Rate Limiting (RESUELTO)

### Problema

El rate limiter de autenticación bloquea la IP `127.0.0.1` / `testclient` después de acumular intentos fallidos durante la ejecución de tests.

**Mecanismo:**
1. Tests de auth deliberadamente prueban credenciales inválidas (`test_e2e_bff_auth_invalid_credentials`)
2. Tests de registro duplicado producen errores contados como "failed attempts"
3. Cada `authenticated_bff_client` fixture crea un usuario nuevo (register+login por test)
4. Después de 10 intentos fallidos por IP (ventana de 15 min), TODOS los requests de auth desde esa IP se bloquean
5. Resultado: `"Account temporarily locked. Please try again later."` → skip

### Solución implementada

Se hicieron configurables los límites del auth rate limiter via env vars:

**`src/bff_service/config.py`** — Nuevos campos:
```python
auth_rate_limit_max_per_ip: int      # BFF_AUTH_RATE_LIMIT_MAX_PER_IP (default 10)
auth_rate_limit_max_per_email: int   # BFF_AUTH_RATE_LIMIT_MAX_PER_EMAIL (default 5)
auth_rate_limit_window_seconds: int  # BFF_AUTH_RATE_LIMIT_WINDOW_SECONDS (default 900)
auth_rate_limit_lockout_seconds: int # BFF_AUTH_RATE_LIMIT_LOCKOUT_SECONDS (default 3600)
```

**`infra/docker-compose.yml`** — Límites relajados para desarrollo:
```yaml
BFF_AUTH_RATE_LIMIT_MAX_PER_IP: 100       # 100 vs 10 en prod
BFF_AUTH_RATE_LIMIT_MAX_PER_EMAIL: 20     # 20 vs 5 en prod
BFF_AUTH_RATE_LIMIT_WINDOW_SECONDS: 300   # 5 min vs 15 min en prod
BFF_AUTH_RATE_LIMIT_LOCKOUT_SECONDS: 60   # 1 min vs 1 hora en prod
```

---

## Causa 2: Library Tenant No Provisionado (RESUELTO)

### Problema

El BFF crea usuarios con `tenant_id` auto-generados (UUID v4 del registro). Cuando el BFF proxy a Library Service con este tenant_id en el header `X-Tenant-ID`, Library intentaba `get_or_create_library(tenant_id, user_id)` que creaba un `UserLibrary` con ese tenant_id.

La tabla `user_library` tiene una FK `user_library_tenant_id_fkey` que referencia `tenant(id)`. Si el tenant no existía en la tabla `tenant`, la inserción fallaba con `IntegrityError: ForeignKeyViolationError`, resultando en HTTP 500.

**Causa raíz:** Los modelos SQLAlchemy de Library no reflejaban la estructura real de la DB:
- No existía modelo `Tenant`
- `UserLibrary.tenant_id` no tenía `ForeignKey("tenant.id")`
- `LibraryLocation.library_id` no tenía `ForeignKey`
- `LibraryItem` no tenía ForeignKeys ni constraints

### Solución implementada

**`library_service/db/models.py`** — Modelos corregidos:

1. **Nuevo modelo `Tenant`** que refleja la tabla `tenant` del esquema SQL (`02_schema_core.sql`)
2. **`UserLibrary`**: Agregado `ForeignKey("tenant.id")` a `tenant_id`, `UniqueConstraint("tenant_id", "user_id")`
3. **`LibraryLocation`**: Agregado `ForeignKey("user_library.id", ondelete="CASCADE")`, `UniqueConstraint("library_id", "name")`
4. **`LibraryItem`**: Agregado `ForeignKey("user_library.id", ondelete="CASCADE")` a `library_id`, `ForeignKey("library_location.id", ondelete="SET NULL")` a `location_id`, `UniqueConstraint` de pile, `CheckConstraint("quantity >= 0")`
5. **Nota:** `catalog_item_id` NO tiene FK en el modelo SQLAlchemy (es referencia cross-service; la FK se mantiene a nivel DB)

**`library_service/db/repository.py`** — Auto-provisioning de tenants:

Nuevo método `_ensure_tenant_exists(tenant_id)` que crea un registro en `tenant` si no existe. Se llama automáticamente desde `get_or_create_library()` antes de crear un `UserLibrary`.

**Tests actualizados:**
- `test_api.py` y `test_advanced_filters.py`: Reemplazado `TEST_TENANT_ID` hardcodeado por fixture `ensure_test_tenant`

---

## Causa 3: NATS Consumers No Ejecutándose (RESUELTO)

### Problema

El test `test_e2e_complete_card_ingestion_flow` verifica el flujo completo:
```
Ingest → (NATS evt.ingest.accepted.v1) → Catalog Consumer → (NATS evt.catalog.resolved.v1) → Library Consumer → Library DB
```

Este flujo requería que los **consumers y outbox relays** NATS estuvieran corriendo, pero `docker-compose.yml` solo iniciaba los servidores HTTP (`serve`).

Los consumers/outbox relays faltantes:
- `ingest-service outbox-relay` — **FALTABA** — publica eventos desde outbox a NATS
- `catalog-service consumer` — consume `evt.ingest.accepted.v1`, resuelve cartas
- `catalog-service outbox-relay` — publica eventos desde outbox a NATS
- `library-service consumer` — consume `evt.catalog.resolved.v1`, almacena en librería
- `library-service outbox-relay` — publica eventos desde outbox a NATS

**Causa raíz:** El **ingest-outbox-relay** no existía como container separado. Cuando un usuario hace POST a /ingest, el evento se escribe en la tabla `outbox` pero nunca se publicaba a NATS porque no había relay corriendo.

### Solución implementada

**`infra/docker-compose.yml`** — Agregados 5 containers de workers:

1. **Anchor YAML `&ingest-env`** para reutilizar configuración
2. **`ingest-outbox-relay`** — Nuevo container (líneas 620-637)
3. **`catalog-consumer`** — Container separado (líneas 518-537)
4. **`catalog-outbox-relay`** — Container separado (líneas 538-557)
5. **`library-consumer`** — Container separado (líneas 559-578)
6. **`library-outbox-relay`** — Container separado (líneas 580-599)

Ejemplo del container `ingest-outbox-relay`:
```yaml
ingest-outbox-relay:
  build:
    context: ..
    dockerfile: microservices/ingest/Dockerfile
  container_name: mtcg-ingest-outbox
  command: ["python", "-m", "ingest_service.main", "outbox-relay"]
  environment:
    <<: *ingest-env
    NATS_CLIENT_ID: ingest-service-outbox
  depends_on:
    postgres:
      condition: service_healthy
    __REDACTADO_NATS_USER_PASS__
      condition: service_healthy
    nats-setup:
      condition: service_completed_successfully
  restart: unless-stopped
  networks:
    - mtcg-network
```

**Patrón de ejecución:**
- Los servicios HTTP (`serve`) se ejecutan en containers `mtcg-ingest`, `mtcg-catalog`, `mtcg-library`
- Los workers NATS se ejecutan en containers separados con comandos `consumer` y `outbox-relay`
- Todos comparten la misma DB PostgreSQL y el mismo NATS
- Cada container tiene su propio `NATS_CLIENT_ID` para identificación en NATS

---

## Configuración de Producción vs Desarrollo

| Variable | Desarrollo (docker-compose) | Producción |
|----------|---------------------------|------------|
| `BFF_AUTH_RATE_LIMIT_MAX_PER_IP` | 100 | 10 (default) |
| `BFF_AUTH_RATE_LIMIT_MAX_PER_EMAIL` | 20 | 5 (default) |
| `BFF_AUTH_RATE_LIMIT_WINDOW_SECONDS` | 300 | 900 (default) |
| `BFF_AUTH_RATE_LIMIT_LOCKOUT_SECONDS` | 60 | 3600 (default) |

---

## Verificación

```bash
# Levantar infraestructura (incluye todos los consumers y outbox relays)
cd infra && docker compose up -d --build

# Verificar que todos los containers están corriendo
docker compose ps | grep -E "ingest|catalog|library"

# Deberías ver:
# - mtcg-ingest (HTTP API)
# - mtcg-ingest-outbox (outbox relay)
# - mtcg-catalog (HTTP API)
# - mtcg-catalog-consumer (consume evt.ingest.accepted.v1)
# - mtcg-catalog-outbox (outbox relay)
# - mtcg-library (HTTP API)
# - mtcg-library-consumer (consume evt.catalog.resolved.v1)
# - mtcg-library-outbox (outbox relay)

# Ejecutar tests E2E del BFF
cd microservices/bff && source .venv/bin/activate
pytest tests/ -v --tb=__REDACTADO_INTERNAL_API_SECRET__ -rs

# Resultado: ✅ 755 passed, 0 skipped, 0 failed
```

**Logs útiles para debugging:**
```bash
# Ver logs del ingest-outbox-relay (debería mostrar eventos publicados)
docker compose logs -f ingest-outbox-relay

# Ver logs del catalog-consumer (debería mostrar eventos consumidos)
docker compose logs -f catalog-consumer

# Ver logs del library-consumer
docker compose logs -f library-consumer
```
