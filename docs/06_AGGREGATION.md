# Fase 7: Endpoints de Agregación

## Overview

Los **endpoints de agregación** combinan datos de múltiples microservicios (Catalog, Library) en una sola respuesta HTTP, reduciendo el número de roundtrips desde el frontend y mejorando el rendimiento.

## Endpoints Implementados

### 1. GET /api/v1/dashboard

**Propósito:** Obtener una vista completa del dashboard del usuario.

**Servicios agregados (en paralelo):**
- `GET /library/stats` - Estadísticas del inventario
- `GET /library/items?page=1&limit=5` - Items recientes
- `GET /library/locations` - Ubicaciones del inventario
- `GET /catalog/cards?limit=5` - Cartas populares

**Response:**
```json
{
  "stats": {
    "total_items": 150,
    "total_cards": 450,
    "foil_items": 25
  },
  "recent_items": [
    {
      "id": "...",
      "card_name": "Lightning Bolt",
      "quantity": 4,
      "condition": "near_mint",
      "location": {"name": "Main Binder"}
    }
  ],
  "locations": [
    {
      "id": "...",
      "name": "Main Binder",
      "location_type": "binder",
      "item_count": 100
    }
  ],
  "popular_cards": [
    {
      "id": "...",
      "canonical_name": "Black Lotus",
      "set_code": "LEA",
      "rarity": "rare"
    }
  ]
}
```

**Parámetros query:**
- `recent_items_limit` (1-20, default: 5)
- `popular_cards_limit` (1-20, default: 5)

### 2. GET /api/v1/cards/{card_id}

**Propósito:** Obtener una carta del catálogo con información completa del inventario del usuario.

**Servicios agregados (en paralelo):**
- `GET /catalog/cards/{card_id}` - Información de la carta
- `GET /library/items?catalog_card_id={card_id}` - Items del inventario

**Response:**
```json
{
  "card": {
    "id": "__REDACTADO_TOKEN__",
    "canonical_name": "Lightning Bolt",
    "set_code": "LEA",
    "collector_number": "235",
    "rarity": "common",
    "type_line": "Instant",
    "image_uri": "https://..."
  },
  "inventory": [
    {
      "id": "...",
      "quantity": 2,
      "condition": "near_mint",
      "language": "en",
      "is_foil": false,
      "location": {"id": "...", "name": "Main Binder"}
    },
    {
      "id": "...",
      "quantity": 2,
      "condition": "lightly_played",
      "language": "en",
      "is_foil": false,
      "location": {"id": "...", "name": "Trade Binder"}
    }
  ],
  "total_quantity": 4,
  "locations": [
    {"id": "...", "name": "Main Binder"},
    {"id": "...", "name": "Trade Binder"}
  ]
}
```

### 3. GET /api/v1/search

**Propósito:** Buscar cartas en el catálogo e incluir información de inventario del usuario.

**Servicios agregados:**
1. `GET /catalog/cards?name={query}` - Búsqueda en catálogo
2. Para cada resultado: `GET /library/items?catalog_card_id={id}` - Items del inventario

**Response:**
```json
{
  "results": [
    {
      "card": {
        "id": "abc",
        "canonical_name": "Lightning Bolt",
        "set_code": "LEA"
      },
      "inventory": [
        {"quantity": 4, "condition": "near_mint"}
      ],
      "total_in_inventory": 4
    },
    {
      "card": {
        "id": "def",
        "canonical_name": "Shock",
        "set_code": "10E"
      },
      "inventory": [],
      "total_in_inventory": 0
    }
  ],
  "total_catalog": 2,
  "total_in_inventory": 4
}
```

**Parámetros query:**
- `q` (required, 1-100 chars) - Query de búsqueda
- `limit` (1-50, default: 10) - Máximo de resultados

### 4. POST /api/v1/collection/analyze

**Propósito:** Analizar una lista de nombres de cartas, obteniendo información del catálogo e inventario.

**Servicios agregados:**
1. Para cada nombre: `POST /catalog/resolve` - Resolver carta
2. Para cada carta encontrada: `GET /library/items?catalog_card_id={id}` - Items del inventario

**Request:**
```json
{
  "card_names": [
    "Lightning Bolt",
    "Black Lotus",
    "Ancestral Recall"
  ]
}
```

**Response:**
```json
{
  "cards": [
    {
      "name": "Lightning Bolt",
      "catalog": {
        "id": "__REDACTADO_TOKEN__",
        "canonical_name": "Lightning Bolt",
        "set_code": "LEA",
        "prices": {"usd": "2.50"}
      },
      "inventory": {
        "items": [
          {"id": "...", "quantity": 4, "condition": "near_mint"}
        ],
        "total": 4
      },
      "price": {"usd": "2.50"}
    }
  ],
  "summary": {
    "total_cards": 3,
    "total_unique": 3,
    "estimated_value_usd": 25000.00
  }
}
```

## Arquitectura

```
┌─────────────────────────────────────────────────────────────────┐
│                    Aggregation Service                          │
│  ┌───────────────────────────────────────────────────────────┐ │
│  │  Parallel Executor (asyncio.gather)                       │ │
│  │  - Ejecuta llamadas a servicios en paralelo              │ │
│  │  - Timeout independiente por operación                    │ │
│  │  - Manejo de errores graceful                             │ │
│  └───────────────────────────────────────────────────────────┘ │
│  │                                                              │
│  ▼                                                              │
│  ┌───────────────────────────────────────────────────────────┐ │
│  │  Result Combiner                                           │ │
│  │  - Transforma respuestas individuales                      │ │
│  │  - Combina datos relacionados                             │ │
│  │  - Calcula derivados (totales, etc.)                      │ │
│  └───────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────┘
```

## Ventajas

| Aspecto | Sin Agregación | Con Agregación |
|---------|---------------|----------------|
| **Roundtrips** | 4-5 solicitudes | 1 solicitud |
| **Latencia** | 200-500ms | 50-100ms |
| **Complejidad Frontend** | Alta (orquestar) | Baja (render) |
| **Caching** | Parcial | Respuesta completa cacheable |
| **Error Handling** | Múltiples puntos | Centralizado |

## Manejo de Errores

### Parcial (Partial Failure)

Si un servicio falla, los demás se procesan normalmente:

```json
{
  "stats": {"total_items": 150, ...},
  "recent_items": null,  // Service timeout
  "locations": [...],
  "popular_cards": [...]
}
```

### Timeout

Cada servicio tiene un timeout independiente (default: 5s):

```python
# Servicio que excede timeout
AggregationResult(
    success=False,
    error="Timeout after 5s",
    duration_ms=5000
)
```

## Tests

**Archivo:** `tests/test_aggregation.py`

```bash
pytest tests/test_aggregation.py -v
```

**Cobertura:** 10 tests
- Dashboard endpoint (2 tests)
- Card with inventory endpoint (2 tests)
- Search with inventory endpoint (1 test)
- Collection analysis endpoint (2 tests)
- Service unit tests (2 tests)
- Parallel execution integration test (1 test)

## Clases Principales

### `AggregationService`

Servicio principal para agregación de datos.

```python
service = AggregationService(
    catalog_client=catalog_client,  # Opcional
    library_client=library_client,  # Opcional
    timeout_seconds=5.0
)

dashboard = await service.get_dashboard_data(
    tenant_id=tenant_id,
    user_id=user_id,
    recent_items_limit=5,
    popular_cards_limit=5
)
```

### `AggregateDashboardData`

Dataclass con datos del dashboard.

```python
@dataclass
class AggregateDashboardData:
    stats: dict | None = None
    recent_items: list | None = None
    locations: list | None = None
    popular_cards: list | None = None
```

### `CardWithInventory`

Carta del catálogo con inventario del usuario.

```python
@dataclass
class CardWithInventory:
    card: dict | None = None
    inventory_items: list = field(default_factory=list)
    total_quantity: int = 0
    locations: list = field(default_factory=list)
```

## Ejemplo de Uso

### Frontend (React)

```javascript
// Antes: 4 solicitudes
const [stats, setStats] = useState();
const [items, setItems] = useState();
const [locations, setLocations] = useState();
const [cards, setCards] = useState();

useEffect(() => {
  Promise.all([
    fetch('/api/v1/library/stats'),
    fetch('/api/v1/library/items?page=1&limit=5'),
    fetch('/api/v1/library/locations'),
    fetch('/api/v1/catalog/cards?limit=5')
  ]).then(/* combinar resultados */);
}, []);

// Después: 1 solicitud
const [dashboard, setDashboard] = useState();

useEffect(() => {
  fetch('/api/v1/dashboard')
    .then(r => r.json())
    .then(setDashboard);
}, []);
```

## Configuración

### Timeout

El timeout para cada servicio downstream es configurable:

```python
# En AggregationService
service = AggregationService(timeout_seconds=10.0)
```

### Limites

Los límites de resultados se controlan por parámetros query:

```bash
GET /api/v1/dashboard?recent_items_limit=10&popular_cards_limit=15
```

## Próximos Pasos

Posibles mejoras futuras:

1. **Caching de respuestas agregadas** con TTL configurable
2. **Streaming responses** para datasets grandes
3. **GraphQL** como alternativa a REST endpoints
4. **WebSocket** para actualizaciones en tiempo real del dashboard
