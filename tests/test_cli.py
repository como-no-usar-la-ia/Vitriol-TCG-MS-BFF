"""Tests for BFF CLI commands."""

import sys
from unittest.mock import AsyncMock, MagicMock, patch

import click
from click.testing import CliRunner
import pytest

from bff_service.cli import cli, get_version


class TestGetVersion:
    """Tests for get_version function."""

    def test_get_version_from_metadata(self) -> None:
        """Test getting version from package metadata."""
        version = get_version()
        # Version should be a string with dots (e.g., "0.1.0")
        assert isinstance(version, str)
        # If package is found, version should match
        # If not found, should return default
        assert len(version) > 0

    @patch("bff_service.cli.metadata.version")
    def test_get_version_package_not_found(self, mock_version: MagicMock) -> None:
        """Test get_version when package is not found."""
        from importlib import metadata

        mock_version.side_effect = metadata.PackageNotFoundError()
        version = get_version()
        assert version == "0.1.0-dev"

    @patch("bff_service.cli.metadata.version")
    def test_get_version_from_metadata_success(self, mock_version: MagicMock) -> None:
        """Test get_version successfully retrieves version."""
        mock_version.return_value = "1.2.3"
        version = get_version()
        assert version == "1.2.3"


class TestCLI:
    """Tests for CLI group."""

    def test_cli_group_exists(self) -> None:
        """Test that CLI group is properly configured."""
        assert cli is not None
        assert isinstance(cli, click.Group)

    def test_cli_help(self) -> None:
        """Test that CLI help works."""
        runner = CliRunner()
        result = runner.invoke(cli, ["--help"])
        assert result.exit_code == 0
        assert "BFF API Gateway CLI" in result.output
        assert "serve" in result.output
        assert "health" in result.output

    def test_cli_version(self) -> None:
        """Test that CLI version option works."""
        runner = CliRunner()
        result = runner.invoke(cli, ["--version"])
        assert result.exit_code == 0
        # Version output format varies by click version
        assert len(result.output) > 0


class TestServeCommand:
    """Tests for serve command."""

    @patch("bff_service.cli.uvicorn.run")
    @patch("bff_service.cli.get_settings")
    def test_serve_default_options(self, mock_settings: MagicMock, mock_uvicorn: MagicMock) -> None:
        """Test serve command with default options."""
        mock_settings.return_value = MagicMock(
            api_port=8000,
            log_level="INFO",
            api_host="0.0.0.0",
        )

        runner = CliRunner()
        result = runner.invoke(cli, ["serve"])

        assert result.exit_code == 0
        mock_uvicorn.assert_called_once()
        call_args = mock_uvicorn.call_args

        assert call_args[0][0] == "bff_service.main:app"
        assert call_args[1]["host"] == "0.0.0.0"
        assert call_args[1]["port"] == 8000
        assert call_args[1]["reload"] is False
        assert call_args[1]["log_level"] == "info"

    @patch("bff_service.cli.uvicorn.run")
    @patch("bff_service.cli.get_settings")
    def test_serve_custom_port(self, mock_settings: MagicMock, mock_uvicorn: MagicMock) -> None:
        """Test serve command with custom port."""
        mock_settings.return_value = MagicMock(
            api_port=8000,
            log_level="INFO",
            api_host="0.0.0.0",
        )

        runner = CliRunner()
        result = runner.invoke(cli, ["serve", "--port", "9000"])

        assert result.exit_code == 0
        mock_uvicorn.assert_called_once()
        assert mock_uvicorn.call_args[1]["port"] == 9000

    @patch("bff_service.cli.uvicorn.run")
    @patch("bff_service.cli.get_settings")
    def test_serve_with_reload(self, mock_settings: MagicMock, mock_uvicorn: MagicMock) -> None:
        """Test serve command with reload flag."""
        mock_settings.return_value = MagicMock(
            api_port=8000,
            log_level="INFO",
            api_host="0.0.0.0",
        )

        runner = CliRunner()
        result = runner.invoke(cli, ["serve", "--reload"])

        assert result.exit_code == 0
        mock_uvicorn.assert_called_once()
        assert mock_uvicorn.call_args[1]["reload"] is True

    @patch("bff_service.cli.uvicorn.run")
    @patch("bff_service.cli.get_settings")
    def test_serve_custom_log_level(self, mock_settings: MagicMock, mock_uvicorn: MagicMock) -> None:
        """Test serve command with custom log level."""
        mock_settings.return_value = MagicMock(
            api_port=8000,
            log_level="INFO",
            api_host="0.0.0.0",
        )

        runner = CliRunner()
        result = runner.invoke(cli, ["serve", "--log-level", "DEBUG"])

        assert result.exit_code == 0
        mock_uvicorn.assert_called_once()
        assert mock_uvicorn.call_args[1]["log_level"] == "debug"

    @patch("bff_service.cli.uvicorn.run")
    @patch("bff_service.cli.get_settings")
    def test_serve_custom_host(self, mock_settings: MagicMock, mock_uvicorn: MagicMock) -> None:
        """Test serve command with custom host."""
        mock_settings.return_value = MagicMock(
            api_port=8000,
            log_level="INFO",
            api_host="0.0.0.0",
        )

        runner = CliRunner()
        result = runner.invoke(cli, ["serve", "--host", "127.0.0.1"])

        assert result.exit_code == 0
        mock_uvicorn.assert_called_once()
        assert mock_uvicorn.call_args[1]["host"] == "127.0.0.1"

    @patch("bff_service.cli.uvicorn.run")
    @patch("bff_service.cli.get_settings")
    def test_serve_all_options(self, mock_settings: MagicMock, mock_uvicorn: MagicMock) -> None:
        """Test serve command with all custom options."""
        mock_settings.return_value = MagicMock(
            api_port=8000,
            log_level="INFO",
            api_host="0.0.0.0",
        )

        runner = CliRunner()
        result = runner.invoke(cli, [
            "serve",
            "--host", "localhost",
            "--port", "8080",
            "--reload",
            "--log-level", "WARNING"
        ])

        assert result.exit_code == 0
        mock_uvicorn.assert_called_once()
        call_args = mock_uvicorn.call_args[1]

        assert call_args["host"] == "localhost"
        assert call_args["port"] == 8080
        assert call_args["reload"] is True
        assert call_args["log_level"] == "warning"


class TestHealthCommand:
    """Tests for health command."""

    @patch("httpx.get")
    @patch("bff_service.cli.get_settings")
    def test_health_success(self, mock_settings: MagicMock, mock_get: MagicMock) -> None:
        """Test health command when service is healthy."""
        mock_settings.return_value = MagicMock(
            api_host="localhost",
            api_port=8000,
        )
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"status": "healthy"}
        mock_get.return_value = mock_response

        runner = CliRunner()
        result = runner.invoke(cli, ["health"])

        assert result.exit_code == 0
        assert "✅ Service is healthy" in result.output
        mock_get.assert_called_once_with("http://localhost:8000/health", timeout=5.0)

    @patch("httpx.get")
    @patch("bff_service.cli.get_settings")
    def test_health_unhealthy_status(self, mock_settings: MagicMock, mock_get: MagicMock) -> None:
        """Test health command when service returns non-200 status."""
        mock_settings.return_value = MagicMock(
            api_host="localhost",
            api_port=8000,
        )
        mock_response = MagicMock()
        mock_response.status_code = 503
        mock_get.return_value = mock_response

        runner = CliRunner()
        result = runner.invoke(cli, ["health"])

        assert result.exit_code == 1
        assert "❌ Service returned status 503" in result.output

    @patch("httpx.get")
    @patch("bff_service.cli.get_settings")
    def test_health_connection_error(self, mock_settings: MagicMock, mock_get: MagicMock) -> None:
        """Test health command when service is not reachable."""
        mock_settings.return_value = MagicMock(
            api_host="localhost",
            api_port=8000,
        )
        mock_get.side_effect = Exception("Connection refused")

        runner = CliRunner()
        result = runner.invoke(cli, ["health"])

        assert result.exit_code == 1
        assert "❌ Failed to connect to service" in result.output

    @patch("httpx.get")
    @patch("bff_service.cli.get_settings")
    def test_health_timeout(self, mock_settings: MagicMock, mock_get: MagicMock) -> None:
        """Test health command when request times out."""
        mock_settings.return_value = MagicMock(
            api_host="localhost",
            api_port=8000,
        )
        mock_get.side_effect = Exception("Timeout")

        runner = CliRunner()
        result = runner.invoke(cli, ["health"])

        assert result.exit_code == 1
        assert "❌ Failed to connect to service" in result.output

    @patch("httpx.get")
    @patch("bff_service.cli.get_settings")
    def test_health_custom_url(self, mock_settings: MagicMock, mock_get: MagicMock) -> None:
        """Test health command with custom host/port in settings."""
        mock_settings.return_value = MagicMock(
            api_host="api.example.com",
            api_port=9000,
        )
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"status": "healthy", "version": "1.0"}
        mock_get.return_value = mock_response

        runner = CliRunner()
        result = runner.invoke(cli, ["health"])

        assert result.exit_code == 0
        mock_get.assert_called_once_with("http://api.example.com:9000/health", timeout=5.0)
