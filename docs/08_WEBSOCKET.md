# Fase 8: WebSocket Support - Documentación Técnica

**Fecha:** 2026-02-03
**Versión:** 0.1.0
**Estado:** ✅ Completado (con correcciones de memory leaks)

---

## Resumen Ejecutivo

La Fase 8 implementa soporte de WebSocket en el BFF API Gateway para permitir:

1. **Actualizaciones en tiempo real** del dashboard
2. **Notificaciones de cambios** en inventario
3. **Sincronización multi-cliente** para usuarios con múltiples dispositivos
4. **Pub/Sub por tópicos** para diferentes tipos de eventos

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
| `test_init` | Inicialización del manager |
| `test_get_connection_manager_singleton` | Verifica singleton |
| `test_get_stats` | Estadísticas vacías |
| `test_get_connection_info` | Info de conexión específica |
| `test_subscribe_unsubscribe` | Suscripción a tópicos |
| `test_get_user_connections` | Conexiones por usuario |
| `test_ws_client_creation` | Creación de WSClient |
| `test_get_websocket_stats_user` | Stats para usuario |
| `test_broadcast_to_user_api` | Broadcast HTTP |
| `test_websocket_message_handling` | Manejo de mensajes |
| `test_multi_client_sync` | Sincronización multi-cliente |
| `test_topic_broadcast` | Broadcast por tópico |
| `test_disconnect_cleanup` | Limpieza al desconectar |
| `test_connection_manager_singleton_isolated` | Aislamiento entre tests |
| `test_connection_manager_state_isolated_across_tests` | Estado limpio entre tests |

**Total:** 15 tests

### Comandos

```bash
# Ejecutar tests de WebSocket
pytest tests/test_websocket.py -v

# Ejecutar todos los tests
pytest tests/ -v

# Con coverage
pytest tests/ --cov=bff_service --cov-report=html
```

---

## Estructura de Archivos

```
bff/
├── src/bff_service/api/websocket/
│   ├── __init__.py
│   ├── manager.py              # ConnectionManager, WSClient
│   └── routes.py               # WebSocket endpoint, HTTP endpoints
│
├── tests/
│   ├── test_websocket.py       # 15 tests
│   └── conftest.py             # Fixtures de cleanup
│
└── docs/
    └── 08_WEBSOCKET.md         # Este documento
```

---

## Limitaciones Actuales

1. **Sin heartbeat activo** - El ping es reactiva, no proactiva
2. **Sin reconexión automática** - El cliente debe manejar la reconexión
3. **Sin historial de mensajes** - Los mensajes no se persisten
4. **Sin broadcasting desde servicios backend** - Solo se puede broadcast desde HTTP endpoints

---

## Próximos Pasos

### Mejoras Corto Plazo
- [ ] Heartbeat/pong proactivo cada 60s
- [ ] Reconexión automática con backoff exponencial
- [ ] Broadcast desde eventos NATS del Library/Catalog

### Mejoras Largo Plazo
- [ ] Persistencia de mensajes (Redis streams)
- [ ] Rooms/canales para colaboración multi-usuario
- [ ] Mensajes con TTL para expiración automática
- [ ] Métricas de conexión (duracion, mensajes por cliente)

---

## Referencias

- [FastAPI WebSocket Documentation](https://fastapi.tiangolo.com/advanced/websockets/)
- [RFC 6455 - WebSocket Protocol](https://datatracker.ietf.org/doc/html/rfc6455)
- [JWT Authentication for WebSockets](https://jwt.io/introduction)

---

**Última actualización:** 2026-02-03
**Tests:** 15/15 passing (WebSocket)
**Estado:** ✅ Completado con correcciones de memory leaks
