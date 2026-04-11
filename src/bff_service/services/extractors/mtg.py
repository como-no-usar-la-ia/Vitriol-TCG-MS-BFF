"""Extractor de filtros para Magic: The Gathering."""

import re
from typing import Any


# ================================================================================
# Mapeos de colores (ES/EN → código MTG)
# ================================================================================

_COLOR_NAMES_TO_CODE: dict[str, str] = {
    # Español (incluyendo plurales y género)
    "blanco": "W", "blanca": "W", "blancos": "W", "blancas": "W",
    "azul": "U", "azules": "U",
    "negro": "B", "negra": "B", "negros": "B", "negras": "B",
    "rojo": "R", "roja": "R", "rojos": "R", "rojas": "R",
    "verde": "G", "verdes": "G",
    "incoloro": "C", "incolora": "C", "incoloros": "C", "incoloras": "C",
    # English
    "white": "W", "blue": "U", "black": "B", "red": "R",
    "green": "G", "colorless": "C",
}

_COLOR_COMPOUND_PATTERNS: list[tuple[str, list[str]]] = [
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

_CARD_TYPE_PATTERNS: dict[str, list[str]] = {
    "creature":     ["creature", "criatura", "criaturas", "creatures"],
    "instant":      ["instant", "instantáneo", "instantáneos", "instants"],
    "sorcery":      ["sorcery", "hechizo", "hechizos", "conjuro", "conjuros", "sorceries"],
    "enchantment":  ["enchantment", "encantamiento", "encantamientos", "enchantments"],
    "artifact":     ["artifact", "artefacto", "artefactos", "artifacts"],
    "planeswalker": ["planeswalker", "caminante", "caminantes", "planeswalkers"],
    "land":         ["land", "tierra", "tierras", "lands"],
    "battle":       ["battle", "batalla", "batallas", "battles"],
}

# Keywords multi-palabra (se procesan antes que las simples)
_MULTI_WORD_KEYWORDS: list[tuple[str, str]] = [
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

_SIMPLE_KEYWORD_PATTERNS: dict[str, list[str]] = {
    "flying":        ["flying", "volar", "vuelo", "volador", "voladores", "vuelan"],
    "haste":         ["haste", "prisa", "velocidad"],
    "trample":       ["trample", "arrollar", "arrollador"],
    "vigilance":     ["vigilance", "vigilancia", "vigilante"],
    "deathtouch":    ["deathtouch"],
    "lifelink":      ["lifelink"],
    "first_strike":  ["golpe inicial"],
    "reach":         ["reach", "alcance"],
    "hexproof":      ["hexproof", "antimaleficio"],
    "indestructible": ["indestructible"],
    "flash":         ["flash", "destello"],
    "menace":        ["menace", "amenaza"],
    "ward":          ["ward", "resguardo"],
    "protection":    ["protection", "protección", "proteccion"],
    "prowess":       ["prowess", "pericia"],
    "defender":      ["defender", "defensor"],
    "shadow":        ["shadow", "sombra"],
    "fear":          ["fear", "miedo"],
    "intimidate":    ["intimidate", "intimidar"],
}


# ================================================================================
# Formatos de juego (MTG)
# ================================================================================

_FORMAT_PATTERNS: dict[str, list[str]] = {
    "standard":      ["standard", "estándar", "estandar"],
    "modern":        ["modern", "moderno", "modernos"],
    "legacy":        ["legacy", "legado", "legados"],
    "vintage":       ["vintage"],
    "commander":     ["commander", "comandante", "comandantes", "edh"],
    "pioneer":       ["pioneer", "pionero", "pioneros"],
    "pauper":        ["pauper"],
    "historic":      ["historic", "histórico", "historico"],
    "brawl":         ["brawl"],
    "oathbreaker":   ["oathbreaker", "rompejuramento"],
    "frontier":      ["frontier", "frontera"],
    "penny_dreadful": ["penny dreadful", "penny", "dreadful"],
    "duel_commander": ["duel commander", "duel", "1v1 commander"],
}

_MULTI_WORD_FORMATS: list[tuple[str, str]] = [
    (r"\belder\s+dragon\b", "commander"),
    (r"\bduel\s+commander\b", "duel_commander"),
    (r"\bpenny\s+dreadful\b", "penny_dreadful"),
    (r"\b1v1\s+commander\b", "duel_commander"),
]


# ================================================================================
# Patrones de CMC
# ================================================================================

_CMC_PATTERNS: list[tuple[str, Any]] = [
    (r"\b(cheap|barato|barata|baratos|baratas|low\s+cost|bajo\s+coste)\b", ("max_cmc", 2)),
    (r"\b(expensive|caro|cara|caros|caras|high\s+cost|alto\s+coste|costoso)\b", ("min_cmc", 5)),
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
    (r"\b(?:cmc|cost|coste)?\s*(?:<|menor|less|bajo)\s*(\d+)\b", "cmc_lt"),
    (r"\b(?:cmc|cost|coste)?\s*(?:>|mayor|more|alto)\s*(\d+)\b", "cmc_gt"),
    (r"\b(?:cmc|cost|coste)?\s*(?:<=|menor\s+o\s+igual)\s*(\d+)\b", "cmc_lte"),
    (r"\b(?:cmc|cost|coste)?\s*(?:>=|mayor\s+o\s+igual)\s*(\d+)\b", "cmc_gte"),
]


class MTGQueryExtractor:
    """Extractor de filtros para Magic: The Gathering.

    Mapea términos en ES/EN a filtros estructurados:
    - Colores WUBRG (simples, compuestos, guild names)
    - Tipos de carta (Creature, Instant, Sorcery, Land, etc.)
    - Keywords/habilidades (flying, haste, trample, etc.)
    - Formatos (Standard, Commander, Modern, etc.)
    - CMC (barato/caro, N-drops, comparadores)
    """

    def __init__(self) -> None:
        self._compound_color_patterns = [
            (re.compile(p, re.IGNORECASE), colors)
            for p, colors in _COLOR_COMPOUND_PATTERNS
        ]
        self._cmc_patterns = [
            (re.compile(p, re.IGNORECASE), result)
            for p, result in _CMC_PATTERNS
        ]
        self._multi_word_keywords = [
            (re.compile(p, re.IGNORECASE), kw)
            for p, kw in _MULTI_WORD_KEYWORDS
        ]
        self._multi_word_formats = [
            (re.compile(p, re.IGNORECASE), fmt)
            for p, fmt in _MULTI_WORD_FORMATS
        ]

    def extract(self, query: str) -> tuple[str, dict[str, Any]]:
        """Extrae filtros MTG de la query y devuelve la query limpia."""
        filters: dict[str, Any] = {}

        query, colors = self._extract_compound_colors(query)
        if colors:
            filters["colors"] = colors

        query, single_colors = self._extract_single_colors(query)
        if single_colors:
            existing = filters.get("colors", [])
            all_colors = list(set(existing + single_colors))
            if "M" in all_colors and len(all_colors) > 1:
                all_colors.remove("M")
            filters["colors"] = all_colors

        if filters.get("colors"):
            filters["_color_names"] = [c for c in filters["colors"] if c != "M"]

        query, card_type = self._extract_card_type(query)
        if card_type:
            filters["card_type"] = card_type

        query, keywords = self._extract_keywords(query)
        if keywords:
            filters["keywords"] = keywords

        query, game_format = self._extract_format(query)
        if game_format:
            filters["format"] = game_format

        query, cmc_filters = self._extract_cmc(query)
        filters.update(cmc_filters)

        return query, filters

    def _extract_compound_colors(self, query: str) -> tuple[str, list[str]]:
        colors: list[str] = []
        for pattern, color_list in self._compound_color_patterns:
            if pattern.search(query):
                colors.extend(color_list)
                query = pattern.sub("", query, count=1)
        return query, colors

    def _extract_single_colors(self, query: str) -> tuple[str, list[str]]:
        colors: list[str] = []
        remaining: list[str] = []
        for word in query.split():
            clean = word.strip(".,!?;:")
            if clean in _COLOR_NAMES_TO_CODE:
                colors.append(_COLOR_NAMES_TO_CODE[clean])
            else:
                remaining.append(word)
        return " ".join(remaining), list(set(colors))

    def _extract_card_type(self, query: str) -> tuple[str, str | None]:
        remaining: list[str] = []
        found: str | None = None
        for word in query.split():
            clean = word.strip(".,!?;:")
            matched = False
            for card_type, patterns in _CARD_TYPE_PATTERNS.items():
                if clean in patterns:
                    found = card_type
                    matched = True
                    break
            if not matched:
                remaining.append(word)
        return " ".join(remaining), found

    def _extract_keywords(self, query: str) -> tuple[str, list[str]]:
        keywords: list[str] = []

        for pattern, keyword in self._multi_word_keywords:
            if pattern.search(query):
                if keyword == "commander_format":
                    query = pattern.sub("", query, count=1)
                    continue
                keywords.append(keyword)
                query = pattern.sub("", query, count=1)

        remaining: list[str] = []
        for word in query.split():
            clean = word.strip(".,!?;:")
            matched = False
            for keyword, patterns in _SIMPLE_KEYWORD_PATTERNS.items():
                if clean in patterns:
                    keywords.append(keyword)
                    matched = True
                    break
            if not matched:
                remaining.append(word)

        return " ".join(remaining), list(set(keywords))

    def _extract_format(self, query: str) -> tuple[str, str | None]:
        found: str | None = None

        for pattern, fmt in self._multi_word_formats:
            if pattern.search(query):
                found = fmt
                query = pattern.sub("", query, count=1)
                break

        if not found:
            remaining: list[str] = []
            for word in query.split():
                clean = word.strip(".,!?;:")
                matched = False
                for fmt, patterns in _FORMAT_PATTERNS.items():
                    if clean in patterns:
                        found = fmt
                        matched = True
                        break
                if not matched:
                    remaining.append(word)
            query = " ".join(remaining)

        return query, found

    def _extract_cmc(self, query: str) -> tuple[str, dict[str, Any]]:
        cmc_filters: dict[str, Any] = {}
        for pattern, result in self._cmc_patterns:
            match = pattern.search(query)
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
                query = pattern.sub("", query, count=1)
        return query, cmc_filters
