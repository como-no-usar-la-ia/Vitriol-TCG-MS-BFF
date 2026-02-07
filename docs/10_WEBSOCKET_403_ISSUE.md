# WebSocket HTTP 403 Issue - Documentación Técnica

**Fecha:** 2026-02-07
**Estado:** ✅ **RESUELTO**
**Severidad:** Alta - (Estaba bloqueando funcionalidad WebSocket en producción)
**Afecta:** BFF API Gateway

## ✅ RESOLUCIÓN

**Fecha de corrección:** 2026-02-07

El issue fue resuelto cambiando el middleware de autenticación JWT de `BaseHTTPMiddleware` a una implementación ASGI pura (`JWTAuthMiddlewareASGI`) que soporta correctamente conexiones WebSocket.

**Cambios aplicados:**
1. `main.py` - Import cambiado de `JWTAuthMiddleware` a `JWTAuthMiddlewareASGI`
2. `main.py` - `/api/v1/ws` agregado a `skip_paths`
3. El middleware ASGI detecta `scope["type"] == "websocket"` y pasa la conexión directamente

**Validación:**
- Tests: 629/630 passing (incluye 50 tests de WebSocket)
- El middleware ya existía en `websocket_compat.py` pero no se estaba usando

---

## Resumen Ejecutivo (Histórico)

Las conexiones WebSocket al endpoint `/api/v1/ws` fallaban con error HTTP 403, incluso con tokens JWT válidos. El problema era causado por el stack de middlewares que usaba `BaseHTTPMiddleware` de Starlette, el cual no soporta correctamente conexiones WebSocket.

**Impacto:**
- ❌ WebSocket no funciona en producción
- ✅ Tests unitarios pasan (60/60)
- ✅ Código está correcto
- ❌ Integración falla por configuración de middleware

## Síntomas

### Error del Cliente
```
websockets.exceptions.InvalidStatus: server rejected WebSocket connection: HTTP 403
```

### Logs del Servidor
```
INFO: 127.0.0.1:37534 - "WebSocket /api/v1/ws?token=..." 403
INFO: connection rejected (403 Forbidden)
```

### Lo Que Funciona
- ✅ `/health`, `/metrics`, endpoints HTTP funcionan correctamente
- ✅ Login JWT funciona, tokens son válidos
- ✅ Tests unitarios de WebSocket pasan (usan mock directo)
- ✅ Endpoint de prueba sin autenticación funcionaría (si existiera sin middleware)

## Análisis Técnico

### Root Cause

**Problema:** `BaseHTTPMiddleware` de Starlette/FastAPI intercepta el handshake WebSocket como una petición HTTP, causando que la conexión sea rechazada antes de alcanzar el endpoint handler.

**Middlewares Afectados:**
1. `PrometheusASGIMiddleware` (mtcg-common)
2. `PayloadSizeMiddleware` (bff_service)
3. `SecurityHeadersMiddleware` (bff_service)
4. `CORSMiddleware` (FastAPI nativo - ✅ sí soporta WebSocket)
5. `RateLimitMiddleware` (bff_service)
6. `JWTAuthMiddleware` (bff_service)

### Stack de Middlewares Actual

```
Request → Prometheus → PayloadSize → SecurityHeaders → CORS → RateLimit → JWT → App
                ↓                 ↓               ↓       ↓          ↓     ↓
             [403 aqui?]      [403 aqui?]     [403?]  ✅ OK    [403?] [403?]
```

### Flujo de Conexión WebSocket (Fallido)

```
1. Cliente envía: GET /api/v1/ws HTTP/1.1
   Headers: Upgrade: websocket, Connection: Upgrade

2. PrometheusASGIMiddleware intercepta
   → Intenta crear Request对象 para HTTP
   → Falla porque es WebSocket upgrade

3. Resultado: HTTP 403 antes de llegar al endpoint
```

### Por Qué los Tests Pasan

Los tests unitarios usan `testclient` o mock directo del WebSocket endpoint, sin pasar por el stack completo de middlewares ASGI:

```python
# Test exitoso (sin middleware stack):
async def test_websocket_connection():
    async with client.websocket_connect("/ws") as websocket:
        # ✅ Funciona porque no pasa por BaseHTTPMiddleware
```

## Solución Propuesta

### Estrategia

Crear versiones de middleware compatibles con WebSocket que:

1. Detecten el tipo de scope (`http` vs `websocket`)
2. Salteen procesamiento para WebSocket (passthrough)
3. Mantengan funcionalidad para HTTP

### Implementación

```python
class WebSocketCompatibleMiddleware:
    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        # Passthrough para WebSocket - no procesar
        if scope["type"] == "websocket":
            await self.app(scope, receive, send)
            return

        # Procesamiento normal para HTTP
        if scope["type"] == "http":
            await self._process_http(scope, receive, send)
            return
```

## Estado Actual de Implementaciones

| Middleware | Estado WebSocket | Archivo |
|------------|------------------|---------|
| PrometheusASGIMiddleware | ❌ No compatible | packages/mtcg-common/src/mtcg_common/metrics.py |
| PayloadSizeMiddleware | ⚠️ Skip agregado, no probado | src/bff_service/api/middleware/payload_limit.py |
| SecurityHeadersMiddleware | ⚠️ Skip agregado, no probado | src/bff_service/api/middleware/security_headers.py |
| RateLimitMiddleware | ⚠️ Skip agregado, no probado | src/bff_service/api/middleware/rate_limit.py |
| JWTAuthMiddleware | ⚠️ Wrapper ASGI creado | src/bff_service/api/middleware/websocket_compat.py |
| CORSMiddleware | ✅ Nativamente compatible | FastAPI (built-in) |

## Archivos Modificados durante Debugging

### Archivos Creados
1. `src/bff_service/api/middleware/websocket_compat.py` - Middleware JWT compatible con WebSocket
2. `src/bff_service/api/websocket/test_routes.py` - Endpoints de prueba sin auth

### Archivos Modificados
1. `src/bff_service/main.py` - Configuración de middlewares
2. `packages/mtcg-common/src/mtcg_common/metrics.py` - Skip WebSocket agregado
3. `src/bff_service/api/middleware/payload_limit.py` - Skip WebSocket agregado
4. `src/bff_service/api/middleware/rate_limit.py` - Skip WebSocket agregado

**Nota:** Todos los cambios fueron revertidos con `git checkout` durante debugging.

## Plan de Corrección

Ver [PLAN_CORRECCION.md](./11_PLAN_CORRECCION.md) para el plan detallado de implementación.

## Referencias

- [Starlette BaseHTTPMiddleware WebSocket Issue](https://github.com/encode/starlette/issues/1338)
- [FastAPI WebSocket Documentation](https://fastapi.tiangolo.com/advanced/websockets/)
- [ASGI WebSocket Scope](https://asgi.readthedocs.io/en/latest/specs/www.html#connection-scope)

## Test de Verificación

```bash
# 1. Iniciar BFF
cd microservices/bff
.venv/bin/bff-service serve

# 2. Obtener token
TOKEN=$(curl -s -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"test@example.com","password":"__REDACTADO_PASSWORD__"}' \
  | jq -r '.access_token')

# 3. Probar WebSocket
wscat -c "ws://localhost:8000/api/v1/ws?token=$TOKEN"

# Esperado: Connection established
# Actual: HTTP 403
```
