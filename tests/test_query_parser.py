"""Tests para el Query Parser Service.

Cobertura:
- Extracción de colores (ES/EN, simples y compuestos)
- Extracción de tipos de carta
- Extracción de keywords/habilidades
- Extracción de formatos
- Extracción de restricciones de CMC
- Limpieza de query semántica
- Detección de tipo de query
"""

import pytest

from bff_service.services.query_parser import (
    QueryParser,
    ParsedQuery,
    parse_search_query,
    get_query_parser,
)


@pytest.fixture
def parser() -> QueryParser:
    """Fixture que proporciona una instancia del parser."""
    return QueryParser()


class TestColorExtraction:
    """Tests para extracción de colores."""

    @pytest.mark.parametrize(
        "query,expected_colors",
        [
            # Español
            ("cartas azules", ["U"]),
            ("criaturas rojas", ["R"]),
            ("blanco", ["W"]),
            ("negro", ["B"]),
            ("verde", ["G"]),
            ("incoloro", ["C"]),
            # English
            ("blue cards", ["U"]),
            ("red creatures", ["R"]),
            ("white", ["W"]),
            ("black", ["B"]),
            ("green", ["G"]),
            ("colorless", ["C"]),
            # Multiple colors
            ("blue and red", ["U", "R"]),
            ("blanco y negro", ["W", "B"]),
            ("red blue green", ["R", "U", "G"]),
        ],
    )
    def test_single_color_extraction(
        self, parser: QueryParser, query: str, expected_colors: list[str]
    ) -> None:
        """Extrae colores individuales correctamente."""
        result = parser.parse(query)
        assert sorted(result.filters.get("colors", [])) == sorted(expected_colors)

    def test_compound_color_guild_names(self, parser: QueryParser) -> None:
        """Extrae colores de nombres de guilds (Azorius, Rakdos, etc.)."""
        # Azorius = U + W
        result = parser.parse("azorius cards")
        assert "U" in result.filters.get("colors", [])
        assert "W" in result.filters.get("colors", [])

        # Rakdos = B + R
        result = parser.parse("rakdos creatures")
        assert "B" in result.filters.get("colors", [])
        assert "R" in result.filters.get("colors", [])

    def test_multicolor_marker(self, parser: QueryParser) -> None:
        """Detecta marcador de multi-color."""
        result = parser.parse("multicolor cards")
        colors = result.filters.get("colors", [])
        assert "M" in colors

        result = parser.parse("tres colores")
        colors = result.filters.get("colors", [])
        assert "M" in colors


class TestCardTypeExtraction:
    """Tests para extracción de tipo de carta."""

    @pytest.mark.parametrize(
        "query,expected_type",
        [
            # English
            ("creature cards", "creature"),
            ("instant spells", "instant"),
            ("sorcery", "sorcery"),
            ("enchantment", "enchantment"),
            ("artifact", "artifact"),
            ("planeswalker", "planeswalker"),
            ("land", "land"),
            # Español
            ("criaturas", "creature"),
            ("instantáneo", "instant"),
            ("hechizos", "sorcery"),
            ("encantamiento", "enchantment"),
            ("artefacto", "artifact"),
            ("tierras", "land"),
        ],
    )
    def test_card_type_extraction(
        self, parser: QueryParser, query: str, expected_type: str
    ) -> None:
        """Extrae tipo de carta correctamente."""
        result = parser.parse(query)
        assert result.filters.get("card_type") == expected_type


class TestKeywordExtraction:
    """Tests para extracción de keywords/habilidades."""

    @pytest.mark.parametrize(
        "query,expected_keywords",
        [
            # English single-word
            ("flying creatures", ["flying"]),
            ("creatures with haste", ["haste"]),
            ("trample and reach", ["trample", "reach"]),
            ("deathtouch", ["deathtouch"]),
            ("lifelink", ["lifelink"]),
            ("hexproof", ["hexproof"]),
            ("indestructible", ["indestructible"]),
            ("flash", ["flash"]),
            ("menace", ["menace"]),
            # English multi-word
            ("first strike creature", ["first_strike"]),
            ("double strike creature", ["double_strike"]),
            # Español single-word
            ("volar", ["flying"]),
            ("vuelo", ["flying"]),
            ("prisa", ["haste"]),
            ("arrollar", ["trample"]),
            ("vigilancia", ["vigilance"]),
            ("alcance", ["reach"]),
            # Español multi-word
            ("toque mortal", ["deathtouch"]),
            ("enlace vital", ["lifelink"]),
        ],
    )
    def test_keyword_extraction(
        self, parser: QueryParser, query: str, expected_keywords: list[str]
    ) -> None:
        """Extrae keywords/habilidades correctamente."""
        result = parser.parse(query)
        extracted = result.filters.get("keywords", [])
        assert sorted(extracted) == sorted(expected_keywords)


class TestFormatExtraction:
    """Tests para extracción de formato de juego."""

    @pytest.mark.parametrize(
        "query,expected_format",
        [
            # English
            ("standard legal", "standard"),
            ("modern cards", "modern"),
            ("legacy", "legacy"),
            ("vintage", "vintage"),
            ("commander", "commander"),
            ("edh", "commander"),
            ("pioneer", "pioneer"),
            ("pauper", "pauper"),
            ("historic", "historic"),
            ("brawl", "brawl"),
            # Español
            ("estándar", "standard"),
            ("estandar", "standard"),
            ("moderno", "modern"),
            ("legado", "legacy"),
            ("comandante", "commander"),
            ("pionero", "pioneer"),
        ],
    )
    def test_format_extraction(
        self, parser: QueryParser, query: str, expected_format: str
    ) -> None:
        """Extrae formato de juego correctamente."""
        result = parser.parse(query)
        assert result.filters.get("format") == expected_format


class TestCMCExtraction:
    """Tests para extracción de restricciones de CMC."""

    @pytest.mark.parametrize(
        "query,expected_filters",
        [
            # Cheap/barato
            ("cheap creatures", {"max_cmc": 2}),
            ("cartas baratas", {"max_cmc": 2}),
            ("low cost spells", {"max_cmc": 2}),
            # Expensive/caro
            ("expensive cards", {"min_cmc": 5}),
            ("cartas caras", {"min_cmc": 5}),
            # N-drops con guión
            ("1-drop", {"max_cmc": 1}),
            ("one-drop", {"max_cmc": 1}),
            ("2-drop", {"max_cmc": 2}),
            ("two-drop", {"max_cmc": 2}),
            ("3-drop", {"max_cmc": 3}),
            ("4-drop", {"max_cmc": 4}),
            # N-drops con espacio
            ("1 drop", {"max_cmc": 1}),
            ("one drop", {"max_cmc": 1}),
            ("2 drop", {"max_cmc": 2}),
            ("3 drop", {"max_cmc": 3}),
            ("4 drop", {"max_cmc": 4}),
        ],
    )
    def test_cmc_extraction(
        self, parser: QueryParser, query: str, expected_filters: dict
    ) -> None:
        """Extrae restricciones de CMC correctamente."""
        result = parser.parse(query)
        for key, value in expected_filters.items():
            assert result.filters.get(key) == value


class TestSemanticQueryCleaning:
    """Tests para limpieza de query semántica."""

    def test_removes_color_words(self, parser: QueryParser) -> None:
        """Remueve palabras de color de la query semántica."""
        result = parser.parse("blue dragon creature")
        assert "blue" not in result.semantic_query
        assert "dragon" in result.semantic_query

    def test_removes_type_words(self, parser: QueryParser) -> None:
        """Remueve palabras de tipo de carta."""
        result = parser.parse("red creature with haste")
        # "creature" se remueve, "red" y "haste" se extraen como filtros
        assert "creature" not in result.semantic_query

    def test_removes_stop_words(self, parser: QueryParser) -> None:
        """Remueve stop words."""
        result = parser.parse("cards with flying and haste")
        assert "with" not in result.semantic_query
        assert "and" not in result.semantic_query

    def test_preserves_meaningful_words(self, parser: QueryParser) -> None:
        """Preserva palabras significativas."""
        result = parser.parse("dragon de fuego")
        assert "dragon" in result.semantic_query
        assert "fuego" in result.semantic_query


class TestQueryTypeDetection:
    """Tests para detección de tipo de query."""

    def test_exact_name_detection(self, parser: QueryParser) -> None:
        """Detecta búsqueda de nombre exacto."""
        result = parser.parse("Lightning Bolt")
        assert result.query_type == "exact_name"

    def test_mechanic_detection(self, parser: QueryParser) -> None:
        """Detecta búsqueda por mecánica."""
        result = parser.parse("creatures with flying")
        assert result.query_type == "mechanic"

        result = parser.parse("instant spells")
        assert result.query_type == "mechanic"

    def test_descriptive_detection(self, parser: QueryParser) -> None:
        """Detecta búsqueda descriptiva."""
        result = parser.parse("good removal for control decks")
        assert result.query_type == "descriptive"


class TestComplexQueries:
    """Tests para queries complejas con múltiples filtros."""

    def test_multiple_filters_english(self, parser: QueryParser) -> None:
        """Extrae múltiples filtros en inglés."""
        result = parser.parse("red creatures with haste standard legal")
        assert "R" in result.filters.get("colors", [])
        assert result.filters.get("card_type") == "creature"
        assert "haste" in result.filters.get("keywords", [])
        assert result.filters.get("format") == "standard"

    def test_multiple_filters_spanish(self, parser: QueryParser) -> None:
        """Extrae múltiples filtros en español."""
        result = parser.parse("criaturas azules con vuelo estándar")
        assert "U" in result.filters.get("colors", [])
        assert result.filters.get("card_type") == "creature"
        assert "flying" in result.filters.get("keywords", [])
        assert result.filters.get("format") == "standard"

    def test_multiple_filters_spanish_volar(self, parser: QueryParser) -> None:
        """Extrae múltiples filtros en español con verbo 'volar'."""
        result = parser.parse("criaturas rojas que vuelan")
        assert "R" in result.filters.get("colors", [])
        assert result.filters.get("card_type") == "creature"
        assert "flying" in result.filters.get("keywords", [])

    def test_complex_mixed_query(self, parser: QueryParser) -> None:
        """Maneja queries mixtas ES/EN."""
        result = parser.parse("red instant removal 3 drop")
        assert "R" in result.filters.get("colors", [])
        assert result.filters.get("card_type") == "instant"
        assert result.filters.get("max_cmc") == 3

    def test_no_filters_query(self, parser: QueryParser) -> None:
        """Maneja queries sin filtros detectables."""
        result = parser.parse("dragon")
        assert not result.has_filters
        assert result.semantic_query == "dragon"


class TestParsedQueryProperties:
    """Tests para propiedades de ParsedQuery."""

    def test_has_filters_true(self, parser: QueryParser) -> None:
        """has_filters es True cuando hay filtros."""
        result = parser.parse("blue creature")
        assert result.has_filters is True

    def test_has_filters_false(self, parser: QueryParser) -> None:
        """has_filters es False cuando no hay filtros."""
        result = parser.parse("dragon")
        assert result.has_filters is False

    def test_to_vector_filters_removes_internal(self, parser: QueryParser) -> None:
        """to_vector_filters remueve claves internas."""
        result = parser.parse("blue creature")
        # _color_names es interno
        assert "_color_names" in result.filters
        # Pero no debe aparecer en el output para vector
        vector_filters = result.to_vector_filters()
        assert "_color_names" not in vector_filters
        assert "colors" in vector_filters


class TestGlobalFunctions:
    """Tests para funciones de conveniencia."""

    def test_parse_search_query(self) -> None:
        """parse_search_query funciona correctamente."""
        result = parse_search_query("blue creature")
        assert isinstance(result, ParsedQuery)
        assert "U" in result.filters.get("colors", [])

    def test_get_query_parser_singleton(self) -> None:
        """get_query_parser retorna la misma instancia."""
        parser1 = get_query_parser()
        parser2 = get_query_parser()
        assert parser1 is parser2


class TestEdgeCases:
    """Tests para casos edge."""

    def test_empty_query(self, parser: QueryParser) -> None:
        """Maneja query vacía."""
        result = parser.parse("")
        assert result.semantic_query == ""
        assert not result.has_filters

    def test_whitespace_only(self, parser: QueryParser) -> None:
        """Maneja query con solo espacios."""
        result = parser.parse("   ")
        assert result.semantic_query == ""

    def test_repeated_words(self, parser: QueryParser) -> None:
        """Maneja palabras repetidas."""
        result = parser.parse("blue blue blue")
        colors = result.filters.get("colors", [])
        # Solo debe aparecer una vez
        assert colors.count("U") == 1

    def test_mixed_case(self, parser: QueryParser) -> None:
        """Maneja mayúsculas y minúsculas."""
        result = parser.parse("BLUE Creature WITH HASTE")
        assert "U" in result.filters.get("colors", [])
        assert result.filters.get("card_type") == "creature"
        assert "haste" in result.filters.get("keywords", [])

    def test_special_characters(self, parser: QueryParser) -> None:
        """Maneja caracteres especiales."""
        result = parser.parse("blue, red & green!")
        assert "U" in result.filters.get("colors", [])
        assert "R" in result.filters.get("colors", [])
        assert "G" in result.filters.get("colors", [])
