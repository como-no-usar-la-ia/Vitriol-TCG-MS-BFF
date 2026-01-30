"""CLI commands for BFF Service."""

import sys
from importlib import metadata

import uvicorn
import click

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


if __name__ == "__main__":
    cli()
