# Guía de Ejecución de Tests - BFF Service

## Resumen de Tests

| Categoría | Archivo | Tests | Estado |
|-----------|---------|-------|--------|
| Core | `test_health.py` | 7 | ✅ Pasando |
| Clients | `test_base_client.py` | 21 | ✅ Pasando |
| Clients | `test_catalog_client.py` | 10 | ✅ Pasando |
| Clients | `test_library_client.py` | 21 | ✅ Pasando |
| Caching | `test_cache.py` | 14 | ✅ Pasando |
| Rate Limiting | `test_rate_limit.py` | 7 | ✅ Pasando |
| Proxy | `test_catalog_proxy.py` | 4 | ✅ Pasando |
| Proxy | `test_library_proxy.py` | 10 | ✅ Pasando |
| Auth | `test_auth_api.py` | 17 | ✅ Pasando (con `--asyncio-mode=strict`) |
| **TOTAL** | | **111** | **111/111 Pasando** |

## Ejecución de Tests

### Todos los tests (excepto auth)

```bash
cd microservices/bff
source .venv/bin/activate
python -m pytest tests/ -v --ignore=tests/test_auth_api.py
```

### Tests de auth (requieren modo estricto)

Los tests de `test_auth_api.py` deben ejecutarse con **modo estricto** de pytest-asyncio porque usan fixtures async con el decorador `@pytest_asyncio.fixture`:

```bash
cd microservices/bff
source .venv/bin/activate
python -m pytest tests/test_auth_api.py -v --asyncio-mode=strict
```

### Ejecutar todos los tests (incluyendo auth)

```bash
cd microservices/bff
source .venv/bin/activate

# Ejecutar tests normales
python -m pytest tests/ -v --ignore=tests/test_auth_api.py

# Ejecutar tests de auth por separado
python -m pytest tests/test_auth_api.py -v --asyncio-mode=strict
```

### Tests individuales

```bash
# Health tests
python -m pytest tests/test_health.py -v

# Cache tests
python -m pytest tests/test_cache.py -v

# Client tests
python -m pytest tests/test_base_client.py tests/test_catalog_client.py tests/test_library_client.py -v

# Proxy tests
python -m pytest tests/test_catalog_proxy.py tests/test_library_proxy.py -v

# Auth tests (con modo estricto)
python -m pytest tests/test_auth_api.py::test_register_success -v --asyncio-mode=strict
```

## Problemas Conocidos

### Tests de auth y pytest-asyncio

**Requisito:** Los tests de `test_auth_api.py` usan fixtures async (`@pytest_asyncio.fixture`) y requieren el modo `strict` de pytest-asyncio.

**Causa:** Los fixtures async en pytest-asyncio requieren el decorador `@pytest_asyncio.fixture` y el modo `strict` para funcionar correctamente. El modo `auto` no detecta estos fixtures correctamente.

**Solución:** Ejecutar estos tests con `--asyncio-mode=strict`:
```bash
python -m pytest tests/test_auth_api.py -v --asyncio-mode=strict
```

**Cambios aplicados (2026-02-03):**
- Importado `pytest_asyncio` en `test_auth_api.py`
- Todos los fixtures async ahora usan `@pytest_asyncio.fixture`
- El test `test_login_inactive_user` usa `@pytest.mark.asyncio`
- `test_user_data` genera emails únicos con timestamp para evitar conflictos

## Requisitos de Infraestructura

### Tests que requieren servicios externos

| Test | Servicios __REDACTADO_AUTH__s |
|------|---------------------|
| `test_auth_api.py` | PostgreSQL (base de datos `mtcg_test`) |
| `test_catalog_client.py`, `test_catalog_proxy.py` | Catalog Service (opcional - usa mocks) |
| `test_library_client.py`, `test_library_proxy.py` | Library Service (opcional - usa mocks) |

### Crear base de datos para tests de auth

```bash
# Crear base de datos de pruebas
psql -h localhost -U mtcg -c "CREATE DATABASE mtcg_test;"
# Password: __REDACTADO_CLAVE_EN_DATABASE_URL__
```

### Iniciar servicios para tests (opcional)

La mayoría de los tests usan mocks y no requieren servicios reales. Si necesitas probar con servicios reales:

```bash
# Infraestructura
cd infra && docker compose up -d

# Catalog Service
cd ../microservices/catalog
.venv/bin/catalog-service serve &

# Library Service
cd ../microservices/library
.venv/bin/library-service serve &
```

## Comandos Útiles

```bash
cd microservices/bff
source .venv/bin/activate

# Ver cobertura de tests
python -m pytest tests/ --cov=bff_service --cov-report=html --ignore=tests/test_auth_api.py

# Tests con output detallado
python -m pytest tests/ -vvs --ignore=tests/test_auth_api.py

# Ejecutar solo tests fallados
python -m pytest tests/ --lf --ignore=tests/test_auth_api.py

# Tests con paralelización (requiere pytest-xdist)
python -m pytest tests/ -n auto --ignore=tests/test_auth_api.py
```

## Actualizado

**Fecha:** 2026-02-03
**Versión BFF:** 0.1.0
**Tests pasando:** 111/111 ✅

### Cambios recientes (2026-02-03)

- **Corregidos fixtures async en `test_auth_api.py`:**
  - Importado `pytest_asyncio` y cambiado todos los fixtures async a `@pytest_asyncio.fixture`
  - Añadido `@pytest.mark.asyncio` a `test_login_inactive_user`
  - `test_user_data` ahora genera emails únicos con timestamp
- **Todos los tests pasando** con el modo correcto de pytest-asyncio
