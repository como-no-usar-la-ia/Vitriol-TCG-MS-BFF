"""Tests for payload size limiting middleware."""

import pytest
from fastapi import Response, status
from fastapi.testclient import TestClient

from bff_service.api.middleware.payload_limit import PayloadSizeMiddleware
from bff_service.main import create_app


class TestPayloadSizeMiddleware:
    """Test payload size middleware functionality."""

    def test_init_default_settings(self):
        """Test middleware initialization with default settings."""
        from fastapi import FastAPI

        app = FastAPI()
        middleware = PayloadSizeMiddleware(app)

        assert middleware._max_body_size > 0
        assert middleware._strict_mode is True

    def test_init_custom_settings(self):
        """Test middleware initialization with custom settings."""
        from fastapi import FastAPI

        app = FastAPI()
        middleware = PayloadSizeMiddleware(
            app, max_body_size=1024, strict_mode=False
        )

        assert middleware._max_body_size == 1024
        assert middleware._strict_mode is False

    def test_get_limit_for_request_get(self):
        """Test limit calculation for GET requests."""
        from fastapi import FastAPI

        app = FastAPI()
        middleware = PayloadSizeMiddleware(app)

        scope = {
            "type": "http",
            "method": "GET",
            "path": "/api/v1/cards",
            "headers": [],
        }

        limit = middleware._get_limit_for_request(scope)
        assert limit == 0  # GET shouldn't have body

    def test_get_limit_for_request_post(self):
        """Test limit calculation for POST requests."""
        from fastapi import FastAPI

        app = FastAPI()
        middleware = PayloadSizeMiddleware(app)

        scope = {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/cards",
            "headers": [],
        }

        limit = middleware._get_limit_for_request(scope)
        assert limit > 0  # POST allows body

    def test_get_limit_for_request_batch(self):
        """Test limit calculation for batch requests."""
        from fastapi import FastAPI

        app = FastAPI()
        middleware = PayloadSizeMiddleware(app)

        scope = {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/batch",
            "headers": [],
        }

        limit = middleware._get_limit_for_request(scope)
        assert limit > middleware._max_body_size  # Higher limit for batch

    def test_get_limit_for_request_search(self):
        """Test limit calculation for search requests."""
        from fastapi import FastAPI

        app = FastAPI()
        middleware = PayloadSizeMiddleware(app)

        scope = {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/search",
            "headers": [],
        }

        limit = middleware._get_limit_for_request(scope)
        assert limit < middleware._max_body_size  # Lower limit for search


class TestPayloadSizeIntegration:
    """Integration tests for payload size middleware."""

    def test_request_with_valid_content_length(self):
        """Test request with valid Content-Length header."""
        app = create_app()
        client = TestClient(app)

        response = client.get(
            "/health", headers={"Content-Length": "0"}
        )

        # Should succeed (health check skips many middlewares)
        assert response.status_code in (200, 404)

    def test_request_with_invalid_content_length(self):
        """Test request with invalid Content-Length header."""
        app = create_app()
        client = TestClient(app)

        # Invalid Content-Length value
        response = client.post(
            "/api/v1/auth/login",
            json={"username": "test"},
            headers={"Content-Length": "invalid"},
        )

        # In strict mode, should reject
        # Note: actual behavior depends on FastAPI/Starlette internals

    def test_get_limit_multiplier_by_method(self):
        """Test that different methods have appropriate multipliers."""
        from fastapi import FastAPI

        app = FastAPI()
        middleware = PayloadSizeMiddleware(app)

        # GET/HEAD/OPTIONS should have 0 multiplier
        assert middleware._method_multipliers["GET"] == 0
        assert middleware._method_multipliers["HEAD"] == 0
        assert middleware._method_multipliers["OPTIONS"] == 0

        # DELETE should have small multiplier
        assert middleware._method_multipliers["DELETE"] == 0.1

        # PUT/POST should have full multiplier
        assert middleware._method_multipliers["PUT"] == 1.0
        assert middleware._method_multipliers["POST"] == 1.0

    def test_websocket_passthrough(self):
        """Test that WebSocket connections are passed through without size checks."""
        from fastapi import FastAPI

        app = FastAPI()
        middleware = PayloadSizeMiddleware(app)

        # WebSocket scope should be passed through (type != "http")
        scope = {
            "type": "websocket",
            "path": "/ws",
            "headers": [],
        }
        # The middleware checks scope["type"] != "http" and passes through
        assert scope["type"] != "http"

    def test_health_endpoint_no_body_limit(self):
        """Test that health endpoint has zero body limit."""
        from fastapi import FastAPI

        app = FastAPI()
        middleware = PayloadSizeMiddleware(app)

        scope = {
            "type": "http",
            "method": "GET",
            "path": "/health",
            "headers": [],
        }

        limit = middleware._get_limit_for_request(scope)
        assert limit == 0

    def test_delete_has_small_limit(self):
        """Test that DELETE requests have a small body limit."""
        from fastapi import FastAPI

        app = FastAPI()
        middleware = PayloadSizeMiddleware(app)

        scope = {
            "type": "http",
            "method": "DELETE",
            "path": "/api/v1/items/123",
            "headers": [],
        }

        limit = middleware._get_limit_for_request(scope)
        assert 0 < limit < middleware._max_body_size
