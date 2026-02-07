# Plan de Corrección - WebSocket HTTP 403

**Fecha:** 2026-02-07
**Estado:** ✅ **COMPLETADO**
**Tiempo actual:** ~30 minutos

## ✅ RESOLUCIÓN COMPLETADA

El issue fue resuelto mediante un cambio __REDACTADO_PASSWORDS__ y elegante:

**Solución aplicada:**
- Usar el middleware `JWTAuthMiddlewareASGI` ya existente en `websocket_compat.py`
- Cambiar el import en `main.py` de `JWTAuthMiddleware` a `JWTAuthMiddlewareASGI`
- Agregar `/api/v1/ws` a la lista de `skip_paths`

**Por qué funcionó:**
- `JWTAuthMiddlewareASGI` implementa ASGI puro en lugar de extender `BaseHTTPMiddleware`
- Detecta `scope["type"] == "websocket"` y pasa la conexión directamente sin procesarla como HTTP
- WebSocket maneja su propia autenticación vía query parameter `?token=xxx`

**Archivos modificados:**
- `src/bff_service/main.py` (2 cambios)

**Tests validados:**
- 629/630 passing (incluye 50 tests de WebSocket)

---

## Overview (Histórico)

Este plan describía los pasos necesarios para corregir el error HTTP 403 en las conexiones WebSocket del BFF API Gateway, causado por el uso de `BaseHTTPMiddleware` que no es compatible con WebSocket.

## Estrategia

Convertir todos los middlewares afectados de `BaseHTTPMiddleware` a middlewares ASGI puros que:
1. Detecten `scope["type"] == "websocket"`
2. Hagan passthrough para conexiones WebSocket (sin modificar)
3. Mantengan funcionalidad completa para peticiones HTTP

## Pasos de Implementación

### Fase 1: Crear Middleware Base Compatible con WebSocket

**Archivo:** `src/bff_service/api/middleware/websocket_base.py`

```python
"""Base ASGI middleware con soporte WebSocket."""

from abc import ABC, abstractmethod
from starlette.types import ASGIApp, Receive, Scope, Send

class WebSocketCompatibleMiddleware:
    """Base middleware que soporta ambos HTTP y WebSocket."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        # Passthrough para WebSocket - no procesar
        if scope["type"] == "websocket":
            await self.app(scope, receive, send)
            return

        # Procesar HTTP normalmente
        if scope["type"] == "http":
            await self.process_http(scope, receive, send)
            return

        # Otros tipos (lifespan)
        await self.app(scope, receive, send)

    @abstractmethod
    async def process_http(self, scope: Scope, receive: Receive, send: Send):
        """Procesar petición HTTP. Implementar en subclases."""
        pass
```

### Fase 2: Actualizar Prometheus Middleware (mtcg-common)

**Archivo:** `packages/mtcg-common/src/mtcg_common/metrics.py`

**Cambio __REDACTADO_AUTH__:**
```python
# ANTES (actual):
class PrometheusASGIMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        # ... código que falla con WebSocket

# DESPUÉS:
class PrometheusASGIMiddleware:
    def __init__(self, app: ASGIApp, app_name: str = "app"):
        self.app = app
        self.app_name = app_name

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        # Passthrough para WebSocket
        if scope["type"] == "websocket":
            await self.app(scope, receive, send)
            return

        # Solo HTTP
        request = Request(scope, receive)

        # ... resto de lógica de métricas
        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                # Agregar headers de métricas
            await send(message)

        await self.app(scope, receive, send_wrapper)
```

### Fase 3: Crear Middlewares WebSocket-Compatible para BFF

#### 3.1 JWT Auth Middleware

**Archivo:** `src/bff_service/api/middleware/websocket_auth.py`

```python
class JWTAuthMiddleware:
    def __init__(self, app: ASGIApp, skip_paths: list[str] | None = None):
        self.app = app
        self.skip_paths = skip_paths or []
        self._jwt_service = get_jwt_service()

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        # Passthrough para WebSocket (auth manejada en endpoint)
        if scope["type"] == "websocket":
            await self.app(scope, receive, send)
            return

        # Passthrough para skip_paths
        path = scope.get("path", "")
        if any(path.startswith(p.rstrip("*")) for p in self.skip_paths):
            await self.app(scope, receive, send)
            return

        # Validar token HTTP
        request = Request(scope, receive)
        auth_header = request.headers.get("Authorization", "")

        if auth_header.startswith("Bearer "):
            token = auth_header.removeprefix("Bearer ").strip()
            try:
                payload = self._jwt_service.validate_access_token(token)
                # Agregar al scope para que request.state lo tenga
                if "state" not in scope:
                    scope["state"] = {}
                scope["state"].update({
                    "user_id": str(payload.user_id),
                    "tenant_id": str(payload.tenant_id_uuid),
                    "email": payload.email,
                    "role": payload.role,
                })
            except Exception:
                pass  # Token inválido - dejar que route lo maneje

        await self.app(scope, receive, send)

    def __getattr__(self, name):
        """Delegar atributos a la app wrapped."""
        return getattr(self.app, name)
```

#### 3.2 Rate Limit Middleware

**Archivo:** `src/bff_service/api/middleware/websocket_rate_limit.py`

```python
class RateLimitMiddleware:
    def __init__(self, app: ASGIApp, ...):
        self.app = app
        # ... config

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        # Passthrough para WebSocket
        if scope["type"] == "websocket":
            await self.app(scope, receive, send)
            return

        # Rate limiting HTTP solo
        # ... implementación existente
```

#### 3.3 Payload Size Middleware

**Archivo:** `src/bff_service/api/middleware/websocket_payload_limit.py`

```python
class PayloadSizeMiddleware:
    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        # Passthrough para WebSocket
        if scope["type"] == "websocket":
            await self.app(scope, receive, send)
            return

        # Validación de tamaño para HTTP
        # ... implementación existente
```

#### 3.4 Security Headers Middleware

**Archivo:** `src/bff_service/api/middleware/websocket_security.py`

```python
class SecurityHeadersMiddleware:
    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        # Passthrough para WebSocket
        if scope["type"] == "websocket":
            await self.app(scope, receive, send)
            return

        # Agregar headers a respuestas HTTP
        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                # Agregar security headers
                headers.extend([
                    (b"x-content-type-options", b"nosniff"),
                    (b"x-frame-options", b"DENY"),
                    # ... más headers
                ])
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_wrapper)
```

### Fase 4: Actualizar main.py

**Archivo:** `src/bff_service/main.py`

```python
# ANTES (usa BaseHTTPMiddleware):
app.add_middleware(PrometheusASGIMiddleware, app_name="bff-service")
app.add_middleware(PayloadSizeMiddleware)
app.add_middleware(SecurityHeadersMiddleware, ...)
app.add_middleware(RateLimitMiddleware, ...)
app.add_middleware(JWTAuthMiddleware, ...)

# DESPUÉS (wrapping ASGI manual):
def create_app() -> FastAPI:
    app = FastAPI(...)

    # CORS (nativamente compatible con WebSocket)
    app.add_middleware(CORSMiddleware, ...)

    # Incluir rutas ANTES de wrapping
    app.include_router(...)
    # ... todas las rutas

    # Wrapping manual - ORDEN IMPORTANTE (último = primero en ejecutarse)
    app = WebSocketSecurityHeadersMiddleware(app, ...)
    app = WebSocketPayloadSizeMiddleware(app, ...)
    app = WebSocketRateLimitMiddleware(app, ...)
    app = WebSocketJWTAuthMiddleware(app, skip_paths=[...])
    app = PrometheusASGIMiddleware(app, app_name="bff-service")

    return app
```

### Fase 5: Testing

#### 5.1 Tests Unitarios

```python
# tests/test_websocket_middleware.py

async def test_websocket_bypasses_middleware():
    """Verificar que WebSocket pasa por middlewares sin procesamiento."""
    app = create_test_app()

    async with client.websocket_connect("/ws?token=valid") as ws:
        msg = await ws.receive_json()
        assert msg["type"] == "welcome"

async def test_http_still_protected():
    """Verificar que HTTP aún es procesado por middlewares."""
    response = await client.get("/api/v1/cards")
    assert response.status_code == 200
    # Verificar headers de seguridad presentes
    assert "x-content-type-options" in response.headers
```

#### 5.2 Tests de Integración

```bash
# Script de verificación
cd microservices/bff

# 1. Iniciar servicios
docker compose -f ../../infra/docker-compose.yml up -d

# 2. Iniciar BFF
.venv/bin/bff-service serve &

# 3. Obtener token
TOKEN=$(curl -s -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"test@example.com","password":"__REDACTADO_PASSWORD__"}' \
  | jq -r '.access_token')

# 4. Probar WebSocket
echo "Testing WebSocket connection..."
wscat -c "ws://localhost:8000/api/v1/ws?token=$TOKEN" << 'EOF'
{"type":"subscribe","data":{"topic":"library"}}
{"type":"ping"}
EOF

# 5. Verificar logs
tail -f /tmp/bff.log | grep "WebSocket"

# Esperado: Conexión establecida, mensajes recibidos
# Antes: HTTP 403
```

## Checklist de Implementación

- [ ] **Fase 1:** Crear middleware base compatible con WebSocket
  - [ ] Crear `src/bff_service/api/middleware/websocket_base.py`
  - [ ] Implementar clase base `WebSocketCompatibleMiddleware`

- [ ] **Fase 2:** Actualizar Prometheus middleware (mtcg-common)
  - [ ] Modificar `packages/mtcg-common/src/mtcg_common/metrics.py`
  - [ ] Convertir de `BaseHTTPMiddleware` a ASGI puro
  - [ ] Agregar tests en mtcg-common

- [ ] **Fase 3:** Crear middlewares WebSocket-compatible para BFF
  - [ ] Crear `websocket_auth.py` - JWT auth
  - [ ] Crear `websocket_rate_limit.py` - Rate limiting
  - [ ] Crear `websocket_payload_limit.py` - Payload size
  - [ ] Crear `websocket_security.py` - Security headers
  - [ ] Crear tests para cada middleware

- [ ] **Fase 4:** Actualizar configuración en main.py
  - [ ] Remover `app.add_middleware()` para middlewares afectados
  - [ ] Agregar wrapping manual en orden correcto
  - [ ] Verificar que CORS middleware quede primero

- [ ] **Fase 5:** Testing
  - [ ] Crear tests unitarios para cada middleware
  - [ ] Crear tests de integración WebSocket
  - [ ] Verificar que HTTP endpoints aún funcionan
  - [ ] Verificar métricas, rate limiting, headers de seguridad

- [ ] **Fase 6:** Validación final
  - [ ] Ejecutar todos los tests existentes (627 tests)
  - [ ] Probar WebSocket con cliente Python
  - [ ] Probar WebSocket con cliente JavaScript
  - [ ] Verificar logs no muestran errores
  - [ ] Documentar cambios

## Estimación de Tiempo

| Fase | Tiempo Estimado | Notas |
|------|----------------|-------|
| Fase 1: Middleware base | 30 min | Simple |
| Fase 2: Prometheus (mtcg-common) | 45 min | Requiere tests |
| Fase 3: Middlewares BFF | 90 min | 4 middlewares |
| Fase 4: Actualizar main.py | 30 min | Simple |
| Fase 5: Testing | 60 min | Unit + integración |
| Fase 6: Validación final | 30 min | Full regression |
| **Total** | **4-5 horas** | ~1 día de desarrollo |

## Riesgos y Mitigaciones

### Riesgo 1: Romper funcionalidad HTTP existente

**Mitigación:**
- Tests completos de regresión
- Verificar headers de seguridad, rate limiting, métricas

### Riesgo 2: Performance impact

**Mitigación:**
- Los middlewares solo hacen un check adicional de `scope["type"]`
- El overhead es mínimo (un if statement)

### Riesgo 3: Compatibilidad con versiones futuras

**Mitigación:**
- Usar APIs estables de Starlette ASGI
- Documentar la dependencia de scope["type"]

## Alternativas Consideradas

### Alternativa 1: Usar endpoints separados para WebSocket
- **Pros:** Simple, sin cambios de middleware
- **Cons:** Duplica rutas, inconsistente, más mantenimiento

### Alternativa 2: Deshabilitar middlewares para WebSocket
- **Pros:** Implementación __REDACTADO_PASSWORDS__
- **Cons:** Pierdo métricas, rate limiting, seguridad para WebSocket

### Alternativa 3: Usar un servidor separado para WebSocket
- **Pros:** Aislamiento completo
- **Cons:** Más infraestructura, costos adicionales

**Decisión:** Convertir middlewares a WebSocket-compatible (Alternativa elegida)

## Referencias

- [ASGI Specification](https://asgi.readthedocs.io/)
- [Starlette WebSocket](https://www.starlette.io/websocket/)
- [FastAPI Middleware](https://fastapi.tiangolo.com/tutorial/middleware/)
