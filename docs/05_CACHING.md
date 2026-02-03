# Caching - BFF API Gateway

## Overview

El BFF API Gateway implementa un sistema de caching con backend Redis para cachear respuestas de servicios downstream (Catalog, Library, etc.), reduciendo la carga y mejorando los tiempos de respuesta.

## Implementación

### Cache Service

**Archivo:** `src/bff_service/api/middleware/cache.py`

### Patrón: Cache-Aside

```
┌─────────┐      Miss       ┌─────────────────┐
│ Client  │ ───────────────> │ Downstream      │
└─────────┘                 │ Service         │
     ^                      └─────────────────┘
     │                              │
     │ Hit                         │
     └──────────────────────────────┘
              │
              ▼
     ┌─────────────┐
     │ Redis Cache │
     │ (TTL: 5min) │
     └─────────────┘
```

### Backends Disponibles

| Backend | Descripción | Uso |
|---------|-------------|-----|
| `RedisCacheBackend` | Redis distribuido | Producción |
| `MemoryCacheBackend` | In-memory | Testing/Desarrollo |

## Configuración

### Environment Variables

```bash
# TTL default en segundos (default: 300 = 5 minutos)
CACHE_DEFAULT_TTL=300

# Redis URL
BFF_CACHE_REDIS_URL=redis://localhost:6379/0
```

### Uso en Código

```python
from bff_service.api.middleware.cache import CacheService, RedisCacheBackend

# Crear cache service
backend = RedisCacheBackend("redis://localhost:6379/0")
cache = CacheService(backend=backend, default_ttl=300)

# Generar cache key
key = cache.make_key("catalog", "cards", "Lightning Bolt", limit=10)

# Obtener del cache
cached = await cache.get(key)
if cached:
    return cached

# Miss: obtener del servicio
from_service = await catalog_service.search_cards(...)

# Guardar en cache
await cache.set(key, from_service, ttl_seconds=300)
return from_service
```

## Tipos de Datos Soportados

El cache usa JSON serialización, soportando:
- Diccionarios (objetos)
- Listas (arrays)
- Strings
- Números (int, float)
- Booleanos
- `None`

## Generación de Cache Keys

```python
# Keys son concatenadas con ":"
key = cache.make_key("catalog", "cards", "Lightning Bolt", 10)
# Result: "catalog:cards:Lightning Bolt:10"

# None values son filtrados
key = cache.make_key("catalog", "cards", None, "search")
# Result: "catalog:cards:search"
```

## TTL por Endpoint

| Endpoint | TTL | Justificación |
|----------|-----|---------------|
| GET /catalog/cards | 5 min | Catálogo cambia rara vez |
| GET /catalog/cards/{id} | 10 min | Cartas individuales |
| GET /library/items | 1 min | Inventario cambia frecuentemente |
| GET /library/locations | 5 min | Locations cambian poco |
| POST/PUT/DELETE | No cache | Escrituras nunca se cachean |

## Invalidación de Cache

### Invalidación por TTL
Los items expiran automáticamente después del TTL.

### Invalidación Manual

```python
# Invalidar key específica
await cache.delete(key)

# Invalidar todas las keys con prefijo
await backend.clear()
```

## Tests

**Archivo:** `tests/test_cache.py`

```bash
pytest tests/test_cache.py -v
```

**Cobertura:**
- 6 tests para MemoryCacheBackend
- 10 tests para CacheService
- 2 tests de integración

## Clases Principales

### `CacheService`
Servicio de cache con patrón cache-aside.

```python
cache = CacheService(
    backend=RedisCacheBackend(...),
    default_ttl=300,
    enabled=True
)
```

### `CacheBackend` (abstract)
Interfaz para implementaciones de cache.

### `RedisCacheBackend`
Backend de cache usando Redis.

### `MemoryCacheBackend`
Backend de cache en memoria (testing/dev).

## Consideraciones

### Seguridad
- Nunca cachear datos sensibles (tokens, passwords)
- Usar keys que incluyan tenant_id para multi-tenancy

### Performance
- El cache reduce latencia significativamente
- Redis puede manejar >100k ops/sec
- Considerar usar Redis Cluster para alta disponibilidad

### Memoria
- Configurar `maxmemory` en Redis
- Usar política de eviction `allkeys-lru`
- Monitorear uso de memoria

## Ejemplo Completo

```python
from bff_service.api.middleware.cache import CacheService, RedisCacheBackend
from bff_service.services.catalog_client import CatalogServiceClient

class CachedCatalogService:
    def __init__(self):
        self.backend = RedisCacheBackend("redis://localhost:6379/0")
        self.cache = CacheService(backend=self.backend, default_ttl=300)
        self.client = CatalogServiceClient()

    async def search_cards(self, name: str, limit: int):
        # Generar cache key
        key = self.cache.make_key("catalog", "cards", name, limit)

        # Intentar obtener del cache
        cached = await self.cache.get(key)
        if cached is not None:
            return cached

        # Cache miss: obtener del servicio
        results = await self.client.search_cards(name=name, limit=limit)

        # Guardar en cache
        await self.cache.set(key, results)

        return results

    async def close(self):
        await self.client.close()
        await self.cache.close()
```
