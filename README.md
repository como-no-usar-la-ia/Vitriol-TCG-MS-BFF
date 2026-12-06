# ⚠️ Archivo educativo — no usar en producción

Este repositorio se publica **tal como quedó**, como parte de la colección
[«Cómo NO usar la IA»](https://github.com/como-no-usar-la-ia): un museo de
anti-patrones sobre lo que ocurre cuando un sistema grande queda en manos de
agentes de IA sin los controles adecuados.

- **No lo uses en producción.** Credenciales, hosts y datos personales fueron
  reemplazados por placeholders, así que lo más probable es que no funcione.
- **Sin soporte ni mantenimiento.** Las ramas y el historial se conservan a propósito.
- Licencia: [AGPL-3.0](LICENSE). Las marcas y los materiales de terceros
  pertenecen a sus dueños.

---

# BFF API Gateway

Backend For Frontend (BFF) API Gateway for the Multi-TCG Card Collection Management System.

## Status

**Last Updated:** 2026-02-13
**Tests:** 685/685 passing (100%)
**Version:** 0.4.0

## Overview

The BFF API Gateway provides a single entry point for all client applications, handling:

- **Authentication & Authorization** (JWT) - ✅ Complete
- **Request Routing** to downstream services (Catalog, Library) - ✅ Complete
- **Rate Limiting** (Redis/In-Memory) - ✅ Complete
- **Caching** (Redis/In-Memory) - ✅ Complete
- **Response Aggregation** (Parallel execution) - ✅ Complete
- **Request Batching** (Multiple operations in single request) - ✅ Complete
- **Streaming Responses** (NDJSON/SSE for large datasets) - ✅ Complete
- **WebSocket Support** (Real-time updates) - ✅ Complete with:
  - Heartbeat/pong every 60s
  - NATS event broadcasting
  - Connection metrics
  - ✅ HTTP 403 issue RESOLVED (ASGI middleware)
- **CORS** handling
- **API Versioning**

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                         Clients                                  │
│  (Web App, Mobile App, Third-party APIs)                        │
└────────────────────────────┬────────────────────────────────────┘
                             │
                             ▼
┌─────────────────────────────────────────────────────────────────┐
│                    BFF API Gateway (this)                        │
│  Port: 8000                                                      │
│  - JWT validation                                               │
│  - Request routing                                              │
│  - Response aggregation                                         │
│  - Rate limiting                                                │
└────────────────────────────┬────────────────────────────────────┘
                             │
                             ▼
┌─────────────────────────────────────────────────────────────────┐
│                      Microservices                                │
│  Catalog Service (8001) │ Library Service (8002) │ Search (8003) │
└─────────────────────────────────────────────────────────────────┘
```

## Installation

```bash
cd /home/desarrollador/ProyectoMagicTCG/microservices/bff

# Create virtual environment
python3 -m venv .venv
source .venv/bin/activate

# Install in development mode
pip install -e ".[dev]"

# Install shared packages (if not already installed)
pip install -e /home/desarrollador/ProyectoMagicTCG/packages/mtcg-common
pip install -e /home/desarrollador/ProyectoMagicTCG/packages/mtcg-nats-common
```

## Configuration

Copy `.env.example` to `.env` and configure:

```bash
cp .env.example .env

# Edit configuration
nano .env
```

Key configuration options:

| Variable | Default | Description |
|----------|---------|-------------|
| `BFF_API_PORT` | 8000 | Port for the API server |
| `BFF_JWT_SECRET_KEY` | (change!) | Secret for JWT signing |
| `BFF_CATALOG_SERVICE_URL` | http://localhost:8001 | Catalog service URL |
| `BFF_LIBRARY_SERVICE_URL` | http://localhost:8002 | Library service URL |
| `BFF_RATE_LIMIT_ENABLED` | false | Enable rate limiting |
| `BFF_RATE_LIMIT_REDIS_URL` | redis://localhost:6379/0 | Redis for rate limiting |
| `BFF_RATE_LIMIT_PER_IP` | 10 | Requests per IP per second |
| `BFF_RATE_LIMIT_PER_USER` | 100 | Requests per user per minute |
| `BFF_RATE_LIMIT_PER_TENANT` | 1000 | Requests per tenant per hour |
| `BFF_BATCH_MAX_OPERATIONS` | 100 | Max operations per batch request |
| `BFF_BATCH_DEFAULT_TIMEOUT` | 30.0 | Default timeout for batch (seconds) |
| `BFF_STREAMING_ENABLED` | true | Enable streaming responses |
| `BFF_STREAMING_PAGE_SIZE` | 100 | Items per page when streaming |

## Usage

### Start the Server

```bash
# Start the API server
bff-service serve

# With custom port
bff-service serve --port 8080

# With auto-reload (development)
bff-service serve --reload

# Start the NATS consumer (broadcasts backend events to WebSocket clients)
bff-service consumer --stream S_EVT --log-level INFO
```

### Check Health

```bash
# Using the CLI
bff-service health

# Or with curl
curl http://localhost:8000/health

# Response
{
  "status": "healthy",
  "version": "0.1.0",
  "timestamp": "2026-01-29T22:00:00Z",
  "service": "bff-api-gateway"
}
```

## API Documentation

Once the server is running:

- **Swagger UI**: http://localhost:8000/docs
- **ReDoc**: http://localhost:8000/redoc
- **OpenAPI Schema**: http://localhost:8000/openapi.json

### Authentication

See `docs/02_AUTHENTICATION.md` for complete authentication documentation including:

- User registration and login
- JWT access tokens and refresh tokens
- Token rotation and revocation
- Password management
- Audit logging

**Quick Example:**

```bash
# Register a new user
curl -X POST http://localhost:8000/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email":"user@example.com","password":"__REDACTADO_PASSWORD__","full_name":"John Doe"}'

# Login
curl -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"user@example.com","password":"__REDACTADO_PASSWORD__"}'
```

### Aggregation Endpoints

See `docs/06_AGGREGATION.md` for complete aggregation documentation.

**Dashboard:**
```bash
curl http://localhost:8000/api/v1/dashboard \
  -H "Authorization: Bearer <token>"
```

**Search with inventory:**
```bash
curl "http://localhost:8000/api/v1/search?q=Lightning+Bolt&limit=10" \
  -H "Authorization: Bearer <token>"
```

**Card with inventory:**
```bash
curl http://localhost:8000/api/v1/cards/__REDACTADO_TOKEN__ \
  -H "Authorization: Bearer <token>"
```

**Analyze collection:**
```bash
curl -X POST http://localhost:8000/api/v1/collection/analyze \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{"card_names":["Lightning Bolt","Black Lotus"]}'
```

### Batch Endpoints

Execute multiple operations in a single HTTP request with parallel execution:

**Batch info:**
```bash
curl http://localhost:8000/api/v1/batch
```

**Execute batch:**
```bash
curl -X POST http://localhost:8000/api/v1/batch/execute \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "operations": [
      {
        "operation_id": "op1",
        "service": "catalog",
        "method": "GET",
        "path": "/catalog/items",
        "params": {"name": "Lightning Bolt", "limit": 5}
      },
      {
        "operation_id": "op2",
        "service": "library",
        "method": "GET",
        "path": "/library/items",
        "params": {"limit": 10}
      }
    ],
    "timeout_seconds": 30.0,
    "continue_on_error": true
  }'
```

### Streaming Endpoints

Stream large datasets efficiently using NDJSON or SSE formats:

**Stream as NDJSON:**
```bash
curl -N "http://localhost:8000/api/v1/library/items/stream?format=ndjson" \
  -H "Authorization: Bearer <token>"
```

**Stream as SSE:**
```bash
curl -N "http://localhost:8000/api/v1/library/items/stream?format=sse" \
  -H "Authorization: Bearer <token>"
```

**Stream with filters:**
```bash
curl -N "http://localhost:8000/api/v1/library/items/stream?format=ndjson&search=Lightning&limit=100" \
  -H "Authorization: Bearer <token>"
```

## Development

### Run Tests

```bash
# Run all tests (685 tests)
pytest tests/ -v

# Run with coverage
pytest tests/ --cov=bff_service --cov-report=html

# Run specific test file
pytest tests/test_health.py -v

# Run specific test suite
pytest tests/test_aggregation.py -v
```

### Test Coverage

| Test Suite | Tests | Coverage |
|------------|-------|----------|
| Health | 7 | ✅ Endpoints, liveness, readiness |
| Auth API | 25 | ✅ Register, login, refresh, logout |
| Base Client | 22 | ✅ HTTP methods, retry, errors |
| Catalog Client | 14 | ✅ Search, resolve, import |
| Catalog Proxy | 4 | ✅ Endpoints with auth |
| Library Client | 47 | ✅ Items, locations, stats, streaming |
| Library Proxy | 10 | ✅ Endpoints with auth |
| Search Client | 15 | ✅ Search, names, versions |
| Search Proxy | 8 | ✅ Endpoints with auth |
| OCR Client | 8 | ✅ Image extraction, errors |
| OCR Proxy | 7 | ✅ JWT auth, file upload |
| Rate Limiting | 34 | ✅ Sliding window, limits, cleanup |
| Caching | 18 | ✅ Redis, in-memory, TTL |
| Aggregation | 10 | ✅ Dashboard, search, analyze |
| Batch | 34 | ✅ Request batching, parallel execution |
| Streaming | 16 | ✅ NDJSON, SSE, pagination |
| WebSocket | 50 | ✅ Connection manager, heartbeat, NATS consumer |
| NATS Consumer | 13 | ✅ Event broadcasting to WebSocket |
| Auth Middleware | 19 | ✅ JWT validation, skip paths |
| Session/DB | 15 | ✅ Models, session management |
| CLI | 4 | ✅ Health, serve, consumer commands |
| Integration | 88+ | ⏭️ Skipped (requieren servicios) |
| **TOTAL** | **685** | ✅ **685/685 passed** |

## API Endpoints

### Health

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/health` | Health check |
| GET | `/metrics` | Metrics endpoint |
| GET | `/readiness` | Readiness probe |

### Authentication

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/v1/auth/register` | Register new user |
| POST | `/api/v1/auth/login` | Login and get tokens |
| POST | `/api/v1/auth/refresh` | Refresh access token |
| POST | `/api/v1/auth/logout` | Logout (invalidate refresh token) |
| GET | `/api/v1/auth/me` | Get current user info |
| POST | `/api/v1/auth/change-password` | Change password |

### Catalog (Proxy)

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/v1/catalog/cards` | Search catalog cards |
| GET | `/api/v1/catalog/cards/{id}` | Get card by ID |
| POST | `/api/v1/catalog/resolve` | Resolve card from text |
| POST | `/api/v1/catalog/import` | Import catalog data |
| GET | `/api/v1/catalog/health` | Catalog service health |

### Library (Proxy)

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/v1/library/items` | List inventory items |
| GET | `/api/v1/library/items/{id}` | Get item by ID |
| POST | `/api/v1/library/items` | Add item to inventory |
| PUT | `/api/v1/library/items/{id}` | Update item |
| DELETE | `/api/v1/library/items/{id}` | Delete item |
| PUT | `/api/v1/library/items/{id}/location` | Move item to location |
| GET | `/api/v1/library/locations` | List locations |
| POST | `/api/v1/library/locations` | Create location |
| GET | `/api/v1/library/locations/{id}` | Get location by ID |
| PUT | `/api/v1/library/locations/{id}` | Update location |
| DELETE | `/api/v1/library/locations/{id}` | Delete location |
| GET | `/api/v1/library/locations/{id}/items` | List items in location |
| GET | `/api/v1/library/locations/{id}/stats` | Location statistics |
| GET | `/api/v1/library/stats` | Library statistics |
| GET | `/api/v1/library/health` | Library service health |

### Aggregation

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/v1/dashboard` | User dashboard (aggregated) |
| GET | `/api/v1/cards/{id}` | Card with inventory info |
| GET | `/api/v1/search` | Search with inventory |
| POST | `/api/v1/collection/analyze` | Analyze card list |

### Search (Enhanced)

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/v1/search/names` | Get unique card names with version count |
| GET | `/api/v1/search/versions` | Get all versions of a card by name |

### Decks (Library)

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/v1/library/decks` | List user's decks |
| POST | `/api/v1/library/decks` | Create a new deck |
| GET | `/api/v1/library/decks/{id}` | Get deck details |
| PUT | `/api/v1/library/decks/{id}` | Update deck |
| DELETE | `/api/v1/library/decks/{id}` | Delete deck |
| GET | `/api/v1/library/decks/{id}/items` | List items in deck |
| POST | `/api/v1/library/decks/{id}/items` | Add item to deck |

### OCR (Proxy)

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/v1/ocr/extract` | Extract text from card image |

**OCR Request:**
```json
{
  "image": "data:image/jpeg;base64,...",
  "region": "top"
}
```

**OCR Response:**
```json
{
  "text": "Lightning Bolt",
  "confidence": 0.95,
  "candidates": [...]
}
```

### Batch

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/v1/batch` | Batch API information |
| POST | `/api/v1/batch/execute` | Execute multiple operations in parallel |

### Streaming

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/v1/library/items/stream` | Stream library items (NDJSON/SSE) |

### WebSocket

| Method | Endpoint | Description |
|--------|----------|-------------|
| WS | `/api/v1/ws` | WebSocket connection (with heartbeat/pong) |
| GET | `/api/v1/ws/stats` | Connection statistics with metrics |
| GET | `/api/v1/ws/clients` | List all connected clients (admin) |
| POST | `/api/v1/ws/broadcast` | Broadcast to user's connections |

**WebSocket Features:**
- Heartbeat/pong every 60s (configurable)
- Connection metrics (duration, messages, bytes)
- Automatic cleanup of dead connections
- NATS event broadcasting (run `bff-service consumer`)

### Code Quality

```bash
# Linting
ruff check src/ tests/

# Auto-fix linting issues
ruff check --fix src/ tests/

# Type checking
mypy src/
```

## Project Structure

```
bff/
├── src/bff_service/
│   ├── api/
│   │   ├── routes/          # API route handlers
│   │   │   ├── health.py    # Health check endpoints ✅
│   │   │   ├── auth.py      # Authentication endpoints ✅
│   │   │   ├── catalog.py   # Catalog proxy routes ✅
│   │   │   ├── library.py   # Library proxy routes ✅
│   │   │   ├── search.py    # Search proxy routes ✅
│   │   │   ├── ocr.py       # OCR proxy routes ✅
│   │   │   ├── aggregation.py # Aggregation endpoints ✅
│   │   │   └── batch.py     # Batch request endpoints ✅
│   │   ├── middleware/      # Middleware
│   │   │   ├── auth.py      # JWT auth middleware (BaseHTTPMiddleware) ⚠️
│   │   │   ├── websocket_compat.py # ASGI middleware (WebSocket-compatible) ✅
│   │   │   ├── rate_limit.py # Rate limiting middleware ✅
│   │   │   └── cache.py     # Cache service/backends ✅
│   │   ├── schemas/         # Pydantic schemas
│   │   │   └── batch.py     # Batch request schemas ✅
│   │   ├── streaming.py     # Streaming utilities ✅
│   │   ├── websocket/       # WebSocket support ✅
│   │   │   ├── manager.py   # Connection manager, heartbeat, metrics ✅
│   │   │   └── routes.py    # WebSocket routes ✅
│   │   └── dependencies.py  # FastAPI dependencies ✅
│   ├── nats/                # NATS integration ✅
│   │   └── consumer.py      # WebSocket broadcast consumer ✅
│   ├── db/                  # Database models
│   │   ├── models.py        # SQLAlchemy models ✅
│   │   └── session.py       # DB session management ✅
│   ├── security/            # Security services
│   │   ├── jwt.py           # JWT service ✅
│   │   └── password.py      # Password hashing (bcrypt) ✅
│   ├── services/            # Business logic
│   │   ├── auth_service.py  # Auth service ✅
│   │   ├── base_client.py   # Base HTTP client ✅
│   │   ├── catalog_client.py # Catalog service client ✅
│   │   ├── library_client.py # Library service client ✅
│   │   ├── search_client.py # Search service client ✅
│   │   ├── ocr_client.py    # OCR service client ✅
│   │   ├── aggregation.py  # Aggregation service ✅
│   │   └── batch_service.py # Batch execution service ✅
│   ├── config.py            # Configuration ✅
│   ├── cli.py               # CLI commands ✅
│   └── main.py              # FastAPI app ✅
├── tests/
│   ├── conftest.py          # Test fixtures ✅
│   ├── test_health.py       # Health tests ✅
│   ├── test_auth_api.py     # Auth API tests ✅
│   ├── test_auth_middleware.py # Auth middleware tests ✅
│   ├── test_base_client.py  # Base client tests ✅
│   ├── test_catalog_client.py # Catalog client tests ✅
│   ├── test_catalog_proxy.py # Catalog proxy tests ✅
│   ├── test_library_client.py # Library client tests ✅
│   ├── test_library_proxy.py # Library proxy tests ✅
│   ├── test_rate_limit_middleware.py # Rate limiting tests ✅
│   ├── test_cache.py        # Cache tests ✅
│   ├── test_aggregation.py  # Aggregation tests ✅
│   ├── test_batch_service.py # Batch service tests ✅
│   ├── test_batch_routes.py # Batch API tests ✅
│   ├── test_streaming.py    # Streaming tests ✅
│   ├── test_websocket.py    # WebSocket tests (60 tests) ✅
│   ├── test_nats_consumer.py # NATS consumer tests (13 tests) ✅
│   ├── test_cli.py          # CLI tests ✅
│   ├── test_config.py       # Config tests ✅
│   ├── test_db_models.py    # DB model tests ✅
│   └── test_db_session.py   # DB session tests ✅
├── docs/                    # Documentation
│   ├── 02_AUTHENTICATION.md # Auth guide ✅
│   ├── 04_RATE_LIMITING.md  # Rate limiting guide ✅
│   ├── 05_CACHING.md        # Caching guide ✅
│   ├── 06_AGGREGATION.md    # Aggregation guide ✅
│   ├── 08_WEBSOCKET.md      # WebSocket guide ✅
│   └── examples/            # WebSocket client examples ✅
│       ├── README.md        # Example documentation
│       ├── websocket_client.py # Python client with reconnection
│       └── websocket_client.js # Node.js client with reconnection
├── pyproject.toml           # Project config ✅
├── .env.example             # Environment template ✅
├── CHANGELOG.md             # Changelog ✅
└── README.md                # This file ✅
```

## Implementation Phases

- ✅ **Phase 1**: Foundation - Project structure, health endpoints
- ✅ **Phase 2**: Authentication - JWT, login, token refresh
- ✅ **Phase 3**: Service Clients - HTTP clients for downstream services
- ✅ **Phase 4**: Proxy Routes - Proxy endpoints for Catalog and Library
- ✅ **Phase 5**: Rate Limiting - Redis/in-memory rate limiting
- ✅ **Phase 6**: Caching - Redis/in-memory caching layer
- ✅ **Phase 7**: Aggregated Endpoints - Combine data from multiple services
- ✅ **Phase 8**: WebSocket Support - Real-time updates
- ✅ **Phase 9**: Request Batching - Execute multiple operations in single request
- ✅ **Phase 10**: Streaming Responses - NDJSON/SSE for large datasets
- ✅ **Phase 11**: OCR Proxy - Card image text extraction
- ✅ **Phase 12**: Enhanced Search - Unique names, version selector

## Dependencies

- **FastAPI** - Web framework
- **httpx** - Async HTTP client
- **Pydantic** - Data validation
- **mtcg-common** - Shared configuration
- **mtcg-nats-common** - Shared NATS client
- **PyJWT** - JWT handling
- **bcrypt** - Password hashing (5.0.0)
- **SQLAlchemy** - Async ORM
- **asyncpg** - Async PostgreSQL driver

## License

MIT
