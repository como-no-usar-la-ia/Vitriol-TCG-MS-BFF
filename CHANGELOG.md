# BFF API Gateway - Changelog

All notable changes to the BFF API Gateway will be documented in this file.

---

## [0.4.0] - 2026-02-13

### Added

- **OCR Proxy Endpoint**: `/api/v1/ocr/extract` with JWT authentication
  - Proxies requests to OCR Service (port 8005)
  - Returns extracted text with confidence scores
  - Integrated with frontend Fase 6 (Escaneo)

- **Search Names Endpoint**: `GET /api/v1/search/names?q=...`
  - Returns unique card names with version count
  - Groups reprints to avoid confusion

- **Search Versions Endpoint**: `GET /api/v1/search/versions?name=...`
  - Returns all printings of a specific card
  - Includes set, price, year for selection

- **Decks Support**: Full CRUD for decks within library
  - `GET/POST /api/v1/library/decks`
  - `GET/PUT/DELETE /api/v1/library/decks/{id}`
  - `GET/POST /api/v1/library/decks/{id}/items`

### Tests

- 685/685 tests passing (100%)
- Added 15 tests for OCR proxy client and routes
- Added tests for decks endpoints

---

## [0.3.0] - 2026-02-07

### Fixed

- **WebSocket HTTP 403 Issue - RESOLVED**
  - Changed from `BaseHTTPMiddleware` to ASGI pure middleware (`JWTAuthMiddlewareASGI`)
  - WebSocket connections now work correctly
  - Authentication handled via query parameter `?token=xxx`

### Fixed (Tests)

- `test_library_metrics_endpoint` - Handle Prometheus text/plain response
- `test_change_password_success` - Mock AuthRateLimiter to avoid 429
- `test_ingest_pagination` - Use `page` instead of `offset`

### Tests

- 709/709 tests passing (9 skipped intentionally)

---

## [0.2.0] - 2026-02-06

### Added

- **WebSocket Heartbeat**: Proactive ping every 60s with pong handling
- **WebSocket Metrics**: Connection duration, messages/bytes sent/received
- **WebSocket NATS Broadcast**: Consumer that broadcasts backend events to connected clients
  - Events: `inventory_update`, `location_update`, `catalog_update`, `ingest_update`

- **WebSocket Client Examples**: Python and Node.js clients with reconnection

- **Search Service Compatibility**: Updated to use `set_code` instead of `set_id`

### Tests

- 549/549 tests passing
- 60 new WebSocket/NATS tests (47 WS + 13 NATS consumer)

---

## Earlier Versions

For changes before 2026-02-06, see git history.
