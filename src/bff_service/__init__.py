"""BFF API Gateway for Multi-TCG Card Collection Management System.

This service acts as a Backend For Frontend, providing:
- Single entry point for all clients
- Authentication and authorization
- Request routing to internal services
- Rate limiting
- Response aggregation
"""

__version__ = "0.1.0"

from bff_service.config import get_settings

__all__ = ["__version__", "get_settings"]
