# BFF API Gateway

Backend For Frontend (BFF) API Gateway for the Multi-TCG Card Collection Management System.

## Overview

The BFF API Gateway provides a single entry point for all client applications, handling:

- **Authentication & Authorization** (JWT) - Phase 2
- **Request Routing** to downstream services (Catalog, Library, Search)
- **Rate Limiting** - Phase 5
- **Response Aggregation** - Phase 6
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
│   │   │   ├── auth.py      # Authentication (Phase 2)
│   │   │   ├── catalog.py   # Catalog proxy (Phase 4)
│   │   │   └── library.py   # Library proxy (Phase 4)
│   │   └── middleware/      # Middleware (auth, rate limit)
│   ├── services/            # Service clients
│   │   ├── catalog_client.py
│   │   └── library_client.py
│   ├── config.py            # Configuration ✅
│   ├── cli.py               # CLI commands ✅
│   └── main.py              # FastAPI app ✅
├── tests/
│   ├── conftest.py          # Test fixtures ✅
│   └── test_health.py       # Health tests ✅
├── pyproject.toml           # Project config ✅
├── .env.example             # Environment template ✅
└── README.md                # This file ✅
```

## Implementation Phases

- ✅ **Phase 1**: Foundation - Project structure, health endpoints
- ⏳ **Phase 2**: Authentication - JWT, login, token refresh
- ⏳ **Phase 3**: Service Clients - HTTP clients for downstream services
- ⏳ **Phase 4**: Proxy Routes - Proxy endpoints for Catalog and Library
- ⏳ **Phase 5**: Rate Limiting - Redis-based rate limiting
- ⏳ **Phase 6**: Aggregated Endpoints - Combine data from multiple services

## Dependencies

- **FastAPI** - Web framework
- **httpx** - Async HTTP client
- **Pydantic** - Data validation
- **mtcg-common** - Shared configuration
- **mtcg-nats-common** - Shared NATS client
- **PyJWT** - JWT handling
- **Redis** - Rate limiting and cache

## License

MIT
