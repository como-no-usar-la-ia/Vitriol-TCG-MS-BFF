# Análisis de Tests del BFF API Gateway

**Fecha:** 2026-02-05
**Estado:** 549 tests passing
**Autor:** Claude Code

## Resumen Ejecutivo

El BFF tiene **549 tests** que se dividen en tres categorías:

| Categoría | Tests | Requiere servicios reales | Cobertura |
|-----------|-------|---------------------------|-----------|
| Unitarios con mocks | ~520 | ❌ No | Lógica interna, routing, middleware |
| Integración con DB | ~25 | ✅ PostgreSQL `mtcg_test` | Auth (registro, login, tokens) |
| Integración con servicios | **0** | ❌ **No existen** | **Ninguno** |

## Clasificación Detallada

### 1. Tests Unitarios con Mocks (~520 tests)

**Archivos principales:**
- `test_base_client.py` - 22 tests
- `test_catalog_client.py` - 14 tests
- `test_library_client.py` - 47 tests
- `test_search_client.py` - 17 tests
- `test_ingest_client.py` - 13 tests
- `test_catalog_proxy.py` - 4 tests
- `test_library_proxy.py` - 10 tests
- `test_search_routes.py` - 11 tests
- `test_ingest_routes.py` - 14 tests
- `test_aggregation_routes.py` - 10 tests
- `test_batch_routes.py` - 34 tests
- `test_streaming.py` - 16 tests
- `test_websocket.py` - 40 tests
- `test_auth_middleware.py` - 19 tests
- `test_rate_limit_middleware.py` - 34 tests
- `test_cache_middleware.py` - 18 tests
- `test_aggregation_service.py` - tests
- `test_batch_service.py` - tests
- `test_auth_service.py` - tests
- `test_password.py` - tests

**Características:**
```python
# Ejemplo de test con mock (test_catalog_proxy.py:66-68)
with patch(
    "bff_service.services.catalog_client.CatalogServiceClient.search_cards",
    new=AsyncMock(return_value=mock_response),  # ← Dato falso, sin HTTP real
):
    response = client.get("/api/v1/catalog/cards?name=Lightning+Bolt")
```

**Lo que verifican:**
- ✅ Lógica interna del BFF
- ✅ Routing de endpoints
- ✅ Middleware (auth, rate limiting, cache)
- ✅ Validación de requests
- ✅ Transformación de respuestas

**Lo que NO verifican:**
- ❌ Comunicación real con servicios downstream
- ❌ Puertos correctos de servicios
- ❌ Contratos de API con servicios
- ❌ Manejo de errores de red
- ❌ Timeouts de servicios

### 2. Tests de Integración con Base de Datos (~25 tests)

**Archivo:** `test_auth_api.py`

**Características:**
```python
# Usa PostgreSQL real
TEST_DATABASE_URL = "postgresql+asyncpg://__REDACTADO_URL_CON_CREDENCIAL_DE_MICROSERVICES_SEAR__@localhost:5432/mtcg_test"

# Crea tablas reales con SQLAlchemy
async with engine.begin() as conn:
    await conn.run_sync(lambda conn: Base.metadata.create_all(conn, checkfirst=True))

# Crea usuarios reales
user = AuthUser(
    email=email,
    password_hash=password_service.hash(password),
    full_name=full_name,
    is_active=is_active,
    role=role,
)
db_session.add(user)
await db_session.flush()
```

**Lo que verifican:**
- ✅ Registro de usuarios
- ✅ Login con JWT
- ✅ Refresh tokens
- ✅ Logout
- ✅ Validación de contraseñas
- ✅ Persistencia en PostgreSQL

**Requisitos:**
- PostgreSQL corriendo en `localhost:5432`
- Base de datos `mtcg_test` creada
- Usuario `mtcg` con password `__REDACTADO_CLAVE_EN_DATABASE_URL__`

### 3. Tests de Integración con Servicios Downstream (0 tests)

**Estado:** **NO EXISTEN**

**Lo que deberían verificar:**
- ❌ Comunicación HTTP real con Catalog Service
- ❌ Comunicación HTTP real con Library Service
- ❌ Comunicación HTTP real con Search Service
- ❌ Comunicación HTTP real con Ingest Service
- ❌ End-to-end: BFF → Servicio → Respuesta real

## Análisis de Cobertura

### Componentes Probados

| Componente | Tests | Cobertura |
|------------|-------|-----------|
| Health endpoints | 7 | ✅ Completa |
| Auth API (registro, login, tokens) | 25 | ✅ Completa (con DB real) |
| Auth middleware (JWT) | 19 | ✅ Completa |
| Service clients (HTTP) | 110+ | ⚠️ Solo con mocks |
| Proxy routes | 20+ | ⚠️ Solo con mocks |
| Rate limiting | 34 | ⚠️ Solo lógica interna (Redis mockeado) |
| Caching | 18 | ⚠️ Solo lógica interna (Redis mockeado) |
| Aggregation | 10 | ⚠️ Solo con mocks |
| Batch | 34 | ⚠️ Solo con mocks |
| Streaming | 16 | ✅ Completa |
| WebSocket | 40 | ✅ Completa |

## Limitaciones Actuales

### 1. Sin Tests de Integración con Servicios

**Problema:** Los tests no detectan cambios en los servicios downstream.

**Ejemplos de bugs no detectados:**
- Cambio de puerto: Catalog Service `8001` → `8002`
- Cambio de API: `/search` → `/catalog/search`
- Campo renombrado: `canonical_name` → `name`
- Servicio caído: timeouts no probados

**Evidencia:**
```python
# test_search_routes.py:77-81
with patch("bff_service.api.routes.search.SearchServiceClient") as MockClient:
    mock_client = MagicMock()
    mock_client.search = AsyncMock(return_value=mock_response)  # ← Siempre funciona
    # El test pasa aunque el Search Service esté caído
```

### 2. Redis No es Probado Realmente

**Problema:** Los fixtures de Redis existen (`redis_client`, `test_app_with_rate_limit`) pero no se usan en los tests.

**Evidencia:**
```bash
$ grep -r "redis_client" tests/*.py
tests/conftest.py  # ← Solo definido, nunca usado en tests
```

### 3. Tests de Rate Limiting y Caching son Unitarios

**Problema:** Prueban la lógica pero no la integración con Redis real.

**Ejemplo:**
```python
# test_rate_limit_middleware.py
class TestMemoryRateLimiter:  # ← Solo MemoryRateLimiter, no RedisRateLimiter
    def test_check_rate_limit_allowed(self):
        limiter = MemoryRateLimiter()  # ← En memoria, no Redis
        result = limiter.check("key", limit=10, window=60)
```

## Recomendaciones

### Prioridad 1: Tests de Integración con Servicios

Crear tests que levanten los servicios con docker-compose:

```python
# tests/integration/test_catalog_integration.py
@pytest.mark.integration
@pytest.mark.asyncio
async def test_search_cards_integration(docker_services):
    # Llama al Catalog Service REAL
    response = await client.get("/api/v1/catalog/cards?name=Lightning+Bolt")
    assert response.status_code == 200
    # Verifica que el servicio real responda correctamente
```

**Beneficios:**
- Detecta cambios de API en servicios downstream
- Verifica timeouts y retries
- Prueba error handling real
- Valida contratos entre servicios

### Prioridad 2: Tests de Rate Limiting con Redis Real

Usar el fixture `test_app_with_rate_limit` que ya existe:

```python
# test_rate_limit_middleware.py
async def test_rate_limit_with_redis(test_app_with_rate_limit):
    # Probar rate limiting con Redis real
    client = TestClient(test_app_with_rate_limit)
    for _ in range(6):
        response = client.get("/api/v1/some-endpoint")
    assert response.status_code == 429  # Too Many Requests
```

### Prioridad 3: Tests End-to-End Completos

Crear un flujo completo que toque todos los servicios:

```python
# tests/integration/test_e2e.py
async def test_complete_user_flow():
    # 1. Register user
    # 2. Login
    # 3. Submit ingestion
    # 4. Check library
    # 5. Search cards
    # 6. Logout
```

## Conclusión

**Estado actual:** Los tests del BFF son buenos para verificar la lógica interna pero **insuficientes** para detectar problemas de integración con los servicios downstream.

**Próximos pasos:**
1. Crear tests de integración con servicios reales
2. Habilitar tests de rate limiting con Redis
3. Crear tests end-to-end completos

**Archivos clave:**
- `tests/conftest.py` - Fixtures (redis_client, test_app_with_rate_limit existen pero no se usan)
- `tests/test_auth_api.py` - Únicos tests con DB real
- `tests/test_*_routes.py` - Todos usan mocks, ninguno prueba servicios reales
