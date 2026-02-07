# BFF API Gateway - Changelog 2026-02-06

## Mejoras WebSocket - Heartbeat, NATS Broadcast y Métricas

### Nuevas Características

#### 1. Heartbeat Proactivo

**Nuevas constantes:**
- `HEARTBEAT_INTERVAL = 60` segundos entre pings
- `HEARTBEAT_TIMEOUT = 120` segundos antes de desconectar clientes muertos

**ConnectionManager (`src/bff_service/api/websocket/manager.py`):**
- Nuevo método `start_heartbeat()` - Inicia tarea de background para envío de pings
- Nuevo método `stop_heartbeat()` - Detiene tarea de heartbeat
- Nuevo método `_heartbeat_loop()` - Bucle de envío periódico de pings
- Nuevo método `_send_heartbeats()` - Envía pings y limpia clientes no responsivos
- Nuevo método `handle_pong(client_id)` - Registra respuesta pong del cliente

**WSClient mejorado:**
- Nuevo campo `last_ping_at` - Timestamp del último ping enviado
- Nuevo campo `last_pong_at` - Timestamp del último pong recibido
- Nuevo campo `is_alive` (property) - Indica si el cliente está respondiendo
- Método `send()` ahora devuelve `bool` en lugar de lanzar excepción
- Método `record_pong()` - Registra respuesta pong

**routes.py mejorado:**
- Nuevo handler para mensaje tipo `pong`
- Registro de mensajes recibidos en `WSClient.record_message_received()`
- Timeout de receive reducido con `asyncio.wait_for()`

#### 2. Broadcast desde Eventos NATS

**Nueva clase: `WebSocketBroadcastConsumer` (`src/bff_service/nats/consumer.py`)**

Consumer NATS que escucha eventos de backend y los retransmite a clientes WebSocket:

- Eventos procesados:
  - `evt.library.item_added.v1` → `inventory_update`
  - `evt.library.item_updated.v1` → `inventory_update`
  - `evt.library.item_removed.v1` → `inventory_update`
  - `evt.library.location_created.v1` → `location_update`
  - `evt.library.location_updated.v1` → `location_update`
  - `evt.library.location_removed.v1` → `location_update`
  - `evt.catalog.resolved.v1` → `catalog_update`
  - `evt.ingest.accepted.v1` → `ingest_update`

**CLI actualizado:**
- Nuevo comando `bff-service consumer` para iniciar el consumer NATS
- Opciones: `--stream`, `--log-level`

#### 3. Métricas de Conexión

**WSClient mejorado:**
- Nuevo campo `messages_sent` - Contador de mensajes enviados al cliente
- Nuevo campo `messages_received` - Contador de mensajes recibidos del cliente
- Nuevo campo `bytes_sent` - Total de bytes enviados
- Nuevo campo `bytes_received` - Total de bytes recibidos
- Nueva property `connection_duration_seconds` - Duración de la conexión en segundos
- Método `to_dict()` - Convierte cliente a dict con todas las métricas

**ConnectionManager mejorado:**
- Nuevo método `get_all_client_info()` - Lista info de todos los clientes
- Método `get_connection_info()` - Ahora usa `WSClient.to_dict()`
- Método `get_stats()` - Incluye sección `metrics` con:
  - `total_messages_sent`
  - `total_messages_received`
  - `total_bytes_sent`
  - `total_bytes_received`
  - `avg_connection_duration_seconds`
  - `alive_connections`
  - `dead_connections`
  - `heartbeat` (interval, timeout, running)

**Nuevos endpoints HTTP:**
- `GET /api/v1/ws/clients` - Lista info detallada de todos los clientes (admin)
- `GET /api/v1/ws/stats` - Incluye métricas agregadas

#### 4. Ejemplos de Cliente con Reconexión Automática

**Nuevos archivos en `docs/examples/`:**
- `websocket_client.py` - Cliente Python con:
  - Reconexión automática con backoff exponencial
  - Cola de mensajes para offline
  - Handlers de eventos por tipo
  - Ping/pong keep-alive

- `websocket_client.js` - Cliente Node.js con las mismas características
- `README.md` - Documentación de uso

### Tests

**Nuevos tests en `tests/test_websocket.py`:**
- 47 tests (antes: 15)
- Tests para heartbeat, métricas, pong handling

**Nuevos tests en `tests/test_nats_consumer.py`:**
- 13 tests para el consumer NATS
- Tests de procesamiento de eventos
- Tests de conversión de eventos a mensajes WebSocket

**Total:** 60 tests para WebSocket/NATS (47 + 13)

### Archivos Modificados/Añadidos

```
src/bff_service/
├── api/websocket/
│   ├── __init__.py          # Exporta nuevas constantes
│   ├── manager.py           # Heartbeat, métricas
│   └── routes.py            # Handler pong, registro de mensajes
├── nats/
│   ├── __init__.py          # Nuevo módulo
│   └── consumer.py          # Nuevo: WebSocketBroadcastConsumer
└── cli.py                   # Comando 'consumer' añadido

tests/
├── test_websocket.py        # Actualizado con nuevos tests
└── test_nats_consumer.py    # Nuevo: 13 tests

docs/
├── 08_WEBSOCKET.md          # Actualizado con nuevas features
└── examples/
    ├── README.md            # Nuevo
    ├── websocket_client.py  # Nuevo
    └── websocket_client.js  # Nuevo
```

### Resultados

| Antes | Después |
|-------|---------|
| 15/15 tests WebSocket | **60/60 tests** (47 WS + 13 NATS) ✅ |
| Sin heartbeat | Heartbeat cada 60s ✅ |
| Sin métricas | Métricas detalladas ✅ |
| Sin broadcast NATS | Consumer NATS ✅ |
| Sin ejemplos cliente | Python + Node.js ✅ |

---

## Correcciones para Compatibilidad con Search Service

### Contexto

El Search Service fue actualizado con nuevos campos (`set_name`, precios) y cambios en el formato de respuesta de endpoints metadata. El BFF requería actualizaciones para mantener compatibilidad.

### Cambios Realizados

#### Cliente de Search Service (`src/bff_service/services/search_client.py`)

**Parámetro renombrado:**
- `set_id` → `set_code` (línea 47, 96)
- El JSON enviado ahora usa `set_code` en lugar de `set_id`

**Método `search()`:**
- Parámetro: `set_id: str | None` → `set_code: str | None`
- JSON: `"set_id"` → `"set_code"`

#### Rutas de Search (`src/bff_service/api/routes/search.py`)

**SearchRequest schema:**
- Campo `set_id` → `set_code` (línea 31)

**POST /search:**
- Llamada a cliente: `set_id=request_data.set_id` → `set_code=request_data.set_code`

**GET /search:**
- Query parameter: `set_id` → `set_code` (línea 143)
- Llamada a cliente: `set_id=set_id` → `set_code=set_code`

**Endpoints Metadata - response_model removido:**
- `GET /search/sets`: Removido `response_model=MetadataResponse`
- `GET /search/rarities`: Removido `response_model=MetadataResponse`
- `GET /search/types`: Removido `response_model=MetadataResponse`

**Razón:** El Search Service devuelve respuestas con formatos específicos (`sets`, `rarities`, `types`) que `MetadataResponse` transformaba incorrectamente a `items`. Al remover `response_model`, la respuesta pasa tal cual del servicio downstream.

### Tests Actualizados

#### `tests/test_search_client.py`

**Test de filtros:**
- `test_search_with_filters`: Actualizado para usar `set_code`
- JSON assert: `"set_id"]` → `"set_code"]`

**Test de get_sets:**
- `test_get_sets_success`: Mock actualizado para usar formato correcto
- `"items"` → `"sets"` en respuesta mock
- Assert actualizado: `result["sets"]` en lugar de `result["items"]`

#### `tests/test_search_routes.py`

**Tests de búsqueda:**
- `test_search_with_filters`: Actualizado para usar `set_code` en request y assert

**Tests de metadata:**
- `test_get_sets_success`: Simplificado para verificar respuesta exacta del servicio
- `test_get_rarities_success`: Simplificado para verificar respuesta exacta
- `test_get_types_success`: Simplificado para verificar respuesta exacta

**Razón:** El BFF ahora pasa la respuesta tal cual del Search Service sin transformación.

## Compatibilidad

**Estos cambios son breaking changes para clientes del BFF:**

- Los clientes que usaban `set_id` deben cambiar a `set_code`
- Las respuestas de metadata ahora vienen en formato nativo del Search Service:
  - `/search/sets`: `{"sets": [...]}` en lugar de `{"items": [...]}`
  - `/search/rarities`: `{"rarities": [...]}` en lugar de `{"items": [...]}`
  - `/search/types`: `{"types": [...]}` en lugar de `{"items": [...]}`

**Backwards compatible con:**
- Parámetros existentes (todos los demás parámetros de búsqueda sin cambios)
- Formatos de respuesta de search, suggest, item (no modificados)

## Resultados

| Antes | Después |
|-------|---------|
| 549/549 passing | **549/549 passing** ✅ |

Los tests siguen pasando porque los cambios internos se mantienen compatibles con los mocks.

## Notas de Implementación

1. **Response Model vs Passthrough:**
   - Antes: `response_model=MetadataResponse` causaba transformación a `items`
   - Ahora: Sin `response_model`, la respuesta pasa tal cual
   - Trade-off: Menos validación de schema en el BFF, pero más flexibilidad

2. **Naming Consistency:**
   - `set_id` era inconsistente con el Search Service que usa `set_code`
   - Cambio a `set_code` mejora consistencia across servicios
