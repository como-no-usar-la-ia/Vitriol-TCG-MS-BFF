# BFF API Gateway

Backend For Frontend (BFF) API Gateway for the Multi-TCG Card Collection Management System.

## Overview

The BFF API Gateway provides a single entry point for all client applications, handling:

- **Authentication & Authorization** (JWT) - ✅ Complete
- **Request Routing** to downstream services (Catalog, Library) - ✅ Complete
- **Rate Limiting** (Redis/In-Memory) - ✅ Complete
- **Caching** (Redis/In-Memory) - ✅ Complete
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

## Usage

### Start the Server

```bash
# Using the CLI
bff-service serve

# With custom port
bff-service serve --port 8080

# With auto-reload (development)
bff-service serve --reload

# Or directly with uvicorn
uvicorn bff_service.main:app --reload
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

## Development

### Run Tests

```bash
# Run all tests
pytest tests/ -v

# Run with coverage
pytest tests/ --cov=bff_service --cov-report=html

# Run specific test file
pytest tests/test_health.py -v
```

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
│   │   │   └── library.py   # Library proxy routes ✅
│   │   ├── middleware/      # Middleware
│   │   │   ├── auth.py      # JWT auth middleware ✅
│   │   │   ├── rate_limit.py # Rate limiting middleware ✅
│   │   │   └── cache.py     # Cache service/backends ✅
│   │   └── dependencies.py  # FastAPI dependencies ✅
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
│   │   └── library_client.py # Library service client ✅
│   ├── config.py            # Configuration ✅
│   ├── cli.py               # CLI commands ✅
│   └── main.py              # FastAPI app ✅
├── tests/
│   ├── conftest.py          # Test fixtures ✅
│   ├── test_health.py       # Health tests ✅
│   ├── test_auth_api.py     # Auth API tests ✅
│   ├── test_base_client.py  # Base client tests ✅
│   ├── test_catalog_client.py # Catalog client tests ✅
│   ├── test_catalog_proxy.py # Catalog proxy tests ✅
│   ├── test_library_client.py # Library client tests ✅
│   ├── test_library_proxy.py # Library proxy tests ✅
│   ├── test_rate_limit.py   # Rate limiting tests ✅
│   └── test_cache.py        # Cache tests ✅
├── docs/                    # Documentation
│   ├── 02_AUTHENTICATION.md # Auth guide ✅
│   ├── 03_PHASE_4_PROXY_ROUTES.md # Proxy routes docs ✅
│   ├── 04_RATE_LIMITING.md  # Rate limiting guide ✅
│   └── 05_CACHING.md        # Caching guide ✅
├── pyproject.toml           # Project config ✅
├── .env.example             # Environment template ✅
└── README.md                # This file ✅
```

## Implementation Phases

- ✅ **Phase 1**: Foundation - Project structure, health endpoints
- ✅ **Phase 2**: Authentication - JWT, login, token refresh
- ✅ **Phase 3**: Service Clients - HTTP clients for downstream services
- ✅ **Phase 4**: Proxy Routes - Proxy endpoints for Catalog and Library
- ✅ **Phase 5**: Rate Limiting - Redis/in-memory rate limiting
- ✅ **Phase 6**: Caching - Redis/in-memory caching layer
- ⏳ **Phase 7**: Aggregated Endpoints - Combine data from multiple services
- ⏳ **Phase 8**: WebSocket Support - Real-time updates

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
