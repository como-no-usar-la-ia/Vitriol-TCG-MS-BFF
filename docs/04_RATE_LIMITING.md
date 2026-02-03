# Rate Limiting - BFF API Gateway

## Overview

El BFF API Gateway implementa rate limiting a múltiples niveles para proteger los servicios downstream y prevenir abuso.

## Implementación

### Rate Limiting Middleware

**Archivo:** `src/bff_service/api/middleware/rate_limit.py`

### Niveles de Rate Limiting

| Nivel | Límite Default | Ventana | Descripción |
|-------|---------------|---------|-------------|
| Per IP | 10 req/s | 1 segundo | Protección contra burst |
| Per User | 100 req/min | 60 segundos | Por usuario autenticado |
| Per Tenant | 1000 req/hour | 3600 segundos | Por tenant |

### Algoritmo: Sliding Window

El rate limiting usa el algoritmo de **sliding window** para garantizar:
- **Límites precisos** en cualquier ventana de tiempo
- **No starvation** - las solicitudes se permiten en cuanto hay espacio
- **Distribuido** - múltiples instancias del BFF comparten estado vía Redis

### Redis vs In-Memory

| Modo | Backend | Uso |
|------|---------|-----|
| Producción | Redis | Estado distribuido |
| Testing/Dev | In-Memory | Sin dependencias |

## Configuración

### Environment Variables

```bash
# Habilitar rate limiting
BFF_RATE_LIMIT_ENABLED=true

# Redis URL (opcional, default: redis://localhost:6379/0)
BFF_RATE_LIMIT_REDIS_URL=redis://localhost:6379/0

# Límites (opcionales, ver defaults arriba)
BFF_RATE_LIMIT_PER_IP=10
BFF_RATE_LIMIT_PER_USER=100
BFF_RATE_LIMIT_PER_TENANT=1000
```

### En main.py

```python
from bff_service.api.middleware.rate_limit import RateLimitMiddleware

app.add_middleware(RateLimitMiddleware)
```

## Headers de Respuesta

El BFF agrega headers `X-RateLimit-*` a todas las respuestas:

```
X-RateLimit-IP-Limit: 10
X-RateLimit-IP-Remaining: 7
X-RateLimit-IP-Reset: 1738586400

X-RateLimit-User-Limit: 100
X-RateLimit-User-Remaining: 95
X-RateLimit-User-Reset: 1738586400

X-RateLimit-Tenant-Limit: 1000
X-RateLimit-Tenant-Remaining: 950
X-RateLimit-Tenant-Reset: 1738586400
```

## Respuesta de Rate Limit

Cuando se excede el límite:

```json
{
  "error": "Rate limit exceeded",
  "message": "Too many requests"
}
```

**Status Code:** 429 Too Many Requests

## Paths Excluidos

Los siguientes paths no están sujetos a rate limiting:
- `/health`
- `/metrics`
- `/docs`
- `/redoc`
- `/openapi.json`
- `/api/v1/auth/register`
- `/api/v1/auth/login`
- `/api/v1/auth/refresh`
- `/catalog/health`
- `/library/health`

## Tests

**Archivo:** `tests/test_rate_limit.py`

```bash
pytest tests/test_rate_limit.py -v
```

**Cobertura:**
- 8 tests para MemoryRateLimiter
- Tests para RateLimitResult
- Tests de integración

## Clases Principales

### `RateLimiter`
Rate limiter usando Redis con sliding window.

### `MemoryRateLimiter`
Rate limiter en memoria para testing/desarrollo.

### `RateLimitMiddleware`
Middleware de FastAPI que aplica rate limiting a las solicitudes.

### `RateLimitResult`
Resultado de una verificación de rate limit.
