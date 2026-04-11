"""Extractor de filtros para Lairen TCG."""

import re
from typing import Any


# ================================================================================
# Tribus/subtypes de Lairen TCG (ES → código interno UPPER)
# ================================================================================

_TRIBE_NAMES: dict[str, str] = {
    # Tribus — singular y plural
    "dragón": "DRAGON", "dragon": "DRAGON", "dragones": "DRAGON",
    "pirata": "PIRATA", "piratas": "PIRATA",
    "mago": "MAGO", "magos": "MAGO",
    "soldado": "SOLDADO", "soldados": "SOLDADO",
    "elfo": "ELFO", "elfos": "ELFO",
    "demonio": "DEMONIO", "demonios": "DEMONIO",
    "monstruo": "MONSTRUO", "monstruos": "MONSTRUO",
    "humano": "HUMANO", "humanos": "HUMANO",
    "insecto": "INSECTO", "insectos": "INSECTO",
    "enano": "ENANO", "enanos": "ENANO",
    "gigante": "GIGANTE", "gigantes": "GIGANTE",
    "tritón": "TRITON", "triton": "TRITON", "tritones": "TRITON",
    "elemental": "ELEMENTAL", "elementales": "ELEMENTAL",
    "bruja": "BRUJA", "brujas": "BRUJA",
    "desertor": "DESERTOR", "desertores": "DESERTOR",
    "monje": "MONJE", "monjes": "MONJE",
    "realeza": "REALEZA",
    "drow": "DROW",
    "djinn": "DJINN",
    "animal": "ANIMAL", "animales": "ANIMAL",
    "jakari": "JAKARI",
    "mimético": "MIMETICO", "mimetico": "MIMETICO", "miméticos": "MIMETICO",
    "artifice": "ARTIFICE",
    # Subtipos de velocidad
    "rápido": "RAPIDA", "rápida": "RAPIDA", "rapida": "RAPIDA",
    "eterno": "ETERNO", "eterna": "ETERNO", "eternos": "ETERNO",
}


# ================================================================================
# Tipos de carta Lairen (ES)
# ================================================================================

_CARD_TYPE_PATTERNS: dict[str, list[str]] = {
    "criatura":    ["criatura", "criaturas"],
    "hechizo":     ["hechizo", "hechizos"],
    "interrupcion": ["interrupción", "interrupcion", "interrupciones", "contraataque"],
    "artefacto":   ["artefacto", "artefactos", "equipamiento"],
    "maldicion":   ["maldición", "maldicion", "maldiciones"],
    "encantamiento": ["encantamiento", "encantamientos"],
}


# ================================================================================
# Formatos Lairen
# ================================================================================

_FORMAT_PATTERNS: dict[str, list[str]] = {
    "dominacion":  ["dominación", "dominacion"],
    "antiguo":     ["antiguo"],
    "guardian":    ["guardián", "guardian"],
    "escudero":    ["escudero"],
    "alianza":     ["alianza"],
    "sellado":     ["sellado"],
    "draft":       ["draft"],
    "alquimia":    ["alquimia"],
}


# ================================================================================
# Tipos de efecto
# ================================================================================

_EFFECT_TYPE_PATTERNS: dict[str, list[str]] = {
    "damage":          ["daño", "daños", "damage"],
    "counter":         ["contrarrestar", "contrarresta", "negar", "niega", "counter", "counters"],
    "exile":           ["destierro", "desterrar", "destierras", "exile", "exilar"],
    "buff":            ["refuerzo", "reforzar", "potenciar", "buff", "fortalecer"],
    "token_generation": ["tokens", "invocar tokens", "generar tokens"],
    "destruction":     ["destruir", "destrucción", "destruccion", "destroy"],
    "draw":            ["robar", "roba", "robo", "draw"],
    "tutor":           ["buscar", "búsqueda", "busca", "tutor"],
}

# Keywords Lairen (de attributes.keywords en el adaptador)
_KEYWORD_PATTERNS: dict[str, list[str]] = {
    "haste":     ["prisa", "velocidad", "ataque rápido", "haste"],
    "defender":  ["defensor", "defensora", "defender", "defensa"],
    "equip":     ["equip"],  # "equipamiento" se usa como tipo de carta (Artefacto - Equipamiento)
    "transform": ["transformar", "transforma", "transform"],
}

_MULTI_WORD_KEYWORDS: list[tuple[str, str]] = [
    (r"\bataque\s+rápido\b", "haste"),
    (r"\binvocar\s+tokens?\b", "token_generation"),
    (r"\bgenerar\s+tokens?\b", "token_generation"),
]


# ================================================================================
# Patrones de coste (numérico directo, no CMC)
# ================================================================================

_COST_PATTERNS: list[tuple[str, Any]] = [
    (r"\b(barato|barata|baratos|baratas|bajo\s+coste|bajo\s+costo)\b", ("max_cmc", 2)),
    (r"\b(caro|cara|caros|caras|alto\s+coste|alto\s+costo|costoso)\b", ("min_cmc", 5)),
    (r"\bcoste?\s*(?:<|menor)\s*(\d+)\b", "cost_lt"),
    (r"\bcoste?\s*(?:>|mayor)\s*(\d+)\b", "cost_gt"),
    (r"\bcoste?\s*(?:<=|menor\s+o\s+igual)\s*(\d+)\b", "cost_lte"),
    (r"\bcoste?\s*(?:>=|mayor\s+o\s+igual)\s*(\d+)\b", "cost_gte"),
    (r"\b(\d+)[\s-]?(?:coste|costo|puntos?)\b", "cost_exact"),
]


class LairenQueryExtractor:
    """Extractor de filtros para Lairen TCG.

    Mapea términos en español a filtros estructurados:
    - Tribus/subtypes (dragón, pirata, mago, soldado, elfo, demonio, etc.)
    - Tipos de carta (Criatura, Hechizo, Interrupción, Artefacto, Maldición)
    - Formatos (dominación, antiguo, guardián, escudero, alianza, sellado, draft, alquimia)
    - Coste numérico directo (barato/caro, N-coste, comparadores)
    - Effect types (daño, contrarrestar, destierro, refuerzo, tokens)
    - Keywords (prisa, defensor, equipamiento)
    """

    def __init__(self) -> None:
        self._multi_word_keywords = [
            (re.compile(p, re.IGNORECASE), kw)
            for p, kw in _MULTI_WORD_KEYWORDS
        ]
        self._cost_patterns = [
            (re.compile(p, re.IGNORECASE), result)
            for p, result in _COST_PATTERNS
        ]

    def extract(self, query: str) -> tuple[str, dict[str, Any]]:
        """Extrae filtros Lairen de la query y devuelve la query limpia."""
        filters: dict[str, Any] = {}

        query, subtype = self._extract_tribe(query)
        if subtype:
            filters["subtype"] = subtype

        query, card_type = self._extract_card_type(query)
        if card_type:
            filters["card_type"] = card_type

        query, keywords = self._extract_keywords(query)
        if keywords:
            filters["keywords"] = keywords

        query, effect_type = self._extract_effect_type(query)
        if effect_type:
            filters["effect_type"] = effect_type

        query, game_format = self._extract_format(query)
        if game_format:
            filters["format"] = game_format

        query, cost_filters = self._extract_cost(query)
        filters.update(cost_filters)

        return query, filters

    def _extract_tribe(self, query: str) -> tuple[str, str | None]:
        remaining: list[str] = []
        found: str | None = None
        for word in query.split():
            clean = word.strip(".,!?;:")
            if clean in _TRIBE_NAMES and not found:
                found = _TRIBE_NAMES[clean]
            else:
                remaining.append(word)
        return " ".join(remaining), found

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
                keywords.append(keyword)
                query = pattern.sub("", query, count=1)

        remaining: list[str] = []
        for word in query.split():
            clean = word.strip(".,!?;:")
            matched = False
            for keyword, patterns in _KEYWORD_PATTERNS.items():
                if clean in patterns:
                    keywords.append(keyword)
                    matched = True
                    break
            if not matched:
                remaining.append(word)

        return " ".join(remaining), list(set(keywords))

    def _extract_effect_type(self, query: str) -> tuple[str, str | None]:
        remaining: list[str] = []
        found: str | None = None
        for word in query.split():
            clean = word.strip(".,!?;:")
            matched = False
            for effect, patterns in _EFFECT_TYPE_PATTERNS.items():
                if clean in patterns:
                    found = effect
                    matched = True
                    break
            if not matched:
                remaining.append(word)
        return " ".join(remaining), found

    def _extract_format(self, query: str) -> tuple[str, str | None]:
        remaining: list[str] = []
        found: str | None = None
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
        return " ".join(remaining), found

    def _extract_cost(self, query: str) -> tuple[str, dict[str, Any]]:
        cost_filters: dict[str, Any] = {}
        for pattern, result in self._cost_patterns:
            match = pattern.search(query)
            if match:
                if isinstance(result, tuple):
                    key, value = result
                    cost_filters[key] = value
                elif result == "cost_lt" and match.group(1):
                    cost_filters["max_cmc"] = int(match.group(1)) - 1
                elif result == "cost_gt" and match.group(1):
                    cost_filters["min_cmc"] = int(match.group(1)) + 1
                elif result == "cost_lte" and match.group(1):
                    cost_filters["max_cmc"] = int(match.group(1))
                elif result == "cost_gte" and match.group(1):
                    cost_filters["min_cmc"] = int(match.group(1))
                elif result == "cost_exact" and match.group(1):
                    cost_filters["max_cmc"] = int(match.group(1))
                query = pattern.sub("", query, count=1)
        return query, cost_filters
