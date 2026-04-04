# BFF API Gateway - Resumen del Proyecto

**Fecha:** 2026-03-17
**Versión:** 0.1.0
**Estado:** ✅ Fase 8 + Seguridad + Deckbuilder + OCR + DeckCard + Proxy PDF + OCR Performance v3 Completados

---

## Resumen Ejecutivo

El BFF API Gateway es un Backend For Frontend que actúa como puerta de entrada única para las aplicaciones cliente, proporcionando:

1. **Autenticación centralizada** con JWT
2. **Enrutamiento inteligente** a microservicios downstream
3. **Rate limiting** multi-nivel (IP, Usuario, Tenant)
4. **Caching** con Redis/backend en memoria
5. **Agregación de respuestas** para optimizar roundtrips
6. **WebSocket** para actualizaciones en tiempo real

---

## Arquitectura

```
┌─────────────────────────────────────────────────────────────────────────┐
│                              CLIENTES                                  │
│                    Web App │ Mobile App │ Third-Party                │
└─────────────────────────────────────┬───────────────────────────────────┘
                                  │
                                  ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                         BFF API Gateway                               │
│                           Port: 8000                                 │
│  ┌──────────────────────────────────────────────────────────────────┐  │
│  │  JWT Middleware                                                │  │
│  │  - Valida tokens                                               │  │
│  │  - Extrae tenant_id, user_id                                   │  │
│  └──────────────────────────────────────────────────────────────────┘  │
│  │                                                                   │
│  ▼                                                                   │
│  ┌──────────────────────────────────────────────────────────────────┐  │
│  │  Rate Limiting Middleware (Redis/In-Memory)                     │  │
│  │  - IP: 10 req/s                                                │  │
│  │  - User: 100 req/min                                            │  │
│  │  - Tenant: 1000 req/hour                                       │  │
│  └──────────────────────────────────────────────────────────────────┘  │
│  │                                                                   │
│  ▼                                                                   │
│  ┌──────────────────────────────────────────────────────────────────┐  │
│  │  Aggregation Layer (Parallel Execution)                         │  │
│  │  - Dashboard                                                   │  │
│  │  - Search with inventory                                       │  │
│  │  - Card + inventory                                            │  │
│  │  - Collection analysis                                         │  │
│  └──────────────────────────────────────────────────────────────────┘  │
│  │                                                                   │
│  ▼                                                                   │
│  ┌───────────────────┬─────────────────┬──────────────────┐        │
│  │  Catalog Routes   │  Library Routes  │  Aggregation     │        │
│  └───────────────────┴─────────────────┴──────────────────┘        │
└─────────────────────────────────────┬───────────────────────────────────┘
                                  │
                    ┌───────────────┴──────────────┐
                    ▼                              ▼
        ┌──────────────────┐          ┌──────────────────┐
        │ Catalog Service  │          │ Library Service  │
        │      Port: 8001   │          │      Port: 8002   │
        └──────────────────┘          └──────────────────┘
```

---

## Fases de Implementación

| Fase | Componente | Estado | Archivos |
|------|-----------|--------|---------|
| 1 | Foundation | ✅ | health.py, config.py, cli.py |
| 2 | Authentication | ✅ | JWT middleware, auth routes, user DB |
| 3 | Service Clients | ✅ | base_client.py, catalog_client.py, library_client.py |
| 4 | Proxy Routes | ✅ | catalog.py, library.py (20 endpoints) |
| 5 | Rate Limiting | ✅ | rate_limit.py, MemoryRateLimiter, Redis backend |
| 6 | Caching | ✅ | cache.py, Redis/Memory backends |
| 7 | Aggregation | ✅ | aggregation.py, aggregation routes |
| 8 | WebSocket | ✅ | websocket/manager.py, websocket/routes.py |
| 9 | Seguridad | ✅ | auth_rate_limit.py, ip_block.py, security_headers.py |
| 10 | Deckbuilder + OCR | ✅ | deck.py, ocr.py, rules.py |
| 11 | Importación de colecciones | ✅ | import_service.py, library.py (import endpoints) |
| 12 | DeckCard + Proxy PDF | ✅ | deck.py (DeckCard CRUD), proxy_generator.py |
| 13 | OCR Performance v3 | ✅ | ocr.py: cache set codes, asyncio.gather fases 2+3, _best_fuzzy_match |

---

## Endpoints Implementados

### Totales

| Categoría | Endpoints |
|-----------|-----------|
| Health | 3 |
| Authentication | 7 |
| Catalog (Proxy) | 5 |
| Library Items + Locations | 15 |
| Aggregation | 4 |
| WebSocket | 2 HTTP + 1 WS |
| Search (hybrid + semántica) | 5 |
| OCR | 1 |
| Decks CRUD | 5 |
| Deckbuilder (validate/analyze/suggest) | 3 |
| DeckCard CRUD | 4 |
| Proxy PDF | 1 |
| Importación de colecciones | 3 |
| Rules (proxy) | 3 |
| **TOTAL** | **~62** |

### Detalle

#### Health Endpoints (3)
- `GET /health` - Health check básico
- `GET /metrics` - Métricas del servicio
- `GET /readiness` - Readiness probe

#### Authentication Endpoints (7)
- `POST /api/v1/auth/register` - Registro de usuario
- `POST /api/v1/auth/login` - Login (obtener tokens)
- `POST /api/v1/auth/refresh` - Refresh access token
- `POST /api/v1/auth/logout` - Logout (invalidar refresh token)
- `GET /api/v1/auth/me` - Info del usuario actual
- `POST /api/v1/auth/change-password` - Cambiar contraseña
- `GET /api/v1/auth/forgot-password` - Recuperar contraseña

#### Catalog Proxy Endpoints (5)
- `GET /api/v1/catalog/cards` - Buscar cartas
- `GET /api/v1/catalog/cards/{id}` - Obtener carta por ID
- `POST /api/v1/catalog/resolve` - Resolver carta desde texto
- `POST /api/v1/catalog/import` - Importar catálogo
- `GET /api/v1/catalog/health` - Health check del servicio

#### Library Items + Locations (15)

**Items:**
- `GET /api/v1/library/items` - Listar items
- `GET /api/v1/library/items/{id}` - Obtener item
- `POST /api/v1/library/items` - Agregar item
- `PUT /api/v1/library/items/{id}` - Actualizar item
- `DELETE /api/v1/library/items/{id}` - Eliminar item
- `PUT /api/v1/library/items/{id}/location` - Mover item
- `POST /api/v1/library/items/batch` - Agregar múltiples items

**Locations:**
- `GET /api/v1/library/locations` - Listar ubicaciones
- `POST /api/v1/library/locations` - Crear ubicación
- `GET /api/v1/library/locations/{id}` - Obtener ubicación
- `PUT /api/v1/library/locations/{id}` - Actualizar ubicación
- `DELETE /api/v1/library/locations/{id}` - Eliminar ubicación
- `GET /api/v1/library/locations/{id}/items` - Items de ubicación
- `GET /api/v1/library/locations/{id}/stats` - Estadísticas de ubicación

**Stats:**
- `GET /api/v1/library/stats` - Estadísticas generales

#### Importación de Colecciones (3)
- `POST /api/v1/library/import/preview` - Preview de CSV/XLSX (columnas + muestra)
- `POST /api/v1/library/import/start` - Iniciar importación en background
- `GET /api/v1/library/import/{job_id}/status` - Estado del job de importación

#### Deck CRUD (5)
- `POST /api/v1/decks` - Crear mazo
- `GET /api/v1/decks` - Listar mazos
- `GET /api/v1/decks/{id}` - Obtener mazo
- `PATCH /api/v1/decks/{id}` - Actualizar mazo
- `DELETE /api/v1/decks/{id}` - Eliminar mazo

#### Deckbuilder (3)
- `POST /api/v1/decks/{id}/validate` - Validar mazo contra reglas de formato
- `GET /api/v1/decks/{id}/analyze` - Análisis completo (mana curve, colores, tipos)
- `GET /api/v1/decks/{id}/suggestions` - Sugerencias de cartas

#### DeckCard CRUD (4) — lista abstracta del mazo
- `POST /api/v1/decks/{id}/cards` - Agregar carta al mazo
- `GET /api/v1/decks/{id}/cards` - Listar cartas del mazo con owned_count/proxy_count
- `PATCH /api/v1/decks/{id}/cards/{card_id}` - Actualizar cantidad o arte de proxy
- `DELETE /api/v1/decks/{id}/cards/{card_id}` - Eliminar carta del mazo

#### Proxy PDF (1)
- `GET /api/v1/decks/{id}/proxy-pdf` - Generar PDF imprimible de proxies del mazo
  - Descarga imágenes de cartas, layout 3×3 en A4 (63×88mm por carta)
  - Param `include_sideboard=true` para incluir sideboard
  - Usa `proxy_image_uri` si está seteado, sino `image_uri`
  - Retorna `application/pdf` con header `Content-Disposition: attachment`

#### OCR (1)
- `POST /api/v1/ocr/extract` - Extrae datos de carta desde imagen (multilingual pipeline)

#### Search (5)
- `GET /api/v1/search` - Búsqueda full-text con filtros
- `POST /api/v1/search/hybrid` - Búsqueda híbrida (full-text + semántica)
- `GET /api/v1/search/sets` - Listar sets disponibles
- `GET /api/v1/search/by-translated-name` - Búsqueda por nombre traducido
- `GET /api/v1/search/by-any-translated-name` - Búsqueda en todos los idiomas

#### Rules Proxy (3)
- `GET /api/v1/rules/{game}/formats` - Listar formatos del juego
- `GET /api/v1/rules/{game}/formats/{format}` - Detalle de formato
- `GET /api/v1/rules/{game}/banned/{format}` - Cartas baneadas en formato

#### Aggregation Endpoints (4)
- `GET /api/v1/dashboard` - Dashboard del usuario (agregado)
- `GET /api/v1/cards/{id}` - Carta con inventario
- `GET /api/v1/search` - Búsqueda con inventario
- `POST /api/v1/collection/analyze` - Análisis de colección

#### WebSocket Endpoints (3)
- `WS /ws` - Endpoint principal WebSocket (con autenticación JWT)
- `GET /api/v1/ws/stats` - Estadísticas de conexiones WebSocket
- `POST /api/v1/ws/broadcast` - Broadcast a conexiones del usuario

---

## Tests

### Cobertura Total

```
============================== 953 passed ==============================
```

| Suite | Tests | Descripción |
|-------|-------|-------------|
| test_health.py | 7 | Health endpoints, liveness, readiness |
| test_auth_api.py | 17 | Registro, login, tokens, password |
| test_base_client.py | 22 | HTTP methods, retry, error handling |
| test_catalog_client.py | 14 | Search, resolve, import, health |
| test_catalog_proxy.py | 4 | Endpoints proxy con auth |
| test_library_client.py | 15 | Items, locations, stats |
| test_library_proxy.py | 10 | Endpoints proxy con auth |
| test_rate_limit.py | 10 | Sliding window, limits, headers, memory leaks |
| test_cache.py | 21 | Redis/in-memory, TTL, serialization, LRU, cleanup |
| test_aggregation.py | 10 | Dashboard, search, analyze, parallel |
| test_websocket.py | 15 | WebSocket, manager, subscriptions, sync |
| test_auth_rate_limit.py | 20 | Auth rate limiting |
| test_security_headers_middleware.py | 13 | Security headers |
| test_payload_limit_middleware.py | 10 | Payload size limiting |
| test_ip_block_middleware.py | 16 | IP blocking service |
| test_deck_routes.py | ~34 | Deck CRUD, deckbuilder, DeckCard, proxy PDF |
| test_deck_client.py | ~30 | LibraryServiceClient deck methods |
| test_import_routes.py | 11 | Importación CSV/XLSX |
| test_proxy_generator.py | 13 | Motor PDF de proxies |
| test_ocr_routes.py | 28 | OCR pipeline completo (cache set codes, fases paralelas) |
| **TOTAL** | **~953** | **100% passing** |

---

## Estructura del Proyecto

```
bff/
├── src/bff_service/
│   ├── api/
│   │   ├── routes/
│   │   │   ├── health.py          # 3 endpoints
│   │   │   ├── auth.py            # 7 endpoints
│   │   │   ├── catalog.py         # 5 endpoints
│   │   │   ├── library.py         # 15+ endpoints (items, locations, import)
│   │   │   ├── deck.py            # Deck CRUD + deckbuilder + DeckCard + proxy PDF
│   │   │   ├── search.py          # Búsqueda full-text + híbrida
│   │   │   ├── ocr.py             # Pipeline OCR multilingual
│   │   │   ├── rules.py           # Proxy a Rules Service
│   │   │   ├── game.py            # Juegos y formatos
│   │   │   ├── batch.py           # Batch operations
│   │   │   └── aggregation.py     # 4 endpoints
│   │   ├── websocket/
│   │   │   ├── manager.py         # ConnectionManager, WSClient
│   │   │   └── routes.py          # WebSocket endpoint, HTTP endpoints
│   │   ├── middleware/
│   │   │   ├── auth.py            # JWT authentication
│   │   │   ├── rate_limit.py      # Rate limiting
│   │   │   ├── cache.py           # Caching layer
│   │   │   ├── payload_limit.py   # Payload size limiting
│   │   │   ├── ip_block.py        # IP blocking service
│   │   │   └── security_headers.py # Security headers
│   │   └── dependencies.py        # FastAPI dependencies
│   ├── db/
│   │   ├── models.py              # SQLAlchemy models
│   │   └── session.py             # DB session management
│   ├── security/
│   │   ├── jwt.py                 # JWT service
│   │   ├── password.py            # Password hashing (bcrypt)
│   │   └── auth_rate_limit.py     # Auth rate limiting
│   ├── services/
│   │   ├── auth_service.py        # Auth business logic
│   │   ├── base_client.py         # Base HTTP client
│   │   ├── catalog_client.py      # Catalog service client
│   │   ├── library_client.py      # Library service client (items, decks, DeckCard)
│   │   ├── search_client.py       # Search service client
│   │   ├── vector_client.py       # Vector/semantic search client
│   │   ├── ocr_client.py          # OCR service client
│   │   ├── rules_client.py        # Rules service client
│   │   ├── import_service.py      # Job store + background import CSV/XLSX
│   │   ├── query_parser.py        # Extrae filtros de queries en ES/EN
│   │   ├── proxy_generator.py     # Motor PDF de proxies (fpdf2 + Pillow)
│   │   └── aggregation.py         # Aggregation service
│   ├── config.py                  # Configuration (pydantic-settings)
│   ├── cli.py                     # CLI commands
│   └── main.py                    # FastAPI application
│
├── tests/                         # ~953 tests
│   ├── conftest.py                # Shared fixtures
│   ├── test_proxy_generator.py    # 13 tests — motor PDF proxies
│   ├── test_deck_routes.py        # ~34 tests — Deck + DeckCard + proxy PDF
│   ├── test_deck_client.py        # ~30 tests — LibraryServiceClient deck methods
│   ├── test_import_routes.py      # 11 tests — importación CSV/XLSX
│   └── ...                        # resto de suites
│
├── docs/
│   ├── 02_AUTHENTICATION.md
│   ├── 03_PHASE_4_PROXY_ROUTES.md
│   ├── 04_RATE_LIMITING.md
│   ├── 05_CACHING.md
│   ├── 06_AGGREGATION.md
│   ├── 07_PROJECT_SUMMARY.md      # Este archivo
│   ├── 08_WEBSOCKET.md
│   └── 12_SECURITY.md
│
├── pyproject.toml                 # Project configuration
├── .env.example                   # Environment variables template
└── README.md                      # Project overview
```

---

## Configuración

### Variables de Entorno

```bash
# API
BFF_API_PORT=8000

# JWT
BFF_JWT_SECRET_KEY=change-this-secret-key
BFF_JWT_ACCESS_TOKEN_EXPIRE_MINUTES=60

# Servicios Downstream
BFF_CATALOG_SERVICE_URL=http://localhost:8001
BFF_LIBRARY_SERVICE_URL=http://localhost:8002

# Rate Limiting
BFF_RATE_LIMIT_ENABLED=true
BFF_RATE_LIMIT_REDIS_URL=redis://localhost:6379/0

# Aggregation
BFF_AGGREGATION_TIMEOUT_SECONDS=5.0
```

---

## Dependencias

| Paquete | Versión | Uso |
|---------|---------|-----|
| FastAPI | >=0.110.0 | Web framework |
| httpx | >=0.26.0 | Async HTTP client |
| Pydantic | >=2.6.0 | Data validation |
| PyJWT | >=2.8.0 | JWT handling |
| bcrypt | >=4.0.0 | Password hashing |
| SQLAlchemy | >=2.0.0 | Async ORM |
| asyncpg | >=0.29.0 | PostgreSQL driver |
| redis | >=5.0.1 | Rate limiting & caching |
| structlog | >=24.1.0 | Structured logging |
| thefuzz | >=0.22.0 | Fuzzy matching para validación OCR |
| openpyxl | >=3.1.0 | Parsing de archivos XLSX en importación |
| fpdf2 | >=2.7.9 | Generación de PDF de proxies |
| Pillow | >=10.0.0 | Procesamiento de imágenes para proxy PDF |

---

## Módulo de Proxy PDF (`services/proxy_generator.py`)

### Descripción

Motor de generación de PDF imprimibles con proxies de cartas TCG. Permite descargar e imprimir el mazo completo en formato A4 con tarjetas de 63×88mm (tamaño estándar TCG).

### Arquitectura

```
GET /api/v1/decks/{id}/proxy-pdf
        │
        ▼
LibraryServiceClient.get_deck_cards()   ← Library Service: cartas con image_uri
        │
        ▼
cards_from_deck_response()              ← convierte a ProxyCard
        │
        ▼
ProxyGenerator.generate()
  ├── _fetch_images()                   ← httpx: descarga imágenes (caché en memoria)
  │       ├── usa proxy_image_uri si existe (arte alternativo)
  │       └── fallback a image_uri
  └── _build_pdf()                      ← fpdf2: genera PDF
          ├── layout 3×3 por página (A4)
          ├── _draw_card_image()        ← imagen real
          └── _draw_card_placeholder() ← fallback si no hay imagen
        │
        ▼
Response(content=pdf_bytes, media_type="application/pdf")
```

### Parámetros del endpoint

| Param | Default | Descripción |
|-------|---------|-------------|
| `include_sideboard` | `false` | Si incluir cartas del sideboard |

### Comportamiento

- Cada `DeckCard.quantity` genera N celdas en el PDF (4x Lightning Bolt = 4 celdas)
- Si `proxy_image_uri` está seteado, usa esa imagen en lugar de `image_uri`
- Cartas sin imagen: placeholder gris con el nombre centrado
- Caché en memoria por sesión para no descargar la misma imagen dos veces
- Sideboard excluido por defecto; `?include_sideboard=true` para incluirlo

### Clases

- **`ProxyCard`**: carta a imprimir (card_name, quantity, image_uri, proxy_image_uri, is_sideboard)
- **`ProxyGeneratorOptions`**: opciones (include_sideboard, copies_override)
- **`ProxyGenerator`**: motor principal, acepta `httpx.AsyncClient` opcional para tests

---

## Próximos Pasos

### Completado ✅
- Fase 8 WebSocket
- Revisión de Seguridad
- Deckbuilder (validate/analyze/suggest)
- OCR multilingual pipeline
- DeckCard CRUD (lista abstracta del mazo)
- Proxy PDF generator
- Importación CSV/XLSX
- OCR Performance v3: cache set codes TTL 300s, asyncio.gather fases 2+3, _best_fuzzy_match, single SearchServiceClient

### Pendiente
- **Flutter Chunk 4**: rediseño Deck Detail con DeckCard
- **Flutter Chunk 5**: pantalla ProxyGenerator (seleccionar cartas + descargar PDF)

---

## Comandos Útiles

```bash
# Instalación
cd /home/desarrollador/ProyectoMagicTCG/microservices/bff
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

# Servidor
bff-service serve
bff-service serve --port 8080
bff-service serve --reload

# Tests
pytest tests/ -v
pytest tests/ --cov=bff_service --cov-report=html

# Linting
ruff check src/ tests/
ruff check --fix src/ tests/

# Type checking
mypy src/
```

---

**Última actualización:** 2026-03-17
**Tests:** ~953/~953 passing
**Endpoints:** ~62 implementados
**Dependencias nuevas:** fpdf2 2.8.7, Pillow 12.1.1, openpyxl, thefuzz
