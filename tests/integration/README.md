# BFF Integration Tests

Tests de integración del BFF API Gateway con servicios downstream reales.

## Requisitos

### Servicios Corriendo

Todos los servicios deben estar corriendo en sus puertos por defecto:

| Servicio | Puerto | URL |
|----------|--------|-----|
| Catalog Service | 8001 | http://localhost:8001 |
| Library Service | 8002 | http://localhost:8002 |
| Ingest Service | 8003 | http://localhost:8003 |
| Search Service | 8004 | http://localhost:8004 |
| BFF API Gateway | 8000 | http://localhost:8000 |

### Infraestructura

- **PostgreSQL**: `localhost:5432`
- **NATS**: `localhost:4222` (con streams `S_EVT`, `S_CMD`, `S_SYS`, `S_DLQ`)

### Datos de Prueba

**IMPORTANTE**: El Catalog Service debe tener datos importados desde Scryfall:

```bash
cd microservices/catalog
source .venv/bin/activate
catalog-service import-catalog
```

## Ejecutar Tests

### Ejecutar todos los tests de integración

```bash
cd microservices/bff
source .venv/bin/activate
pytest tests/integration/ -v
```

### Ejecutar solo tests de un servicio específico

```bash
# Solo Catalog Service
pytest tests/integration/test_catalog_service.py -v

# Solo Library Service
pytest tests/integration/test_library_service.py -v

# Solo Search Service
pytest tests/integration/test_search_service.py -v

# Solo Ingest Service
pytest tests/integration/test_ingest_service.py -v
```

### Ejecutar solo tests E2E

```bash
pytest tests/integration/test_e2e_complete_flow.py -v
```

### Ejecutar con markers

```bash
# Solo tests marcados como integration
pytest tests/integration/ -m integration -v

# Solo tests marcados como e2e
pytest tests/integration/ -m e2e -v
```

## Estructura de Tests

```
tests/integration/
├── conftest.py                      # Fixtures compartidas
├── test_catalog_service.py          # Tests con Catalog Service real
├── test_library_service.py          # Tests con Library Service real
├── test_search_service.py           # Tests con Search Service real
├── test_ingest_service.py           # Tests con Ingest Service real
└── test_e2e_complete_flow.py        # Tests E2E completos
```

## Variables de Entorno

Opcionalmente, puedes override las URLs de los servicios:

```bash
export CATALOG_SERVICE_URL="http://localhost:8001"
export LIBRARY_SERVICE_URL="http://localhost:8002"
export SEARCH_SERVICE_URL="http://localhost:8004"
export INGEST_SERVICE_URL="http://localhost:8003"

pytest tests/integration/ -v
```

## Fixtures Disponibles

### Clientes HTTP

- `catalog_client`: Cliente para Catalog Service real
- `library_client`: Cliente para Library Service real
- `search_client`: Cliente para Search Service real
- `ingest_client`: Cliente para Ingest Service real

### Health Checks

- `verify_catalog_service`: Verifica que Catalog esté corriendo
- `verify_library_service`: Verifica que Library esté corriendo
- `verify_search_service`: Verifica que Search esté corriendo
- `verify_ingest_service`: Verifica que Ingest esté corriendo

### Datos de Prueba

- `sample_catalog_card`: Datos de carta de catálogo
- `sample_library_item`: Datos de item de biblioteca
- `sample_ingestion_item`: Datos de item de ingesta

## Ejemplos de Tests

### Test Básico

```python
@pytest.mark.integration
async def test_catalog_search_cards(catalog_client: AsyncClient):
    """Test searching for cards through Catalog Service."""
    response = await catalog_client.get(
        "/catalog/items",
        params={"query": "Lightning", "limit": 10},
    )

    assert response.status_code == 200
    data = response.json()
    assert "items" in data
```

### Test con Múltiples Servicios

```python
@pytest.mark.integration
@pytest.mark.e2e
async def test_e2e_search_across_services(
    catalog_client: AsyncClient,
    search_client: AsyncClient,
):
    """Test search across Catalog and Search services."""
    results = await asyncio.gather(
        catalog_client.get("/catalog/items", params={"query": "Lightning"}),
        search_client.post("/search", json={"query": "Lightning"}),
    )

    for response in results:
        assert response.status_code == 200
```

## Troubleshooting

### Tests se saltan con "skip"

Si los tests se están saltando, verifica:

1. **Servicios corriendo**: `docker compose ps` o verifica los puertos
2. **Health endpoints**: `curl http://localhost:8001/health`
3. **Catalog importado**: `catalog-service search "Lightning"`

### Timeouts

Si hay timeouts, los servicios pueden estar lentos o no responding:

```bash
# Ver logs de servicios
docker compose logs -f catalog
docker compose logs -f library
```

### Errores de Conexión

```bash
# Ver que los puertos estén escuchando
netstat -tulpn | grep -E '8000|8001|8002|8003|8004'
```

## Conteo de Tests

| Archivo | Tests |
|---------|-------|
| test_catalog_service.py | ~20 |
| test_library_service.py | ~25 |
| test_search_service.py | ~20 |
| test_ingest_service.py | ~20 |
| test_e2e_complete_flow.py | ~10 |
| **TOTAL** | **~95** |
