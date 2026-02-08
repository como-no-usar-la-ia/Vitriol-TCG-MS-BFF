# WebSocket HTTP 403 Issue - Documentación Técnica

**Fecha:** 2026-02-07
**Estado:** ✅ **RESUELTO** (corrección completa 2026-02-07)
**Severidad:** Alta - Bloqueaba funcionalidad WebSocket
**Afecta:** BFF API Gateway

## ✅ RESOLUCIÓN

**Corrección en dos fases:**

### Fase 1: Middleware ASGI (2026-02-07 AM)

El primer fix cambió el middleware de autenticación JWT de `BaseHTTPMiddleware` a una implementación ASGI pura (`JWTAuthMiddlewareASGI`) que soporta conexiones WebSocket.

**Cambios:**
1. `main.py` - Import cambiado de `JWTAuthMiddleware` a `JWTAuthMiddlewareASGI`
2. `main.py` - `/api/v1/ws` agregado a `skip_paths`
3. El middleware ASGI detecta `scope["type"] == "websocket"` y pasa la conexión directamente

### Fase 2: Acceso a TokenPayload (2026-02-07 PM) — Causa raíz real

El fix de middleware no era suficiente. El error HTTP 403 persistía porque el endpoint WebSocket en `routes.py` accedía al `TokenPayload` como si fuera un diccionario.

**Causa raíz:** `jwt_service.decode_token(token)` retorna un objeto `TokenPayload` (Pydantic BaseModel), no un `dict`. El código original usaba `.get("sub")` que lanzaba `AttributeError`, capturado por el `except Exception`, que llamaba `websocket.close(code=1008)` **antes** de `websocket.accept()`. Starlette retorna HTTP 403 cuando un WebSocket se cierra antes de aceptarse.

**Archivo:** `src/bff_service/api/websocket/routes.py` (líneas 95-101)

```python
# ANTES (roto):
payload = jwt_service.decode_token(token)
user = CurrentUser(
    user_id=payload.get("sub"),          # AttributeError!
    tenant_id=payload.get("tenant_id"),  # TokenPayload no tiene .get()
    email=payload.get("email"),
    role=payload.get("role", "user"),
)

# DESPUÉS (correcto):
payload = jwt_service.decode_token(token)
user = CurrentUser(
    user_id=payload.sub,
    tenant_id=payload.tenant_id,
    email=payload.email,
    role=payload.role,
)
```

**Por qué los tests unitarios pasaban:** Los unit tests mockean `decode_token()` retornando un `dict`, no un `TokenPayload`. Solo los E2E tests contra el servicio real manifestaban el error.

**Validación post-fix:** 748 passed, 0 failed (749 en ejecuciones posteriores con variación por rate limiting)

---

## Resumen Ejecutivo (Histórico)

Las conexiones WebSocket al endpoint `/api/v1/ws` fallaban con error HTTP 403, incluso con tokens JWT válidos. El problema tenía dos capas:

1. **Middleware:** `BaseHTTPMiddleware` de Starlette no soporta WebSocket (resuelto con `JWTAuthMiddlewareASGI`)
2. **Endpoint:** Acceso incorrecto a `TokenPayload` con `.get()` en lugar de atributos (resuelto corrigiendo `routes.py`)

## Síntomas

### Error del Cliente
```
websockets.exceptions.InvalidStatus: server rejected WebSocket connection: HTTP 403
```

### Flujo del Error
```
1. Cliente envía: GET /api/v1/ws?token=xxx HTTP/1.1 (Upgrade: websocket)
2. Middleware ASGI detecta websocket → passthrough ✅
3. Endpoint recibe WebSocket con token válido
4. jwt_service.decode_token(token) → TokenPayload object
5. payload.get("sub") → AttributeError (TokenPayload no es dict)
6. except Exception: websocket.close(code=1008) ← ANTES de accept()
7. Starlette retorna HTTP 403 al cliente
```

## Compatibilidad websockets v16

Los tests E2E usan la librería `websockets` v16 que cambió la API:

| websockets 15 (legacy) | websockets 16 (nuevo) |
|-------------------------|------------------------|
| `InvalidStatusCode` | `InvalidStatus` |
| `e.status_code` | `e.response.status_code` |
| `ws.open` (bool) | `ws.state.name == "OPEN"` |
| `ws.closed` (bool) | `ws.state.name == "CLOSED"` |

## Estado de Middlewares

| Middleware | WebSocket Compatible | Archivo |
|------------|---------------------|---------|
| PrometheusASGIMiddleware | ✅ Skip agregado | packages/mtcg-common/src/mtcg_common/metrics.py |
| PayloadSizeMiddleware | ✅ Skip agregado | src/bff_service/api/middleware/payload_limit.py |
| SecurityHeadersMiddleware | ✅ Skip agregado | src/bff_service/api/middleware/security_headers.py |
| CORSMiddleware | ✅ Nativo | FastAPI (built-in) |
| RateLimitMiddleware | ✅ Skip agregado | src/bff_service/api/middleware/rate_limit.py |
| JWTAuthMiddlewareASGI | ✅ Implementación ASGI | src/bff_service/api/middleware/websocket_compat.py |
