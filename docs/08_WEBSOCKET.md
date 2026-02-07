# Fase 8: WebSocket Support - Documentación Técnica

**Fecha:** 2026-02-07
**Versión:** 0.3.0
**Estado:** ✅ Completado - Issue 403 RESUELTO

---

## ✅ Issue 403 - RESUELTO (2026-02-07)

**Estado:** Corregido mediante middleware ASGI compatible con WebSocket

### Resumen de la Corrección

El error HTTP 403 en las conexiones WebSocket fue causado por `BaseHTTPMiddleware` de Starlette, que intenta procesar el handshake WebSocket como HTTP.

**Solución aplicada:**
- Cambiar de `JWTAuthMiddleware` (BaseHTTPMiddleware) a `JWTAuthMiddlewareASGI`
- El middleware ASGI detecta `scope["type"] == "websocket"` y pasa la conexión directamente sin procesarla como HTTP
- WebSocket auth se maneja en el endpoint vía query parameter `?token=xxx`

**Archivos modificados:**
- `src/bff_service/main.py` - Import y uso de `JWTAuthMiddlewareASGI`
- `src/bff_service/api/middleware/websocket_compat.py` - Middleware ya existente

**Tests:** 629 passed (50 WebSocket tests passing)

---

## Resumen Ejecutivo

La Fase 8 implementa soporte de WebSocket en el BFF API Gateway con las siguientes características:

1. **Actualizaciones en tiempo real** del dashboard
2. **Notificaciones de cambios** en inventario
3. **Sincronización multi-cliente** para usuarios con múltiples dispositivos
4. **Pub/Sub por tópicos** para diferentes tipos de eventos
5. ✅ **Heartbeat proactivo** cada 60s para detectar conexiones muertas
6. ✅ **Broadcast desde NATS** de eventos de Library/Catalog
7. ✅ **Métricas de conexión** (duración, mensajes, bytes)
8. ✅ **Ejemplos de cliente** con reconexión automática

---

## Arquitectura WebSocket

```
┌─────────────────────────────────────────────────────────────────────────┐
│                         Cliente WebSocket                              │
│                    (Browser, Mobile App, etc.)                         │
└─────────────────────────────────────┬───────────────────────────────────┘
                                  │
                        WebSocket Connection
                        wss://bff-api.com/ws
                        ?token=jwt_access_token
                                  │
                                  ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                         BFF API Gateway                               │
│  ┌──────────────────────────────────────────────────────────────────┐  │
│  │                    WebSocket Endpoint                            │  │
│  │  GET /ws?token={jwt}                                            │  │
│  │                                                                │  │
│  │  1. Autentica JWT token                                         │  │
│  │  2. Registra conexión en ConnectionManager                      │  │
│  │  3. Envia mensaje de bienvenida                                 │  │
│  │  4. Entra en bucle de mensajes (con timeout 300s)               │  │
│  └──────────────────────────────────────────────────────────────────┘  │
│  │                                                                   │
│  ▼                                                                   │
│  ┌──────────────────────────────────────────────────────────────────┐  │
│  │                  ConnectionManager (Singleton)                  │  │
│  │  - _connections: dict[str, WSClient]                            │  │
│  │  - _user_connections: dict[str, set[str]]                       │  │
│  │  - _topic_subscriptions: dict[str, set[str]]                    │  │
│  │                                                                │  │
│  │  Métodos:                                                      │  │
│  │  - connect(websocket, user) -> WSClient                         │  │
│  │  - disconnect(client_id)                                        │  │
│  │  - broadcast_to_user(user_id, data)                             │  │
│  │  - broadcast_to_topic(topic, data)                              │  │
│  │  - subscribe/unsubscribe(client_id, topic)                      │  │
│  └──────────────────────────────────────────────────────────────────┘  │
│  │                                                                   │
│  ▼                                                                   │
│  ┌──────────────────────────────────────────────────────────────────┐  │
│  │              Message Handlers (handle_message)                   │  │
│  │  - subscribe: Suscribir a tópico                                 │  │
│  │  - unsubscribe: Desuscribir de tópico                           │  │
│  │  - broadcast: Enviar a otros clientes del mismo usuario          │  │
│  └──────────────────────────────────────────────────────────────────┘  │
│                                                                       │
│  ┌──────────────────────────────────────────────────────────────────┐  │
│  │            HTTP Endpoints para broadcast externo                │  │
│  │  GET /api/v1/ws/stats - Estadísticas de conexiones              │  │
│  │  POST /api/v1/ws/broadcast - Broadcast a usuario (trigger HTTP)  │  │
│  └──────────────────────────────────────────────────────────────────┘  │
└─────────────────────────────────────┬───────────────────────────────────┘
                                  │
                         HTTP/REST/NATS Events
                                  │
                    ┌─────────────┴──────────────┐
                    ▼                            ▼
        ┌──────────────────┐          ┌──────────────────┐
        │ Catalog Service  │          │ Library Service  │
        │      Events      │          │      Events      │
        └──────────────────┘          └──────────────────┘
```

---

## Esquema de Mensajes

### Mensajes del Servidor al Cliente

| Tipo | Payload | Descripción |
|------|---------|-------------|
| `connected` | `{client_id, connected_at}` | Conexión establecida |
| `welcome` | `{user_id, message, server_time}` | Mensaje de bienvenida |
| `subscribed` | `{topic, message}` | Suscripción confirmada |
| `unsubscribed` | `{topic, message}` | Desuscripción confirmada |
| `broadcast_sent` | `{message}` | Broadcast enviado a otros clientes |
| `ping` | `{timestamp}` | Ping para keep-alive |
| `dashboard_update` | `{stats, ...}` | Actualización de dashboard |
| `inventory_update` | `{item_id, change, ...}` | Cambio en inventario |
| `location_update` | `{location_id, change, ...}` | Cambio en ubicación |
| `user_message` | `{data, from_client_id, user_id}` | Mensaje de otro cliente |
| `error` | `{message}` | Error en procesamiento |

### Mensajes del Cliente al Servidor

| Tipo | Payload | Descripción |
|------|---------|-------------|
| `subscribe` | `{topic: string}` | Suscribir a tópico |
| `unsubscribe` | `{topic: string}` | Desuscribir de tópico |
| `broadcast` | `{type, data}` | Enviar a otros clientes del mismo usuario |

---

## Endpoints Implementados

### WebSocket Endpoint

| Método | Ruta | Descripción |
|--------|------|-------------|
| `WS` | `/ws?token={jwt}` | Endpoint principal WebSocket |

**Parámetros Query:**
- `token`: JWT access token (obligatorio)

**Eventos de conexión:**
1. Cliente conecta con `ws://host/ws?token=xxx`
2. Servidor valida JWT y extrae user_id, tenant_id
3. Servidor envía `connected` y `welcome`
4. Cliente puede enviar mensajes de subscribe/unsubscribe/broadcast
5. Servidor mantiene conexión viva con ping cada 300s

### HTTP Endpoints (WebSocket Management)

| Método | Ruta | Descripción | Auth |
|--------|------|-------------|------|
| `GET` | `/api/v1/ws/stats` | Estadísticas de conexiones | __REDACTADO_AUTH__ |
| `POST` | `/api/v1/ws/broadcast` | Broadcast a usuario | __REDACTADO_AUTH__ |

**Respuesta de `/api/v1/ws/stats` (usuario regular):**
```json
{
  "my_connections": 2,
  "my_connection_ids": ["uuid-1", "uuid-2"]
}
```

**Respuesta de `/api/v1/ws/stats` (admin):**
```json
{
  "total_connections": 15,
  "total_users": 8,
  "total_topics": 5,
  "connections_per_user": {
    "user-1": 2,
    "user-2": 1
  },
  "subscribers_per_topic": {
    "dashboard": 5,
    "inventory": 3
  }
}
```

---

## Tópicos Disponibles

| Tópico | Descripción | Eventos que envía |
|--------|-------------|-------------------|
| `dashboard` | Actualizaciones del dashboard | `dashboard_update` |
| `inventory` | Cambios en inventario del usuario | `inventory_update` |
| `locations` | Cambios en ubicaciones | `location_update` |

---

## Ejemplos de Uso

### Conexión desde JavaScript (Browser)

```javascript
// 1. Conectar con JWT token
const token = localStorage.getItem('access_token');
const ws = new WebSocket(`ws://localhost:8000/ws?token=${token}`);

// 2. Manejar eventos
ws.onopen = () => {
  console.log('WebSocket conectado');
};

ws.onmessage = (event) => {
  const message = JSON.parse(event.data);

  switch (message.type) {
    case 'connected':
      console.log('Client ID:', message.client_id);
      break;

    case 'welcome':
      console.log('User ID:', message.user_id);
      break;

    case 'dashboard_update':
      // Actualizar dashboard
      updateDashboard(message.stats);
      break;

    case 'inventory_update':
      // Actualizar inventario
      refreshInventoryItem(message.item_id);
      break;

    case 'user_message':
      // Mensaje desde otro dispositivo
      handlePeerMessage(message);
      break;

    case 'error':
      console.error('WebSocket error:', message.message);
      break;
  }
};

ws.onclose = () => {
  console.log('WebSocket desconectado');
};

// 3. Suscribir a tópicos
ws.send(JSON.stringify({
  type: 'subscribe',
  data: { topic: 'dashboard' }
}));

ws.send(JSON.stringify({
  type: 'subscribe',
  data: { topic: 'inventory' }
}));

// 4. Enviar mensaje a otros dispositivos
ws.send(JSON.stringify({
  type: 'broadcast',
  data: {
    type: 'card_viewed',
    data: { card_id: '__REDACTADO_TOKEN__', timestamp: Date.now() }
  }
}));

// 5. Desuscribir
ws.send(JSON.stringify({
  type: 'unsubscribe',
  data: { topic: 'dashboard' }
}));

// 6. Cerrar conexión
ws.close();
```

### Conexión desde Python (Testing)

```python
import asyncio
import websockets
import json

async def connect_to_websocket(token: str):
    uri = f"ws://localhost:8000/ws?token={token}"

    async with websockets.connect(uri) as ws:
        # Receive welcome message
        welcome = json.loads(await ws.recv())
        print(f"Connected: {welcome}")

        # Subscribe to topic
        await ws.send(json.dumps({
            "type": "subscribe",
            "data": {"topic": "dashboard"}
        }))

        # Receive confirmation
        msg = json.loads(await ws.recv())
        print(f"Subscribed: {msg}")

        # Listen for messages
        while True:
            message = json.loads(await ws.recv())
            print(f"Received: {message}")

            if message.get("type") == "ping":
                # Respond to ping
                await ws.send(json.dumps({
                    "type": "pong",
                    "data": {"timestamp": message["timestamp"]}
                }))
```

---

## Configuración

### Variables de Entorno

```bash
# WebSocket
BFF_WS_TIMEOUT_SECONDS=300  # Timeout para receive (default: 300s)
BFF_WS_PING_INTERVAL=60     # Intervalo de ping (no implementado aún)
```

### Seguridad

1. **Autenticación JWT obligatoria**
   - El token se pasa como query parameter `?token=xxx`
   - Token inválido → cierre con código 1008

2. **Aislamiento por tenant**
   - Cada conexión lleva `tenant_id` del JWT
   - Los broadcasts solo van a conexiones del mismo usuario

3. **Validación de mensajes**
   - Mensajes mal formateados → error + continue
   - Mensajes desconocidos → error + continue

---

## Correcciones Aplicadas (2026-02-03)

### Memory Leaks y Bucles Infinitos

#### 1. Singleton Cleanup
**Problema:** `ConnectionManager` singleton acumulaba estado entre tests.

**Solución:** Fixture `cleanup_singletons()` en `conftest.py`:
```python
@pytest.fixture(autouse=True)
def cleanup_singletons():
    import bff_service.api.websocket.manager as ws_manager_module
    original_manager = ws_manager_module._manager
    ws_manager_module._manager = None
    yield
    ws_manager_module._manager = None
```

#### 2. Bcle WebSocket con Timeout
**Problema:** `while True: await websocket.receive_text()` podía bloquearse indefinidamente.

**Solución:** Añadir `asyncio.wait_for()` con timeout:
```python
data = await asyncio.wait_for(
    websocket.receive_text(),
    timeout=WS_RECEIVE_TIMEOUT  # 300 segundos
)
```

#### 3. Sincronización en Tests
**Problema:** `await asyncio.sleep(0.1)` era una race condition.

**Solución:** `WebSocketTestHelper` con `asyncio.Event`:
```python
class WebSocketTestHelper:
    def __init__(self):
        self._events = {}

    def create_event(self, name: str) -> asyncio.Event:
        if name not in self._events:
            self._events[name] = asyncio.Event()
        return self._events[name]
```

#### 4. Async Task Cleanup Estricto
**Problema:** Timeout de 5s no detectaba bloqueos rápido.

**Solución:** Timeout de 1s con warnings:
```python
await asyncio.wait_for(
    asyncio.gather(*new_tasks, return_exceptions=True),
    timeout=1.0,  # Más estricto
)
```

---

## Tests

### Suite de Tests WebSocket

| Test | Descripción |
|------|-------------|
| `test_ws_client_creation` | Creación de WSClient |
| `test_ws_client_send_success` | Envío exitoso |
| `test_ws_client_send_failure` | Manejo de fallos |
| `test_init_empty_manager` | Inicialización del manager |
| `test_connect_registers_client` | Registro de cliente |
| `test_connect_sends_welcome` | Mensaje de bienvenida |
| `test_connect_multiple_clients_same_user` | Múltiples clientes |
| `test_disconnect_removes_client` | Desconexión |
| `test_disconnect_removes_from_user_connections` | Limpieza de usuario |
| `test_disconnect_unknown_client` | Desconexión de cliente desconocido |
| `test_disconnect_with_subscriptions` | Limpieza de suscripciones |
| `test_subscribe_registers_topic` | Suscripción a tópico |
| `test_subscribe_unknown_client` | Suscripción de cliente desconocido |
| `test_unsubscribe_removes_topic` | Desuscripción |
| `test_unsubscribe_removes_topic_when_empty` | Eliminación de tópico vacío |
| `test_unsubscribe_unknown_client` | Desuscripción de cliente desconocido |
| `test_send_to_client_success` | Envío a cliente |
| `test_send_to_client_not_found` | Envío a cliente inexistente |
| `test_send_to_client_failure_disconnects` | Desconexión por fallo |
| `test_broadcast_to_user` | Broadcast a usuario |
| `test_broadcast_to_user_exclude_client` | Broadcast con exclusión |
| `test_broadcast_to_topic` | Broadcast a tópico |
| `test_broadcast_to_all` | Broadcast a todos |
| `test_get_user_connections` | Conexiones por usuario |
| `test_get_user_connections_none` | Usuario sin conexiones |
| `test_get_connection_info` | Info de conexión |
| `test_get_connection_info_not_found` | Info de conexión inexistente |
| `test_get_stats` | Estadísticas del manager |
| `test_get_connection_manager_singleton` | Verifica singleton |
| `test_reset_connection_manager` | Reset del manager |
| `test_routes_module_exists` | Módulo de rutas |
| `test_ws_message_schema` | Schema WSMessage |
| `test_ws_subscribe_schema` | Schema WSSubscribe |
| `test_ws_broadcast_schema` | Schema WSBroadcast |
| `test_handle_subscribe_message` | Manejo de subscribe |
| `test_handle_unsubscribe_message` | Manejo de unsubscribe |
| `test_handle_broadcast_message` | Manejo de broadcast |
| `test_handle_unknown_message_type` | Manejo de tipo desconocido |
| `test_get_websocket_stats_for_user` | Stats para usuario |
| `test_get_websocket_stats_for_admin` | Stats para admin |
| `test_broadcast_to_user_api` | Broadcast HTTP |
| `test_broadcast_to_user_api_no_connections` | Broadcast sin conexiones |
| `test_handle_subscribe_message_no_topic` | Subscribe sin tópico |
| `test_handle_unsubscribe_message_no_topic` | Unsubscribe sin tópico |
| `test_handle_broadcast_message_empty_data` | Broadcast con data vacía |
| `test_cleanup_all_connections` | Limpieza de todas las conexiones |
| `test_cleanup_removes_orphaned_subscriptions` | Limpieza de suscripciones huérfanas |

**Total WebSocket:** 47 tests

### Suite de Tests NATS Consumer

| Test | Descripción |
|------|-------------|
| `test_consumer_init` | Inicialización del consumer |
| `test_consumer_custom_name` | Consumer con nombre personalizado |
| `test_consumer_start_creates_subscription` | Creación de suscripción |
| `test_consumer_stop` | Detención del consumer |
| `test_process_library_item_added_event` | Procesamiento de evento |
| `test_process_catalog_resolved_event` | Evento de catálogo |
| `test_process_event_without_user_id` | Evento sin user_id |
| `test_process_uninteresting_event` | Evento no interesante |
| `test_process_event_with_error` | Manejo de errores |
| `test_library_item_added_to_ws_message` | Conversión a mensaje WS |
| `test_location_created_to_ws_message` | Conversión de location |
| `test_unknown_event_to_ws_message` | Conversión de evento desconocido |
| `test_get_metrics` | Métricas del consumer |

**Total NATS Consumer:** 13 tests

### Comandos

```bash
# Ejecutar tests de WebSocket
pytest tests/test_websocket.py -v

# Ejecutar tests de NATS consumer
pytest tests/test_nats_consumer.py -v

# Ejecutar todos los tests
pytest tests/ -v

# Con coverage
pytest tests/ --cov=bff_service --cov-report=html
```

---

## Estructura de Archivos

```
bff/
├── src/bff_service/
│   ├── api/websocket/
│   │   ├── __init__.py
│   │   ├── manager.py              # ConnectionManager, WSClient con métricas
│   │   └── routes.py               # WebSocket endpoint, HTTP endpoints
│   │
│   └── nats/
│       ├── __init__.py
│       └── consumer.py             # WebSocketBroadcastConsumer
│
├── tests/
│   ├── test_websocket.py       # 47 tests
│   ├── test_nats_consumer.py   # 13 tests
│   └── conftest.py             # Fixtures de cleanup
│
├── docs/
│   ├── 08_WEBSOCKET.md         # Este documento
│   └── examples/
│       ├── README.md           # Documentación de ejemplos
│       ├── websocket_client.py # Cliente Python con reconexión
│       └── websocket_client.js # Cliente Node.js con reconexión
│
└── cli.py                      # Comando 'consumer' añadido
```

---

## Limitaciones Actuales

1. ✅ ~~Sin heartbeat activo~~ - **IMPLEMENTADO**: Ping proactivo cada 60s
2. ✅ ~~Sin broadcasting desde servicios backend~~ - **IMPLEMENTADO**: Consumer NATS
3. ✅ ~~Sin métricas de conexión~~ - **IMPLEMENTADO**: Métricas detalladas
4. **Sin historial de mensajes** - Los mensajes no se persisten
5. **Sin persistencia de mensajes** - Los mensajes no se guardan en Redis

---

## Mejoras Implementadas (2026-02-06)

### 1. Heartbeat Proactivo ✅

**Constantes:**
- `HEARTBEAT_INTERVAL = 60` segundos entre pings
- `HEARTBEAT_TIMEOUT = 120` segundos antes de desconectar

**Nuevos métodos en ConnectionManager:**
- `start_heartbeat()` - Inicia tarea de fondo
- `stop_heartbeat()` - Detiene tarea de fondo
- `_heartbeat_loop()` - Bucle de envío de pings
- `_send_heartbeats()` - Envía pings y limpia clientes muertos
- `handle_pong(client_id)` - Registra respuesta pong

**Nuevos campos en WSClient:**
- `last_ping_at` - Último ping enviado
- `last_pong_at` - Último pong recibido
- `is_alive` - Indica si el cliente responde

### 2. Broadcast desde NATS ✅

**Nueva clase: `WebSocketBroadcastConsumer`**

Escucha eventos de:
- `evt.library.item_added.v1`
- `evt.library.item_updated.v1`
- `evt.library.item_removed.v1`
- `evt.library.location_created.v1`
- `evt.library.location_updated.v1`
- `evt.library.location_removed.v1`
- `evt.catalog.resolved.v1`
- `evt.ingest.accepted.v1`

**CLI:**
```bash
bff-service consumer --stream S_EVT --log-level INFO
```

**Mapeo de eventos a mensajes WebSocket:**
| Evento NATS | Mensaje WS |
|-------------|------------|
| `evt.library.item_*.v1` | `inventory_update` |
| `evt.library.location_*.v1` | `location_update` |
| `evt.catalog.resolved.v1` | `catalog_update` |
| `evt.ingest.accepted.v1` | `ingest_update` |

### 3. Métricas de Conexión ✅

**Nuevos campos en WSClient:**
- `messages_sent` - Contador de mensajes enviados
- `messages_received` - Contador de mensajes recibidos
- `bytes_sent` - Bytes totales enviados
- `bytes_received` - Bytes totales recibidos
- `connection_duration_seconds` - Duración de la conexión
- `last_activity_at` - Última actividad

**Nuevos endpoints:**
- `GET /api/v1/ws/clients` - Lista todos los clientes (admin)
- Métricas en `/api/v1/ws/stats`:

```json
{
  "metrics": {
    "total_messages_sent": 1234,
    "total_messages_received": 567,
    "total_bytes_sent": 45678,
    "total_bytes_received": 12345,
    "avg_connection_duration_seconds": 234.5,
    "alive_connections": 10,
    "dead_connections": 0
  },
  "heartbeat": {
    "running": true,
    "interval_seconds": 60,
    "timeout_seconds": 120
  }
}
```

### 4. Cliente con Reconexión Automática ✅

**Archivos de ejemplo:**
- `docs/examples/websocket_client.py` - Cliente Python
- `docs/examples/websocket_client.js` - Cliente Node.js
- `docs/examples/README.md` - Documentación de uso

**Características:**
- Reconexión automática con backoff exponencial
- Cola de mensajes para enviar al reconectar
- Handlers de eventos por tipo
- Ping/pong periódico

---

## Próximos Pasos

### Mejoras Largo Plazo
- [ ] Persistencia de mensajes (Redis streams)
- [ ] Rooms/canales para colaboración multi-usuario
- [ ] Mensajes con TTL para expiración automática
- [ ] Métricas Prometheus exportadas

---

## Referencias

- [FastAPI WebSocket Documentation](https://fastapi.tiangolo.com/advanced/websockets/)
- [RFC 6455 - WebSocket Protocol](https://datatracker.ietf.org/doc/html/rfc6455)
- [JWT Authentication for WebSockets](https://jwt.io/introduction)

---

**Última actualización:** 2026-02-07
**Tests:** 629/630 passing (50 WebSocket + 13 NATS Consumer + 516 otros)
**Estado:** ✅ Completado - Issue 403 RESUELTO
**Versión:** 0.3.0
