"""OpenTelemetry distributed tracing configuration."""

import os
from typing import Optional

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.sdk.resources import Resource, SERVICE_NAME, SERVICE_VERSION
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from structlog import get_logger

logger = get_logger(__name__)


def init_tracing(
    service_name: str = "bff-service",
    service_version: str = "0.1.0",
    tempo_endpoint: Optional[str] = None,
    environment: str = "development",
) -> None:
    """Initialize OpenTelemetry distributed tracing.

    Args:
        service_name: Name of the service
        service_version: Version of the service
        tempo_endpoint: Tempo OTLP gRPC endpoint (default: http://tempo:4317)
        environment: Environment name (development, staging, production)
    """
    # Skip tracing initialization in testing mode
    if os.getenv("TESTING", "false").lower() == "true":
        logger.info("Skipping OpenTelemetry initialization in testing mode")
        return

    # Use provided endpoint or default
    if tempo_endpoint is None:
        tempo_endpoint = os.getenv("TEMPO_ENDPOINT", "http://tempo:4317")

    try:
        # Create resource with service information
        resource = Resource(
            attributes={
                SERVICE_NAME: service_name,
                SERVICE_VERSION: service_version,
                "deployment.environment": environment,
            }
        )

        # Create tracer provider
        tracer_provider = TracerProvider(resource=resource)

        # Configure OTLP exporter to send traces to Tempo
        otlp_exporter = OTLPSpanExporter(
            endpoint=tempo_endpoint,
            insecure=True,  # Use insecure connection for local development
        )

        # Add batch span processor (better performance than __REDACTADO_PASSWORDS__ processor)
        span_processor = BatchSpanProcessor(otlp_exporter)
        tracer_provider.add_span_processor(span_processor)

        # Set the tracer provider as the global provider
        trace.set_tracer_provider(tracer_provider)

        # Auto-instrument HTTPx client (for outgoing requests to other services)
        HTTPXClientInstrumentor().instrument()

        logger.info(
            "OpenTelemetry tracing initialized",
            service_name=service_name,
            tempo_endpoint=tempo_endpoint,
            environment=environment,
        )

    except Exception as e:
        logger.error(
            "Failed to initialize OpenTelemetry tracing",
            error=str(e),
            tempo_endpoint=tempo_endpoint,
        )
        # Don't fail the application if tracing initialization fails
        pass


def instrument_fastapi(app) -> None:
    """Instrument FastAPI application with OpenTelemetry.

    This enables automatic tracing of all HTTP requests.

    Args:
        app: FastAPI application instance
    """
    # Skip in testing mode
    if os.getenv("TESTING", "false").lower() == "true":
        return

    try:
        FastAPIInstrumentor.instrument_app(app)
        logger.info("FastAPI instrumented with OpenTelemetry")
    except Exception as e:
        logger.error("Failed to instrument FastAPI", error=str(e))
        pass
