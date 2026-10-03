"""Extractores de filtros por juego para el query parser."""

from bff_service.services.extractors.base import GameQueryExtractor
from bff_service.services.extractors.lairen import LairenQueryExtractor
from bff_service.services.extractors.mtg import MTGQueryExtractor

__all__ = [
    "GameQueryExtractor",
    "MTGQueryExtractor",
    "LairenQueryExtractor",
]
