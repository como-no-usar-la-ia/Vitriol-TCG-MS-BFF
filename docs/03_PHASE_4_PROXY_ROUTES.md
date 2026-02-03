# Phase 4: Proxy Routes - BFF API Gateway

## Overview

Implementación de rutas proxy en el BFF API Gateway para redirigir solicitudes a los microservicios downstream (Catalog Service y Library Service) mientras se propaga el contexto de autenticación (tenant_id, user_id) mediante headers.

## Fecha de Finalización

2026-02-02

## Arquitectura

```
┌─────────────────────────────────────────────────────────────────────────┐
│                           Cliente (Frontend)                             │
│                              HTTP/JSON                                   │
└─────────────────────────────────────────────────────────────────────────┘
                                       │
                                       ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                        BFF API Gateway                                    │
│  ┌────────────────────────────────────────────────────────────────────┐ │
│  │  JWT Middleware                                                     │ │
│  │  - Valida token                                                     │ │
│  │  - Extrae tenant_id, user_id, email, role                          │ │
│  │  - Los almacena en request.state                                   │ │
│  └────────────────────────────────────────────────────────────────────┘ │
│  │                                                                       │
│  ▼                                                                       │
│  ┌────────────────────────────────────────────────────────────────────┐ │
│  │  Proxy Routes (FastAPI Endpoints)                                  │ │
│  │  ┌──────────────────────┐  ┌──────────────────────┐                │ │
│  │  │  Catalog Proxy       │  │  Library Proxy        │ │                │ │
│  │  │  /api/v1/catalog/*   │  │  /api/v1/library/*    │ │                │ │
│  │  └──────────────────────┘  └──────────────────────┘ │                │ │
│  │           │                           │             │                │ │
│  │           ▼                           ▼             │                │ │
│  │  ┌─────────────────────────────────────────────────┐              │ │
│  │  │  AuthCurrentUser Dependency                      │              │ │
│  │  │  - Inyecta CurrentUser desde request.state        │              │ │
│  │  └─────────────────────────────────────────────────┘              │ │
│  └────────────────────────────────────────────────────────────────────┘ │
│  │                                                                       │
│  ▼                                                                       │
│  ┌────────────────────────────────────────────────────────────────────┐ │
│  │  Service Clients (HTTP Client)                                      │ │
│  │  ┌──────────────────────┐  ┌──────────────────────┐                │ │
│  │  │  CatalogServiceClient│  │  LibraryServiceClient │ │                │ │
│  │  │  - search_cards()    │  │  - list_items()      │ │                │ │
│  │  │  - resolve_card()    │  │  - add_item()        │ │                │ │
│  │  │  - get_card_by_id()  │  │  - update_item()     │ │                │ │
│  │  │  - import_catalog()  │  │  - delete_item()     │ │                │ │
│  │  │  - health_check()    │  │  - move_item()       │ │                │ │
│  │  └──────────────────────┘  │  - list_locations()  │ │                │ │
│  │                              │  - create_location() │                  │ │
│  │                              │  - get_location()    │                  │ │
│  │                              │  - update_location() │                  │ │
│  │                              │  - delete_location() │                  │ │
│  │                              │  - get_location_items() │              │ │
│  │                              │  - get_location_stats() │              │ │
│  │                              │  - get_stats()       │                  │ │
│  │                              │  - health_check()    │                  │ │
│  │                              └──────────────────────┘                  │ │
│  │                                                                       │
│  │  Propaga headers:                                                    │ │
│  │  - X-Tenant-ID: {tenant_id}                                          │ │
│  │  - X-User-ID: {user_id}                                              │ │
│  └────────────────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────────────┘
                                       │
                                       ▼
        ┌──────────────────────────────────────────────────────────────┐
        │                    Downstream Services                        │
        │  ┌──────────────────────┐  ┌──────────────────────┐          │
        │  │  Catalog Service     │  │  Library Service     │          │
        │  │  Port: 8001          │  │  Port: 8002          │          │
        │  └──────────────────────┘  └──────────────────────┘          │
        └──────────────────────────────────────────────────────────────┘
```

## Archivos Implementados

### 1. Catalog Proxy Routes
**Archivo:** `src/bff_service/api/routes/catalog.py`

**Endpoints implementados:**

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| GET | `/api/v1/catalog/cards` | Buscar cartas en el catálogo |
| GET | `/api/v1/catalog/cards/{card_id}` | Obtener carta por ID |
| POST | `/api/v1/catalog/resolve` | Resolver carta desde texto |
| POST | `/api/v1/catalog/import` | Importar catálogo desde fuente externa |
| GET | `/api/v1/catalog/health` | Health check del Catalog Service |

**Request/Response Schemas:**
- `CardSearchResponse` - Respuesta de búsqueda de cartas
- `CardResolveResponse` - Respuesta de resolución de carta
- `ImportCatalogResponse` - Respuesta de importación
- `ResolveCardRequest` - Request para resolver carta

### 2. Library Proxy Routes
**Archivo:** `src/bff_service/api/routes/library.py`

**Endpoints implementados:**

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| GET | `/api/v1/library/items` | Listar items del inventario |
| GET | `/api/v1/library/items/{item_id}` | Obtener item por ID |
| POST | `/api/v1/library/items` | Agregar item al inventario |
| PUT | `/api/v1/library/items/{item_id}` | Actualizar item |
| DELETE | `/api/v1/library/items/{item_id}` | Eliminar item |
| PUT | `/api/v1/library/items/{item_id}/location` | Mover item a ubicación |
| GET | `/api/v1/library/locations` | Listar ubicaciones |
| POST | `/api/v1/library/locations` | Crear ubicación |
| GET | `/api/v1/library/locations/{location_id}` | Obtener ubicación |
| PUT | `/api/v1/library/locations/{location_id}` | Actualizar ubicación |
| DELETE | `/api/v1/library/locations/{location_id}` | Eliminar ubicación |
| GET | `/api/v1/library/locations/{location_id}/items` | Listar items de ubicación |
| GET | `/api/v1/library/locations/{location_id}/stats` | Estadísticas de ubicación |
| GET | `/api/v1/library/stats` | Estadísticas generales |
| GET | `/api/v1/library/health` | Health check del Library Service |

**Request/Response Schemas:**
- `LibraryItemResponse` - Respuesta de item de inventario
- `LibraryItemListResponse` - Respuesta paginada de items
- `AddLibraryItemRequest` - Request para agregar item
- `UpdateLibraryItemRequest` - Request para actualizar item
- `LocationResponse` - Respuesta de ubicación
- `CreateLocationRequest` - Request para crear ubicación
- `UpdateLocationRequest` - Request para actualizar ubicación
- `LibraryStatsResponse` - Respuesta de estadísticas
- `MoveItemRequest` - Request para mover item

### 3. Configuración del Router Principal
**Archivo:** `src/bff_service/main.py` (actualizado)

```python
app.include_router(catalog_router, prefix="/api/v1", tags=["Catalog"])
app.include_router(library_router, prefix="/api/v1", tags=["Library"])
```

**JWT Auth Middleware - Skip Paths actualizados:**
```python
skip_paths=[
    "/health",
    "/metrics",
    "/docs",
    "/redoc",
    "/openapi.json",
    "/api/v1/auth/register",
    "/api/v1/auth/login",
    "/api/v1/auth/refresh",
    "/catalog/health",
    "/library/health",
]
```

## Flujo de Solicitudes

### 1. Solicitud Catalogada (GET)

```
1. Cliente → BFF: GET /api/v1/catalog/cards?name=Lightning+Bolt
   Headers: Authorization: Bearer <jwt_token>

2. BFF JWT Middleware:
   - Valida JWT token
   - Extrae tenant_id, user_id, email, role
   - Los almacena en request.state

3. BFF Catalog Proxy Route (search_cards):
   - AuthCurrentUser dependency inyecta CurrentUser desde request.state
   - Crea CatalogServiceClient
   - Llama a client.search_cards(name, user.tenant_id, user.user_id)

4. CatalogServiceClient:
   - Construye URL: http://catalog-service:8001/catalog/cards
   - Agrega headers: X-Tenant-ID, X-User-ID
   - Realiza HTTP GET request
   - Retorna respuesta JSON

5. BFF → Cliente: Respuesta JSON con cartas encontradas
```

### 2. Solicitud con Body (POST)

```
1. Cliente → BFF: POST /api/v1/library/items
   Headers: Authorization: Bearer <jwt_token>
   Body: {"catalog_card_id": "scryfall-abc123", "quantity": 4}

2. BFF JWT Middleware: (igual que arriba)

3. BFF Library Proxy Route (add_library_item):
   - AuthCurrentUser dependency inyecta CurrentUser
   - Valida request body con Pydantic (AddLibraryItemRequest)
   - Crea LibraryServiceClient
   - Llama a client.add_item(...)

4. LibraryServiceClient:
   - Construye URL: http://library-service:8002/library/items
   - Agrega headers: X-Tenant-ID, X-User-ID
   - Realiza HTTP POST request con body
   - Retorna respuesta JSON

5. BFF → Cliente: Respuesta JSON con item creado (status 201)
```

## Propagación de Contexto de Autenticación

### Headers Propagados

| Header | Valor | Descripción |
|--------|-------|-------------|
| X-Tenant-ID | `user.tenant_id` | Tenant ID del usuario autenticado |
| X-User-ID | `user.user_id` | User ID del usuario autenticado |

### Implementación en Service Clients

```python
# BaseServiceClient._build_headers()
headers = {
    "X-Tenant-ID": str(tenant_id),
    "X-User-ID": str(user_id),
}
```

### Recepción en Downstream Services

Los servicios downstream (Catalog, Library) leen estos headers para:

1. **Multi-tenancy:** Filtrar datos por tenant_id
2. **Auditoría:** Registrar qué usuario realizó la acción
3. **Seguridad:** Validar que el usuario tiene acceso a los datos solicitados

## Manejo de Errores

### BaseServiceClient - Conversión de Status Codes

| Status Code | Excepción | Descripción |
|-------------|-----------|-------------|
| 400 | BadRequestError | Solicitud inválida |
| 401 | UnauthorizedError | No autenticado |
| 403 | ForbiddenError | No autorizado |
| 404 | NotFoundError | Recurso no encontrado |
| 409 | ConflictError | Conflicto de estado |
| 422 | ValidationErrorError | Error de validación |
| 429 | RateLimitError | Rate limit excedido |
| 500+ | ServiceUnavailableError | Error del servicio (con retry) |

### Lógica de Retry

```python
# BaseServiceClient._request()
for attempt in range(self._max_retries + 1):
    try:
        response = await client.request(...)
        return self._handle_response(response)
    except httpx.NetworkError:
        if attempt < self._max_retries:
            await asyncio.sleep(2 ** attempt)  # Exponential backoff
        else:
            raise ServiceUnavailableError(...)
```

## Tests

### Suite de Tests Catalog Proxy (4 tests)

**Archivo:** `tests/test_catalog_proxy.py`

```python
class TestCatalogProxyRoutes:
    async def test_search_cards_success()
    async def test_search_cards_with_filters()
    async def test_resolve_card_success()
    async def test_catalog_health_check()
```

### Suite de Tests Library Proxy (10 tests)

**Archivo:** `tests/test_library_proxy.py`

```python
class TestLibraryProxyRoutes:
    async def test_list_items_default()
    async def test_list_items_with_filters()
    async def test_add_item_success()
    async def test_update_item_success()
    async def test_delete_item_success()
    async def test_move_item_success()
    async def test_list_locations_success()
    async def test_create_location_success()
    async def test_get_stats_success()
    async def test_library_health_check()
```

### Setup de Tests

```python
@pytest.fixture
def client(test_app, mock_user) -> Generator[TestClient, None, None]:
    """Create test client with auth bypass."""
    async def override_get_current_user():
        return mock_user

    test_app.dependency_overrides[get_current_user] = override_get_current_user

    with TestClient(test_app) as tc:
        yield tc

    test_app.dependency_overrides.clear()
```

### Resultados de Tests

```
============================== 54 passed in 2.38s ==============================
```

## Configuración

### Environment Variables

```bash
# Service URLs
CATALOG_SERVICE_URL=http://catalog-service:8001
LIBRARY_SERVICE_URL=http://library-service:8002

# Timeouts
DEFAULT_TIMEOUT=30.0
CONNECT_TIMEOUT=5.0

# Retry
MAX_RETRIES=3
```

## Pydantic Schemas

### Response Models

Los response models garantizan validación de schema y documentación automática en OpenAPI:

```python
class LibraryItemResponse(BaseModel):
    """Response schema for library item."""
    id: str
    catalog_card_id: str
    card_name: str
    quantity: int
    condition: str | None = None
    language: str | None = None
    is_foil: bool = False
    location_id: str | None = None
    location_name: str | None = None
    created_at: str
    updated_at: str

    model_config = {"from_attributes": True}
```

### Request Models

```python
class AddLibraryItemRequest(BaseModel):
    """Request schema for adding library item."""
    catalog_card_id: str = Field(..., description="Catalog card ID (e.g., Scryfall ID)")
    quantity: int = Field(..., ge=1, le=1000, description="Number of copies")
    condition: str = Field("near_mint", description="Card condition")
    language: str = Field("en", description="Card language")
    is_foil: bool = Field(False, description="Whether card is foil")
    location_id: str | None = Field(None, description="Optional location to place card in")
```

## Documentación OpenAPI

Al iniciar el BFF service, acceder a:
- **Swagger UI:** http://localhost:8000/docs
- **ReDoc:** http://localhost:8000/redoc
- **OpenAPI JSON:** http://localhost:8000/openapi.json

Los endpoints proxy incluyen:
- Descripción completa
- Parámetros con validación
- Request/Response schemas
- Tags para agrupación
- Códigos de estado esperados

## Consideraciones Importantes

### 1. Orden de Parámetros en FastAPI

Cuando se usan dependencias con defaults (como `AuthCurrentUser`), deben ir después de:
- Path parameters (sin defaults)
- Request body parameters (con Pydantic models o `Body()`)

```python
# CORRECTO
async def my_endpoint(
    item_id: str,  # Path parameter - sin default
    request_data: MyRequest,  # Body - Pydantic model
    user: AuthCurrentUser,  # Dependency con Annotated
) -> dict:

# INCORRECTO (causa SyntaxError)
async def my_endpoint(
    request_data: MyRequest,  # Body - tiene default implícito
    item_id: str,  # Path parameter - sin default
) -> dict:
```

### 2. Dependency Override en Tests

Para tests, se debe sobreescribir la función `get_current_user`, no el alias `AuthCurrentUser`:

```python
# CORRECTO
test_app.dependency_overrides[get_current_user] = override_get_current_user

# INCORRECTO (no funciona)
test_app.dependency_overrides[AuthCurrentUser] = override_get_current_user
```

### 3. Health Checks Públicos

Los endpoints de health check (`/api/v1/catalog/health`, `/api/v1/library/health`) están en `skip_paths` del JWT middleware, por lo que son accesibles sin autenticación.

## Resumen

**Phase 4: Proxy Routes** está completa con:

- ✅ 5 endpoints catalog proxy
- ✅ 15 endpoints library proxy
- ✅ 15 Pydantic schemas (request/response)
- ✅ 2 service clients con retry logic
- ✅ Propagación de contexto de autenticación
- ✅ 54 tests passing (7 health + 24 catalog client + 14 library client + 4 catalog proxy + 10 library proxy)

## Próximos Pasos

Phase 5 no definida aún. Posibles mejoras:

1. **Rate Limiting** por tenant en el BFF
2. **Caching** de respuestas de catálogo
3. **Request Aggregation** (batch multiple requests)
4. **WebSocket support** para actualizaciones en tiempo real
5. **GraphQL gateway** como alternativa a REST proxy
