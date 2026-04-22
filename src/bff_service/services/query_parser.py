"""Query Understanding Service.

Analiza queries en lenguaje natural y extrae filtros estructurados
para mejorar la búsqueda semántica en el catálogo de cartas.

El parser despacha a extractores específicos por juego:
- "mtg": colores WUBRG, tipos MTG, formatos MTG, CMC
- "lairen": elementos, tipos Lairen, formatos Lairen, coste

Ejemplos:
    "cartas azules" → colors=["U"], semantic_query="cartas"
    "red creatures with haste" → colors=["R"], card_type="creature", keywords=["haste"]
    "criaturas de fuego lairen" → element="fire", card_type="criatura" (game_code="lairen")
"""

import re
from dataclasses import dataclass, field
from typing import Any

from bff_service.services.extractors.base import GameQueryExtractor
from bff_service.services.extractors.mtg import MTGQueryExtractor
from bff_service.services.extractors.lairen import LairenQueryExtractor


# Stop words a remover de la query semántica (compartido entre juegos)
STOP_WORDS = frozenset({
    # Español
    "cartas", "carta", "con", "que", "tienen", "tiene", "de", "del", "la", "el",
    "las", "los", "una", "un", "en", "para", "por", "es", "son", "al", "y",
    # English
    "cards", "card", "with", "that", "have", "has", "the", "a", "an", "in",
    "for", "of", "is", "are", "and", "to",
    # Filter indicators
    "legal", "ilegal", "banned", "permitido", "prohibido",
})


@dataclass
class ParsedQuery:
    """Resultado del parsing de una query de búsqueda.

    Attributes:
        original: Query original sin modificar
        semantic_query: Query limpia para embedding (filtros removidos)
        filters: Diccionario de filtros extraídos
        query_type: Tipo de query detectado (exact_name, mechanic, descriptive)
    """

    original: str
    semantic_query: str
    filters: dict[str, Any] = field(default_factory=dict)
    query_type: str = "descriptive"  # exact_name, mechanic, descriptive

    @property
    def has_filters(self) -> bool:
        """True si se extrajeron filtros de la query."""
        return bool(self.filters)

    @property
    def extracted_color_names(self) -> list[str]:
        """Nombres de colores extraídos (para debugging/logging)."""
        return self.filters.get("_color_names", [])

    def to_vector_filters(self) -> dict[str, Any]:
        """Convierte filtros a formato esperado por Vector Service.

        Remueve claves internas (prefijo _) y estructura para API.
        """
        return {k: v for k, v in self.filters.items() if not k.startswith("_")}


class QueryParser:
    """Parser de queries de búsqueda con soporte multi-juego.

    Despacha a extractores específicos por juego para extraer filtros
    estructurados de queries en lenguaje natural.

    Example:
        >>> parser = QueryParser()
        >>> result = parser.parse("cartas azules con vuelo")
        >>> result.filters
        {'colors': ['U'], 'keywords': ['flying']}
        >>> result = parser.parse("criaturas de fuego", game_code="lairen")
        >>> result.filters
        {'element': 'fire', 'card_type': 'criatura'}
    """

    def __init__(self) -> None:
        """Inicializa el parser con los extractores por juego."""
        self._extractors: dict[str, GameQueryExtractor] = {
            "mtg":    MTGQueryExtractor(),
            "lairen": LairenQueryExtractor(),
        }
        # Extractor por defecto para juegos desconocidos (sin filtros)
        self._mtg_extractor = self._extractors["mtg"]

    def parse(self, query: str, game_code: str = "mtg") -> ParsedQuery:
        """Parsea una query y extrae filtros estructurados.

        Args:
            query: Query de búsqueda en lenguaje natural
            game_code: Código del juego ("mtg", "lairen"). Default: "mtg"

        Returns:
            ParsedQuery con query semántica limpia y filtros extraídos
        """
        original_query = query
        working_query = query.lower().strip()

        extractor = self._extractors.get(game_code)

        # Juego desconocido: sin filtros, query intacta para búsqueda semántica
        if extractor is None:
            semantic_query = self._clean_semantic_query(working_query)
            return ParsedQuery(
                original=original_query,
                semantic_query=semantic_query,
                filters={},
                query_type=self._detect_query_type(original_query, semantic_query, {}),
            )

        cleaned_query, filters = extractor.extract(working_query)
        semantic_query = self._clean_semantic_query(cleaned_query)
        query_type = self._detect_query_type(original_query, semantic_query, filters)

        return ParsedQuery(
            original=original_query,
            semantic_query=semantic_query,
            filters=filters,
            query_type=query_type,
        )

    def _clean_semantic_query(self, query: str) -> str:
        """Limpia la query semántica removiendo stop words y normalizando."""
        words = query.split()
        # Eliminar puntuación al inicio/fin de cada token antes de comparar con stop words
        # Evita que "garruano," quede con coma residual cuando "el" y "de" se remueven
        stripped = [w.strip(".,!?;:") for w in words]
        cleaned = [w for w in stripped if w and w not in STOP_WORDS]
        result = " ".join(cleaned).strip()
        # Remover caracteres sueltos (letras aisladas de extracciones)
        result = re.sub(r"\s+[a-z]\s+", " ", result)
        return result.strip()

    def _detect_query_type(
        self, original: str, semantic: str, filters: dict[str, Any]
    ) -> str:
        """Detecta el tipo de query para ajustar pesos de búsqueda.

        Tipos:
        - exact_name: Búsqueda de carta específica ("Lightning Bolt")
        - mechanic: Búsqueda por mecánica ("cartas con vuelo")
        - descriptive: Búsqueda descriptiva ("red creatures with haste")
        """
        has_caps = any(c.isupper() for c in original if c.isalpha())
        is_short = len(original.split()) <= 3
        has_no_filters = not filters

        if has_caps and is_short and has_no_filters:
            return "exact_name"

        if filters.get("keywords") or filters.get("card_type"):
            return "mechanic"

        return "descriptive"


# Instancia global del parser para reutilización
_parser_instance: QueryParser | None = None


def get_query_parser() -> QueryParser:
    """Obtiene la instancia global del parser (lazy initialization)."""
    global _parser_instance
    if _parser_instance is None:
        _parser_instance = QueryParser()
    return _parser_instance


def parse_search_query(query: str, game_code: str = "mtg") -> ParsedQuery:
    """Función de conveniencia para parsear una query.

    Args:
        query: Query de búsqueda
        game_code: Código del juego. Default: "mtg"

    Returns:
        ParsedQuery con filtros extraídos
    """
    parser = get_query_parser()
    return parser.parse(query, game_code=game_code)
