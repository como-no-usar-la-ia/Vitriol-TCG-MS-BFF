"""Query Understanding Service.

Analiza queries en lenguaje natural y extrae filtros estructurados
para mejorar la búsqueda semántica en el catálogo de cartas.

Ejemplos:
    "cartas azules" → colors=["U"], semantic_query="cartas"
    "red creatures with haste" → colors=["R"], card_type="creature", keywords=["haste"]
    "cheap removal standard" → max_cmc=3, format="standard", semantic_query="removal"
"""

import re
from dataclasses import dataclass, field
from typing import Any


# ================================================================================
# Mapeos de colores (ES/EN → código MTG)
# ================================================================================

COLOR_NAMES_TO_CODE: dict[str, str] = {
    # Español (incluyendo plurales y género)
    "blanco": "W",
    "blanca": "W",
    "blancos": "W",
    "blancas": "W",
    "azul": "U",
    "azules": "U",
    "negro": "B",
    "negra": "B",
    "negros": "B",
    "negras": "B",
    "rojo": "R",
    "roja": "R",
    "rojos": "R",
    "rojas": "R",
    "verde": "G",
    "verdes": "G",
    "incoloro": "C",
    "incolora": "C",
    "incoloros": "C",
    "incoloras": "C",
    # English
    "white": "W",
    "blue": "U",
    "black": "B",
    "red": "R",
    "green": "G",
    "colorless": "C",
}

# Patrones de color compuestos (multi-color) - regex con grupos
COLOR_COMPOUND_PATTERNS: list[tuple[str, list[str]]] = [
    # Español
    (r"\bazul\s+blanco?\b", ["U", "W"]),
    (r"\bnegro\s+rojo?\b", ["B", "R"]),
    (r"\brojo\s+blanco?\b", ["R", "W"]),
    (r"\bverde\s+azul\b", ["G", "U"]),
    (r"\bblanco\s+negro?\b", ["W", "B"]),
    # English guild names
    (r"\bazorius\b", ["U", "W"]),
    (r"\brakdos\b", ["B", "R"]),
    (r"\bboros\b", ["R", "W"]),
    (r"\bsimic\b", ["G", "U"]),
    (r"\borzhov\b", ["W", "B"]),
    (r"\bdimir\b", ["U", "B"]),
    (r"\bgruul\b", ["R", "G"]),
    (r"\bselensya\b", ["W", "G"]),
    (r"\bselesnya\b", ["W", "G"]),
    (r"\bgolgari\b", ["B", "G"]),
    (r"\bizzet\b", ["U", "R"]),
    # Multi-color general
    (r"\bmulticolor\b", ["M"]),
    (r"\bmulti-color\b", ["M"]),
    (r"\btri\s*color\b", ["M"]),
    (r"\btres\s+colores\b", ["M"]),
]


# ================================================================================
# Tipos de carta (ES/EN)
# ================================================================================

CARD_TYPE_PATTERNS: dict[str, list[str]] = {
    "creature": ["creature", "criatura", "criaturas", "creatures"],
    "instant": ["instant", "instantáneo", "instantáneos", "instants"],
    "sorcery": ["sorcery", "hechizo", "hechizos", "conjuro", "conjuros", "sorceries"],
    "enchantment": ["enchantment", "encantamiento", "encantamientos", "enchantments"],
    "artifact": ["artifact", "artefacto", "artefactos", "artifacts"],
    "planeswalker": ["planeswalker", "caminante", "caminantes", "planeswalkers"],
    "land": ["land", "tierra", "tierras", "lands"],
    "battle": ["battle", "batalla", "batallas", "battles"],
}

# Keywords multi-palabra primero (se procesan antes que las simples)
# Formato: (patron_regex, keyword_interno)
MULTI_WORD_KEYWORDS = [
    # English multi-word
    (r"\bfirst\s+strike\b", "first_strike"),
    (r"\bdouble\s+strike\b", "double_strike"),
    (r"\bprotection\s+from\b", "protection"),
    # Español multi-word
    (r"\btoque\s+mortal\b", "deathtouch"),
    (r"\benlace\s+vital\b", "lifelink"),
    (r"\bdaña\s+primero\b", "first_strike"),
    (r"\bdoble\s+golpe\b", "double_strike"),
    (r"\bdaña\s+dos\s+veces\b", "double_strike"),
    (r"\brobo\s+de\s+vida\b", "lifelink"),
    (r"\bmuerte\s+al\s+tocar\b", "deathtouch"),
    (r"\binmune\s+a\s+hechizos\b", "hexproof"),
    (r"\belder\s+dragon\b", "commander_format"),  # EDH alias
]

# Palabras clave de habilidades simples (una palabra)
SIMPLE_KEYWORD_PATTERNS: dict[str, list[str]] = {
    "flying": ["flying", "volar", "vuelo", "volador", "voladores", "vuelan"],
    "haste": ["haste", "prisa", "velocidad"],
    "trample": ["trample", "arrollar", "arrollador"],
    "vigilance": ["vigilance", "vigilancia", "vigilante"],
    "deathtouch": ["deathtouch"],
    "lifelink": ["lifelink"],
    "first_strike": ["golpe inicial"],
    "reach": ["reach", "alcance"],
    "hexproof": ["hexproof", "antimaleficio"],
    "indestructible": ["indestructible"],
    "flash": ["flash", "destello"],
    "menace": ["menace", "amenaza"],
    "ward": ["ward", "resguardo"],
    "protection": ["protection", "protección", "proteccion"],
    "prowess": ["prowess", "pericia"],
    "defender": ["defender", "defensor"],
    "shadow": ["shadow", "sombra"],
    "fear": ["fear", "miedo"],
    "intimidate": ["intimidate", "intimidar"],
}


# ================================================================================
# Formatos de juego (MTG)
# ================================================================================

FORMAT_PATTERNS: dict[str, list[str]] = {
    "standard": ["standard", "estándar", "estandar"],
    "modern": ["modern", "moderno", "modernos"],
    "legacy": ["legacy", "legado", "legados"],
    "vintage": ["vintage", "vintage"],
    "commander": ["commander", "comandante", "comandantes", "edh"],
    "pioneer": ["pioneer", "pionero", "pioneros"],
    "pauper": ["pauper", "pauper"],
    "historic": ["historic", "histórico", "historico"],
    "brawl": ["brawl", "brawl"],
    "oathbreaker": ["oathbreaker", "rompejuramento"],
    "frontier": ["frontier", "frontera"],
    "penny_dreadful": ["penny dreadful", "penny", "dreadful"],
    "duel_commander": ["duel commander", "duel", "1v1 commander"],
}

# Patrones de formato multi-palabra
MULTI_WORD_FORMATS = [
    (r"\belder\s+dragon\b", "commander"),
    (r"\bduel\s+commander\b", "duel_commander"),
    (r"\bpenny\s+dreadful\b", "penny_dreadful"),
    (r"\b1v1\s+commander\b", "duel_commander"),
]


# ================================================================================
# Patrones de CMC (mana cost)
# ================================================================================

CMC_PATTERNS = [
    # Cheap/barato
    (r"\b(cheap|barato|barata|baratos|baratas|low\s+cost|bajo\s+coste)\b", ("max_cmc", 2)),
    # Expensive/caro
    (r"\b(expensive|caro|cara|caros|caras|high\s+cost|alto\s+coste|costoso)\b", ("min_cmc", 5)),
    # N-drops (con guión o espacio)
    (r"\b1[\s-]?(?:drop|cost|mana)\b", ("max_cmc", 1)),
    (r"\bone[\s-]?(?:drop|cost|mana)\b", ("max_cmc", 1)),
    (r"\buno[\s-]?(?:drop|cost|mana)\b", ("max_cmc", 1)),
    (r"\b2[\s-]?(?:drop|cost|mana)\b", ("max_cmc", 2)),
    (r"\btwo[\s-]?(?:drop|cost|mana)\b", ("max_cmc", 2)),
    (r"\bdos[\s-]?(?:drop|cost|mana)\b", ("max_cmc", 2)),
    (r"\b3[\s-]?(?:drop|cost|mana)\b", ("max_cmc", 3)),
    (r"\bthree[\s-]?(?:drop|cost|mana)\b", ("max_cmc", 3)),
    (r"\btres[\s-]?(?:drop|cost|mana)\b", ("max_cmc", 3)),
    (r"\b4[\s-]?(?:drop|cost|mana)\b", ("max_cmc", 4)),
    (r"\bfour[\s-]?(?:drop|cost|mana)\b", ("max_cmc", 4)),
    (r"\bcuatro[\s-]?(?:drop|cost|mana)\b", ("max_cmc", 4)),
    # CMC less than/more than
    (r"\b(?:cmc|cost|coste)?\s*(?:<|menor|less|bajo)\s*(\d+)\b", "cmc_lt"),
    (r"\b(?:cmc|cost|coste)?\s*(?:>|mayor|more|alto)\s*(\d+)\b", "cmc_gt"),
    (r"\b(?:cmc|cost|coste)?\s*(?:<=|menor\s+o\s+igual)\s*(\d+)\b", "cmc_lte"),
    (r"\b(?:cmc|cost|coste)?\s*(?:>=|mayor\s+o\s+igual)\s*(\d+)\b", "cmc_gte"),
]

# Stop words a remover de la query semántica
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
        result = {}
        for key, value in self.filters.items():
            if key.startswith("_"):
                continue
            result[key] = value
        return result


class QueryParser:
    """Parser de queries de búsqueda con soporte ES/EN.

    Extrae filtros estructurados de queries en lenguaje natural
    para mejorar la precisión de búsquedas semánticas e híbridas.

    Example:
        >>> parser = QueryParser()
        >>> result = parser.parse("cartas azules con vuelo")
        >>> result.filters
        {'colors': ['U'], 'keywords': ['flying']}
        >>> result.semantic_query
        'cartas vuelo'
    """

    def __init__(self) -> None:
        """Inicializa el parser con patrones compilados."""
        # Compilar patrones de colores compuestos (case-insensitive)
        self._compound_color_patterns = [
            (re.compile(pattern, re.IGNORECASE), colors)
            for pattern, colors in COLOR_COMPOUND_PATTERNS
        ]

        # Compilar patrones de CMC
        self._cmc_patterns = [
            (re.compile(pattern, re.IGNORECASE), result)
            for pattern, result in CMC_PATTERNS
        ]

        # Compilar patrones de keywords multi-palabra
        self._multi_word_keywords = [
            (re.compile(pattern, re.IGNORECASE), keyword)
            for pattern, keyword in MULTI_WORD_KEYWORDS
        ]

        # Compilar patrones de formatos multi-palabra
        self._multi_word_formats = [
            (re.compile(pattern, re.IGNORECASE), fmt)
            for pattern, fmt in MULTI_WORD_FORMATS
        ]

    def parse(self, query: str) -> ParsedQuery:
        """Parsea una query y extrae filtros estructurados.

        Args:
            query: Query de búsqueda en lenguaje natural

        Returns:
            ParsedQuery con query semántica limpia y filtros extraídos
        """
        original_query = query
        working_query = query.lower().strip()
        filters: dict[str, Any] = {}
        extracted_parts: list[str] = []  # Partes extraídas para remover

        # 1. Detectar colores compuestos primero (ej: "azul blanco")
        working_query, colors, parts = self._extract_compound_colors(working_query)
        if colors:
            filters["colors"] = colors
            extracted_parts.extend(parts)

        # 2. Detectar colores individuales
        working_query, single_colors, parts = self._extract_single_colors(working_query)
        if single_colors:
            # Si ya hay colores compuestos, combinar
            existing = filters.get("colors", [])
            # Evitar duplicados y "M" (multi-color marker)
            all_colors = list(set(existing + single_colors))
            if "M" in all_colors and len(all_colors) > 1:
                all_colors.remove("M")  # Multi-color ya cubierto
            filters["colors"] = all_colors
            extracted_parts.extend(parts)

        # Guardar nombres de colores extraídos para debugging
        if filters.get("colors"):
            filters["_color_names"] = [c for c in filters["colors"] if c != "M"]

        # 3. Detectar tipo de carta
        working_query, card_type, parts = self._extract_card_type(working_query)
        if card_type:
            filters["card_type"] = card_type
            extracted_parts.extend(parts)

        # 4. Detectar keywords/habilidades (multi-palabra primero)
        working_query, keywords, parts = self._extract_keywords(working_query)
        if keywords:
            filters["keywords"] = keywords
            extracted_parts.extend(parts)

        # 5. Detectar formato (multi-palabra primero)
        working_query, game_format, parts = self._extract_format(working_query)
        if game_format:
            filters["format"] = game_format
            extracted_parts.extend(parts)

        # 6. Detectar restricciones de CMC
        working_query, cmc_filters, parts = self._extract_cmc(working_query)
        filters.update(cmc_filters)
        extracted_parts.extend(parts)

        # 7. Limpiar query semántica
        semantic_query = self._clean_semantic_query(working_query, extracted_parts)

        # 8. Detectar tipo de query
        query_type = self._detect_query_type(original_query, semantic_query, filters)

        return ParsedQuery(
            original=original_query,
            semantic_query=semantic_query,
            filters=filters,
            query_type=query_type,
        )

    def _extract_compound_colors(self, query: str) -> tuple[str, list[str], list[str]]:
        """Extrae colores compuestos (multi-color, guild names)."""
        colors: list[str] = []
        extracted: list[str] = []

        for pattern, color_list in self._compound_color_patterns:
            match = pattern.search(query)
            if match:
                colors.extend(color_list)
                extracted.append(match.group(0))
                query = pattern.sub("", query, count=1)

        return query, colors, extracted

    def _extract_single_colors(self, query: str) -> tuple[str, list[str], list[str]]:
        """Extrae colores individuales."""
        colors: list[str] = []
        extracted: list[str] = []
        words = query.split()

        remaining_words = []
        for word in words:
            clean_word = word.strip(".,!?;:")
            if clean_word in COLOR_NAMES_TO_CODE:
                color_code = COLOR_NAMES_TO_CODE[clean_word]
                colors.append(color_code)
                extracted.append(clean_word)
            else:
                remaining_words.append(word)

        return " ".join(remaining_words), list(set(colors)), extracted

    def _extract_card_type(self, query: str) -> tuple[str, str | None, list[str]]:
        """Extrae tipo de carta."""
        words = query.split()
        remaining_words = []
        found_type = None
        extracted: list[str] = []

        for word in words:
            clean_word = word.strip(".,!?;:")
            type_found = False

            for card_type, patterns in CARD_TYPE_PATTERNS.items():
                if clean_word in patterns:
                    found_type = card_type
                    extracted.append(clean_word)
                    type_found = True
                    break

            if not type_found:
                remaining_words.append(word)

        return " ".join(remaining_words), found_type, extracted

    def _extract_keywords(self, query: str) -> tuple[str, list[str], list[str]]:
        """Extrae keywords/habilidades (multi-palabra primero, luego simples)."""
        keywords: list[str] = []
        extracted: list[str] = []
        working_query = query

        # 1. Extraer keywords multi-palabra primero
        for pattern, keyword in self._multi_word_keywords:
            match = pattern.search(working_query)
            if match:
                # Ignorar "elder dragon" como formato, no keyword
                if keyword == "commander_format":
                    working_query = pattern.sub("", working_query, count=1)
                    extracted.append(match.group(0))
                    continue
                keywords.append(keyword)
                extracted.append(match.group(0))
                working_query = pattern.sub("", working_query, count=1)

        # 2. Extraer keywords simples
        words = working_query.split()
        remaining_words = []

        for word in words:
            clean_word = word.strip(".,!?;:")
            keyword_found = False

            for keyword, patterns in SIMPLE_KEYWORD_PATTERNS.items():
                if clean_word in patterns:
                    keywords.append(keyword)
                    extracted.append(clean_word)
                    keyword_found = True
                    break

            if not keyword_found:
                remaining_words.append(word)

        return " ".join(remaining_words), list(set(keywords)), extracted

    def _extract_format(self, query: str) -> tuple[str, str | None, list[str]]:
        """Extrae formato de juego (multi-palabra primero)."""
        working_query = query
        found_format = None
        extracted: list[str] = []

        # 1. Buscar formatos multi-palabra primero
        for pattern, fmt in self._multi_word_formats:
            match = pattern.search(working_query)
            if match:
                found_format = fmt
                extracted.append(match.group(0))
                working_query = pattern.sub("", working_query, count=1)
                break  # Solo un formato

        # 2. Buscar formatos de una palabra
        if not found_format:
            words = working_query.split()
            remaining_words = []

            for word in words:
                clean_word = word.strip(".,!?;:")
                format_found = False

                for fmt, patterns in FORMAT_PATTERNS.items():
                    if clean_word in patterns:
                        found_format = fmt
                        extracted.append(clean_word)
                        format_found = True
                        break

                if not format_found:
                    remaining_words.append(word)

            working_query = " ".join(remaining_words)

        return working_query, found_format, extracted

    def _extract_cmc(self, query: str) -> tuple[str, dict[str, Any], list[str]]:
        """Extrae restricciones de CMC."""
        cmc_filters: dict[str, Any] = {}
        extracted: list[str] = []
        working_query = query

        for pattern, result in self._cmc_patterns:
            match = pattern.search(working_query)
            if match:
                if isinstance(result, tuple):
                    key, value = result
                    cmc_filters[key] = value
                elif result == "cmc_lt" and match.group(1):
                    cmc_filters["max_cmc"] = int(match.group(1)) - 1
                elif result == "cmc_gt" and match.group(1):
                    cmc_filters["min_cmc"] = int(match.group(1)) + 1
                elif result == "cmc_lte" and match.group(1):
                    cmc_filters["max_cmc"] = int(match.group(1))
                elif result == "cmc_gte" and match.group(1):
                    cmc_filters["min_cmc"] = int(match.group(1))

                extracted.append(match.group(0))
                working_query = pattern.sub("", working_query, count=1)

        return working_query, cmc_filters, extracted

    def _clean_semantic_query(
        self, query: str, extracted_parts: list[str]
    ) -> str:
        """Limpia la query semántica removiendo stop words y normalizando."""
        # Remover partes extraídas
        for part in extracted_parts:
            query = query.replace(part.lower(), "")

        # Remover stop words
        words = query.split()
        cleaned_words = [w for w in words if w not in STOP_WORDS]

        # Normalizar espacios
        result = " ".join(cleaned_words).strip()

        # Remover caracteres sueltos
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
        # Si la query original tiene mayúsculas y parece un nombre propio
        has_caps = any(c.isupper() for c in original if c.isalpha())
        is_short = len(original.split()) <= 3
        has_no_filters = not filters

        if has_caps and is_short and has_no_filters:
            return "exact_name"

        # Si hay keywords o tipo de carta extraído, es búsqueda de mecánica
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


def parse_search_query(query: str) -> ParsedQuery:
    """Función de conveniencia para parsear una query.

    Args:
        query: Query de búsqueda

    Returns:
        ParsedQuery con filtros extraídos
    """
    parser = get_query_parser()
    return parser.parse(query)
