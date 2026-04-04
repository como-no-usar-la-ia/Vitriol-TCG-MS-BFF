"""Tests for request logging middleware."""

from unittest.mock import patch

import pytest

from bff_service.api.middleware.request_logging import (
    RequestLoggingMiddleware,
    _sanitize_query_string,
    _sanitize_user_agent,
)


# ================================================================================
# _sanitize_query_string
# ================================================================================


class TestSanitizeQueryString:
    """Tests para sanitización de query strings."""

    @pytest.mark.parametrize(
        "input_qs,expected",
        [
            # Parámetro sensible redactado
            ("token=__REDACTADO_TOKEN__", "token=[REDACTED]"),
            ("password=secret", "password=[REDACTED]"),
            ("secret=__REDACTADO_SECRET__", "secret=[REDACTED]"),
            ("key=apikey123", "__REDACTADO_KEY_APIKEY123__]"),
            ("auth=bearer_token", "auth=[REDACTED]"),
            ("api_key=xyz", "api_key=[REDACTED]"),
            # Parámetros normales preservados
            ("name=Lightning+Bolt", "name=Lightning+Bolt"),
            ("page=1&limit=10", "page=1&limit=10"),
            # Mixto: sensible + normal
            (
                "name=test&token=__REDACTADO_TOKEN__",
                "name=test&token=[REDACTED]&page=1",
            ),
            # Query string vacío
            ("", ""),
            # Solo nombre sin valor
            ("token", "token"),
            # Case insensitive
            ("TOKEN=abc", "TOKEN=[REDACTED]"),
            ("Password=secret", "Password=[REDACTED]"),
        ],
    )
    def test_sanitize_query_string(self, input_qs: str, expected: str) -> None:
        """Verifica sanitización de parámetros sensibles."""
        assert _sanitize_query_string(input_qs) == expected


# ================================================================================
# _sanitize_user_agent
# ================================================================================


class TestSanitizeUserAgent:
    """Tests para sanitización de User-Agent."""

    def test_short_user_agent_unchanged(self) -> None:
        """UA corto no se trunca."""
        ua = "Mozilla/5.0"
        assert _sanitize_user_agent(ua) == ua

    def test_long_user_agent_truncated(self) -> None:
        """UA largo se trunca a 200 caracteres."""
        ua = "A" * 300
        result = _sanitize_user_agent(ua)
        assert len(result) == 200
        assert result == "A" * 200

    def test_exact_length_unchanged(self) -> None:
        """UA de exactamente 200 caracteres no se modifica."""
        ua = "B" * 200
        result = _sanitize_user_agent(ua)
        assert len(result) == 200
        assert result == ua

    def test_custom_max_length(self) -> None:
        """Se puede especificar longitud máxima custom."""
        ua = "C" * 50
        result = _sanitize_user_agent(ua, max_length=30)
        assert len(result) == 30

    def test_empty_user_agent(self) -> None:
        """UA vacío permanece vacío."""
        assert _sanitize_user_agent("") == ""


# ================================================================================
# _get_client_ip
# ================================================================================


class TestGetClientIp:
    """Tests para extracción de IP del cliente."""

    def _make_scope(
        self,
        headers: list[tuple[bytes, bytes]] | None = None,
        client: tuple[str, int] | None = None,
    ) -> dict:
        """Crear scope ASGI de test."""
        return {
            "type": "http",
            "method": "GET",
            "path": "/test",
            "query_string": b"",
            "headers": headers or [],
            "client": client,
        }

    def test_ip_from_x_forwarded_for(self) -> None:
        """Prefiere X-Forwarded-For (primera IP)."""
        middleware = RequestLoggingMiddleware(app=None)
        scope = self._make_scope(
            headers=[(b"x-forwarded-for", b"192.0.2.2, 192.0.2.18")],
            client=("192.0.2.9", 12345),
        )

        result = middleware._get_client_ip(scope)
        assert result == "192.0.2.2"

    def test_ip_from_x_real_ip(self) -> None:
        """Usa X-Real-IP si no hay X-Forwarded-For."""
        middleware = RequestLoggingMiddleware(app=None)
        scope = self._make_scope(
            headers=[(b"x-real-ip", b"192.0.2.3")],
            client=("192.0.2.9", 12345),
        )

        result = middleware._get_client_ip(scope)
        assert result == "192.0.2.3"

    def test_ip_from_client_fallback(self) -> None:
        """Usa scope['client'] si no hay headers de proxy."""
        middleware = RequestLoggingMiddleware(app=None)
        scope = self._make_scope(client=("192.0.2.21", 54321))

        result = middleware._get_client_ip(scope)
        assert result == "192.0.2.21"

    def test_ip_unknown_when_no_info(self) -> None:
        """Retorna 'unknown' si no hay información de IP."""
        middleware = RequestLoggingMiddleware(app=None)
        scope = self._make_scope()

        result = middleware._get_client_ip(scope)
        assert result == "unknown"

    def test_x_forwarded_for_priority_over_real_ip(self) -> None:
        """X-Forwarded-For tiene prioridad sobre X-Real-IP."""
        middleware = RequestLoggingMiddleware(app=None)
        scope = self._make_scope(
            headers=[
                (b"x-forwarded-for", b"192.0.2.4"),
                (b"x-real-ip", b"192.0.2.5"),
            ],
        )

        result = middleware._get_client_ip(scope)
        assert result == "192.0.2.4"


# ================================================================================
# Middleware HTTP
# ================================================================================


class TestRequestLoggingMiddlewareHTTP:
    """Tests para manejo de requests HTTP."""

    @pytest.mark.asyncio
    async def test_http_request_logs_start_and_complete(self) -> None:
        """Request HTTP genera logs de inicio y completado."""
        received_messages = []

        async def mock_send(message):
            received_messages.append(message)

        scope = {
            "type": "http",
            "method": "GET",
            "path": "/api/v1/games",
            "query_string": b"",
            "headers": [],
            "client": ("127.0.0.1", 8000),
        }

        async def mock_app(scope, receive, send):
            # Simula respuesta del servidor
            await send({"type": "http.response.start", "status": 200})
            await send({"type": "http.response.body", "body": b"{}"})

        middleware = RequestLoggingMiddleware(app=mock_app)

        with patch(
            "bff_service.api.middleware.request_logging.log_request_event"
        ) as mock_log:
            await middleware(scope, None, mock_send)

            # Debe loguear al menos: request_started + request_completed
            calls = mock_log.call_args_list
            events = [c.kwargs.get("event") or c.args[0] for c in calls]
            assert "request_started" in events
            assert "request_completed" in events

    @pytest.mark.asyncio
    async def test_http_request_captures_status_code(self) -> None:
        """El status code de la respuesta se captura en el log."""
        async def mock_send(message):
            pass

        scope = {
            "type": "http",
            "method": "GET",
            "path": "/api/v1/notfound",
            "query_string": b"",
            "headers": [],
            "client": ("127.0.0.1", 8000),
        }

        async def mock_app(scope, receive, send):
            await send({"type": "http.response.start", "status": 404})
            await send({"type": "http.response.body", "body": b"not found"})

        middleware = RequestLoggingMiddleware(app=mock_app)

        with patch(
            "bff_service.api.middleware.request_logging.log_request_event"
        ) as mock_log:
            await middleware(scope, None, mock_send)

            completed_calls = [
                c for c in mock_log.call_args_list
                if (c.kwargs.get("event") or (c.args[0] if c.args else None)) == "request_completed"
            ]
            assert len(completed_calls) == 1
            assert completed_calls[0].kwargs.get("status_code") == 404

    @pytest.mark.asyncio
    async def test_http_request_logs_error_on_exception(self) -> None:
        """Si la app lanza excepción, se loguea como request_failed."""
        scope = {
            "type": "http",
            "method": "GET",
            "path": "/api/v1/error",
            "query_string": b"",
            "headers": [],
            "client": ("127.0.0.1", 8000),
        }

        async def mock_app(scope, receive, send):
            raise RuntimeError("Internal error")

        middleware = RequestLoggingMiddleware(app=mock_app)

        with patch(
            "bff_service.api.middleware.request_logging.log_request_event"
        ) as mock_log:
            with pytest.raises(RuntimeError, match="Internal error"):
                await middleware(scope, None, lambda m: None)

            failed_calls = [
                c for c in mock_log.call_args_list
                if (c.kwargs.get("event") or (c.args[0] if c.args else None)) == "request_failed"
            ]
            assert len(failed_calls) == 1


# ================================================================================
# Middleware WebSocket
# ================================================================================


class TestRequestLoggingMiddlewareWebSocket:
    """Tests para manejo de conexiones WebSocket."""

    @pytest.mark.asyncio
    async def test_websocket_logs_handshake_and_disconnect(self) -> None:
        """Conexión WS genera logs de handshake y desconexión."""
        scope = {
            "type": "websocket",
            "path": "/api/v1/ws",
            "query_string": b"",
            "headers": [],
            "client": ("127.0.0.1", 8000),
        }

        async def mock_app(scope, receive, send):
            pass  # Conexión normal, sin errores

        middleware = RequestLoggingMiddleware(app=mock_app)

        with patch(
            "bff_service.api.middleware.request_logging.log_websocket_event"
        ) as mock_log:
            await middleware(scope, lambda: None, lambda m: None)

            events = [c.args[0] if c.args else c.kwargs.get("event") for c in mock_log.call_args_list]
            assert "ws_handshake" in events
            assert "ws_disconnected" in events

    @pytest.mark.asyncio
    async def test_websocket_logs_error_on_exception(self) -> None:
        """Si WS lanza excepción, se loguea como disconnect con error."""
        scope = {
            "type": "websocket",
            "path": "/api/v1/ws",
            "query_string": b"",
            "headers": [],
            "client": ("127.0.0.1", 8000),
        }

        async def mock_app(scope, receive, send):
            raise ConnectionError("WS closed unexpectedly")

        middleware = RequestLoggingMiddleware(app=mock_app)

        with patch(
            "bff_service.api.middleware.request_logging.log_websocket_event"
        ) as mock_log:
            with pytest.raises(ConnectionError):
                await middleware(scope, lambda: None, lambda m: None)

            disconnect_calls = [
                c for c in mock_log.call_args_list
                if (c.args and c.args[0] == "ws_disconnected")
                or c.kwargs.get("event") == "ws_disconnected"
            ]
            assert len(disconnect_calls) >= 1
            # Verifica que al menos un disconnect tiene reason=error
            reasons = [c.kwargs.get("reason") for c in disconnect_calls]
            assert "error" in reasons


# ================================================================================
# Passthrough
# ================================================================================


class TestPassthrough:
    """Tests para tipos de scope no HTTP/WS."""

    @pytest.mark.asyncio
    async def test_lifespan_passthrough(self) -> None:
        """Scope tipo 'lifespan' pasa directamente sin logging."""
        called = False

        async def mock_app(scope, receive, send):
            nonlocal called
            called = True

        middleware = RequestLoggingMiddleware(app=mock_app)
        await middleware({"type": "lifespan"}, None, None)

        assert called is True
