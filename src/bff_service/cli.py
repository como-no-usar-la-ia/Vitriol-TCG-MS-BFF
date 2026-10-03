"""CLI commands for BFF Service."""

import asyncio
import sys
from importlib import metadata

import click
import uvicorn

from bff_service.config import get_settings


def get_version() -> str:
    """Get package version."""
    try:
        return metadata.version("mtcg-bff")
    except metadata.PackageNotFoundError:
        return "0.1.0-dev"


@click.group()
@click.version_option(version=get_version(), prog_name="bff-service")
def cli() -> None:
    """BFF API Gateway CLI.

    Backend For Frontend API Gateway for Multi-TCG Card Collection Management System.
    """
    pass


@cli.command()
@click.option("--host", type=str, default="0.0.0.0", help="Host to bind to")
@click.option("--port", type=int, default=None, help="Port to bind to")
@click.option("--reload", is_flag=True, help="Enable auto-reload")
@click.option("--log-level", type=str, default=None, help="Log level")
def serve(host: str, port: int | None, reload: bool, log_level: str | None) -> None:
    """Start the BFF API Gateway server.

    Example:
        bff-service serve --port 8000 --reload
    """
    settings = get_settings()

    if port is None:
        port = settings.api_port

    if log_level is None:
        log_level = settings.log_level

    uvicorn.run(
        "bff_service.main:app",
        host=host,
        port=port,
        reload=reload,
        log_level=log_level.lower(),
    )


@cli.command()
def health() -> None:
    """Check if the service is healthy.

    Makes a __REDACTADO_PASSWORDS__ HTTP request to the health endpoint.
    """
    import httpx

    settings = get_settings()
    url = f"http://{settings.api_host}:{settings.api_port}/health"

    try:
        response = httpx.get(url, timeout=5.0)
        if response.status_code == 200:
            click.echo(f"✅ Service is healthy: {response.json()}")
            sys.exit(0)
        else:
            click.echo(f"❌ Service returned status {response.status_code}")
            sys.exit(1)
    except Exception as e:
        click.echo(f"❌ Failed to connect to service: {e}")
        sys.exit(1)


@cli.command()
@click.option("--stream", type=str, default="S_EVT", help="NATS JetStream stream")
@click.option("--log-level", type=str, default="INFO", help="Log level")
def consumer(stream: str, log_level: str) -> None:
    """Start the NATS consumer for WebSocket broadcasting.

    Listens to backend service events and broadcasts them to connected WebSocket clients.

    Example:
        bff-service consumer --stream S_EVT --log-level DEBUG
    """
    import logging

    from nats import connect as nats_connect
    from structlog import configure, stdlib_logger

    # Configure logging
    logging.basicConfig(level=getattr(logging, log_level.upper()))
    configure(stdlib_logger.build_stdlib_logger())

    settings = get_settings()

    async def run_consumer() -> None:
        """Run the WebSocket broadcast consumer."""
        from bff_service.nats.consumer import WebSocketBroadcastConsumer

        # Connect to NATS
        nc = await nats_connect(servers=settings.nats_url)
        js = nc.jetstream()

        # Create and start consumer
        consumer = WebSocketBroadcastConsumer(js)

        logger = stdlib_logger.build_stdlib_logger().get_logger(__name__)
        logger.info("Starting WebSocket broadcast consumer")

        try:
            await consumer.start()
        except asyncio.CancelledError:
            logger.info("Consumer cancelled, shutting down...")
        finally:
            await consumer.stop()
            await nc.close()

    try:
        asyncio.run(run_consumer())
    except KeyboardInterrupt:
        click.echo("\n🛑 Consumer stopped by user")
        sys.exit(0)
    except Exception as e:
        click.echo(f"❌ Consumer error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    cli()
