"""Extractores de filtros por juego para el query parser."""

from bff_service.services.extractors.base import GameQueryExtractor
from bff_service.services.extractors.mtg import MTGQueryExtractor
from bff_service.services.extractors.lairen import LairenQueryExtractor

__all__ = [
    "GameQueryExtractor",
    "MTGQueryExtractor",
    "LairenQueryExtractor",
]
