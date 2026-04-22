"""Tests para el Query Parser con game_code="lairen".

Cobertura:
- Extracción de tribus/subtypes (dragón, pirata, mago, etc.)
- Extracción de tipos de carta Lairen (Criatura, Hechizo, Interrupción, etc.)
- Extracción de formatos Lairen (dominación, antiguo, guardián, etc.)
- Extracción de coste numérico
- Extracción de effect types
- Extracción de keywords Lairen
- Dispatch game_code desconocido → sin filtros
- Backward compat: parse_search_query sin game_code sigue siendo MTG
"""

import pytest

from bff_service.services.query_parser import QueryParser, ParsedQuery, parse_search_query
from bff_service.services.extractors.lairen import LairenQueryExtractor


@pytest.fixture
def parser() -> QueryParser:
    return QueryParser()


@pytest.fixture
def lairen_extractor() -> LairenQueryExtractor:
    return LairenQueryExtractor()


# ================================================================================
# Extractor directo — unitarios
# ================================================================================

class TestLairenExtractorTribes:
    """Tests para extracción de tribus/subtypes."""

    @pytest.mark.parametrize(
        "query,expected_subtype",
        [
            # Tribus principales
            ("dragón", "DRAGON"),
            ("dragones baratos", "DRAGON"),
            ("pirata", "PIRATA"),
            ("piratas", "PIRATA"),
            ("mago", "MAGO"),
            ("magos", "MAGO"),
            ("soldado", "SOLDADO"),
            ("soldados", "SOLDADO"),
            ("elfo", "ELFO"),
            ("elfos", "ELFO"),
            ("demonio", "DEMONIO"),
            ("demonios", "DEMONIO"),
            ("monstruo", "MONSTRUO"),
            ("monstruos", "MONSTRUO"),
            ("humano", "HUMANO"),
            ("humanos", "HUMANO"),
            ("insecto", "INSECTO"),
            ("enano", "ENANO"),
            ("gigante", "GIGANTE"),
            ("triton", "TRITON"),
            ("tritones", "TRITON"),
            ("elemental", "ELEMENTAL"),
            ("elementales", "ELEMENTAL"),
            ("bruja", "BRUJA"),
            ("brujas", "BRUJA"),
            ("desertor", "DESERTOR"),
            ("monje", "MONJE"),
            ("realeza", "REALEZA"),
            ("drow", "DROW"),
            ("djinn", "DJINN"),
            ("animal", "ANIMAL"),
            ("jakari", "JAKARI"),
            ("mimetico", "MIMETICO"),
            ("artifice", "ARTIFICE"),
            # Subtipos de velocidad
            ("rapida", "RAPIDA"),
            ("eterno", "ETERNO"),
            ("eternos", "ETERNO"),
        ],
    )
    def test_tribe_extraction(
        self, lairen_extractor: LairenQueryExtractor, query: str, expected_subtype: str
    ) -> None:
        cleaned, filters = lairen_extractor.extract(query.lower())
        assert filters.get("subtype") == expected_subtype

    def test_no_tribe_returns_none(self, lairen_extractor: LairenQueryExtractor) -> None:
        cleaned, filters = lairen_extractor.extract("carta poderosa")
        assert "subtype" not in filters

    def test_tribe_word_removed_from_query(self, lairen_extractor: LairenQueryExtractor) -> None:
        cleaned, filters = lairen_extractor.extract("dragones poderosos")
        assert filters.get("subtype") == "DRAGON"
        assert "dragones" not in cleaned
        assert "poderosos" in cleaned

    def test_only_first_tribe_captured(self, lairen_extractor: LairenQueryExtractor) -> None:
        """Cuando hay dos tribus, se captura la primera."""
        cleaned, filters = lairen_extractor.extract("dragones piratas")
        assert filters.get("subtype") in ("DRAGON", "PIRATA")


class TestLairenExtractorCardTypes:
    """Tests para extracción de tipos de carta Lairen."""

    @pytest.mark.parametrize(
        "query,expected_type",
        [
            ("criatura dragón", "criatura"),
            ("criaturas legendarias", "criatura"),
            ("hechizo rápido", "hechizo"),
            ("hechizos de daño", "hechizo"),
            ("interrupción", "interrupcion"),
            ("artefacto", "artefacto"),
            ("artefactos", "artefacto"),
            ("equipamiento", "artefacto"),  # "equipamiento" es subtipo de Artefacto
            ("maldición", "maldicion"),
            ("encantamiento", "encantamiento"),
        ],
    )
    def test_card_type_extraction(
        self, lairen_extractor: LairenQueryExtractor, query: str, expected_type: str
    ) -> None:
        cleaned, filters = lairen_extractor.extract(query.lower())
        assert filters.get("card_type") == expected_type


class TestLairenExtractorFormats:
    """Tests para extracción de formatos Lairen."""

    @pytest.mark.parametrize(
        "query,expected_format",
        [
            ("cartas para dominación", "dominacion"),
            ("formato antiguo", "antiguo"),
            ("guardián", "guardian"),
            ("escudero", "escudero"),
            ("alianza", "alianza"),
            ("sellado", "sellado"),
            ("draft", "draft"),
            ("alquimia", "alquimia"),
        ],
    )
    def test_format_extraction(
        self, lairen_extractor: LairenQueryExtractor, query: str, expected_format: str
    ) -> None:
        cleaned, filters = lairen_extractor.extract(query.lower())
        assert filters.get("format") == expected_format


class TestLairenExtractorCost:
    """Tests para extracción de coste."""

    @pytest.mark.parametrize(
        "query,expected_filters",
        [
            ("criaturas baratas", {"max_cmc": 2}),
            ("hechizos baratos", {"max_cmc": 2}),
            ("cartas caras", {"min_cmc": 5}),
            ("bajo coste", {"max_cmc": 2}),
            ("alto costo", {"min_cmc": 5}),
        ],
    )
    def test_cost_extraction(
        self, lairen_extractor: LairenQueryExtractor, query: str, expected_filters: dict
    ) -> None:
        cleaned, filters = lairen_extractor.extract(query.lower())
        for key, value in expected_filters.items():
            assert filters.get(key) == value


class TestLairenExtractorEffectTypes:
    """Tests para extracción de effect types."""

    @pytest.mark.parametrize(
        "query,expected_effect",
        [
            ("hechizo de daño", "damage"),
            ("contrarrestar hechizo", "counter"),
            ("destierro", "exile"),
            ("refuerzo criaturas", "buff"),
            ("destruir criatura", "destruction"),
            ("robar carta", "draw"),
            ("buscar criatura", "tutor"),
        ],
    )
    def test_effect_type_extraction(
        self, lairen_extractor: LairenQueryExtractor, query: str, expected_effect: str
    ) -> None:
        cleaned, filters = lairen_extractor.extract(query.lower())
        assert filters.get("effect_type") == expected_effect


class TestLairenExtractorKeywords:
    """Tests para extracción de keywords Lairen."""

    @pytest.mark.parametrize(
        "query,expected_keywords",
        [
            ("prisa", ["haste"]),
            ("velocidad", ["haste"]),
            ("defensor", ["defender"]),
            ("defensora", ["defender"]),
            ("equip", ["equip"]),
        ],
    )
    def test_keyword_extraction(
        self, lairen_extractor: LairenQueryExtractor, query: str, expected_keywords: list[str]
    ) -> None:
        cleaned, filters = lairen_extractor.extract(query.lower())
        assert sorted(filters.get("keywords", [])) == sorted(expected_keywords)


# ================================================================================
# QueryParser con game_code="lairen"
# ================================================================================

class TestQueryParserLairen:
    """Tests para QueryParser.parse() con game_code='lairen'."""

    def test_tribe_filter(self, parser: QueryParser) -> None:
        result = parser.parse("criaturas dragón", game_code="lairen")
        assert result.filters.get("subtype") == "DRAGON"

    def test_card_type_filter(self, parser: QueryParser) -> None:
        result = parser.parse("criaturas baratas", game_code="lairen")
        assert result.filters.get("card_type") == "criatura"

    def test_format_filter(self, parser: QueryParser) -> None:
        result = parser.parse("cartas para dominación", game_code="lairen")
        assert result.filters.get("format") == "dominacion"

    def test_multiple_filters(self, parser: QueryParser) -> None:
        """Combina tribu + tipo en una query."""
        result = parser.parse("criaturas pirata", game_code="lairen")
        assert result.filters.get("subtype") == "PIRATA"
        assert result.filters.get("card_type") == "criatura"

    def test_semantic_query_cleaned(self, parser: QueryParser) -> None:
        """Las palabras de filtro se remueven de la query semántica."""
        result = parser.parse("dragones baratos", game_code="lairen")
        assert result.filters.get("subtype") == "DRAGON"
        assert result.filters.get("max_cmc") == 2
        assert "dragones" not in result.semantic_query

    def test_card_name_with_comma_has_no_comma_in_semantic_query(self, parser: QueryParser) -> None:
        """Nombres con coma no deben dejar comas residuales en semantic_query."""
        # "EL GARRUANO, LEYENDA DE HAMRRA" → stop words removidas → sin coma residual
        result = parser.parse("EL GARRUANO, LEYENDA DE HAMRRA", game_code="lairen")
        assert "," not in result.semantic_query
        assert "garruano" in result.semantic_query

    def test_has_filters(self, parser: QueryParser) -> None:
        result = parser.parse("criaturas pirata", game_code="lairen")
        assert result.has_filters is True

    def test_no_filters(self, parser: QueryParser) -> None:
        result = parser.parse("Yorō", game_code="lairen")
        assert result.has_filters is False

    def test_exact_name_query_type(self, parser: QueryParser) -> None:
        """Nombre propio corto sin filtros → exact_name."""
        result = parser.parse("Yorō", game_code="lairen")
        assert result.query_type == "exact_name"

    def test_mechanic_query_type(self, parser: QueryParser) -> None:
        """Tipo de carta extraído → mechanic."""
        result = parser.parse("criaturas dragón", game_code="lairen")
        assert result.query_type == "mechanic"

    def test_to_vector_filters(self, parser: QueryParser) -> None:
        """to_vector_filters no incluye claves internas."""
        result = parser.parse("criaturas pirata", game_code="lairen")
        vector_filters = result.to_vector_filters()
        # No debe haber claves con prefijo _
        assert not any(k.startswith("_") for k in vector_filters)
        assert "subtype" in vector_filters
        assert "card_type" in vector_filters


# ================================================================================
# Dispatch para game_code desconocido
# ================================================================================

class TestUnknownGameCode:
    """Tests para juego no registrado."""

    def test_unknown_game_returns_no_filters(self, parser: QueryParser) -> None:
        """game_code desconocido → sin filtros, query intacta para semántica."""
        result = parser.parse("some query", game_code="pokemon")
        assert result.filters == {}

    def test_unknown_game_preserves_query(self, parser: QueryParser) -> None:
        result = parser.parse("dragon attack card", game_code="yugioh")
        assert "dragon" in result.semantic_query
        assert "attack" in result.semantic_query

    def test_unknown_game_query_type(self, parser: QueryParser) -> None:
        result = parser.parse("Black Luster Soldier", game_code="yugioh")
        assert result.query_type == "exact_name"


# ================================================================================
# Backward compat
# ================================================================================

class TestBackwardCompat:
    """Tests para compatibilidad hacia atrás."""

    def test_parse_search_query_no_game_code(self) -> None:
        """Sin game_code → comportamiento MTG (default)."""
        result = parse_search_query("blue creature")
        assert "U" in result.filters.get("colors", [])
        assert result.filters.get("card_type") == "creature"

    def test_parse_search_query_explicit_mtg(self) -> None:
        result = parse_search_query("red instant", game_code="mtg")
        assert "R" in result.filters.get("colors", [])
        assert result.filters.get("card_type") == "instant"

    def test_parse_search_query_lairen(self) -> None:
        result = parse_search_query("criaturas dragón", game_code="lairen")
        assert result.filters.get("subtype") == "DRAGON"
        assert result.filters.get("card_type") == "criatura"

    def test_mtg_terms_ignored_in_lairen(self) -> None:
        """Términos MTG (WUBRG, guild names) no generan filtros en Lairen."""
        result = parse_search_query("azorius creature", game_code="lairen")
        assert "colors" not in result.filters
        assert "card_type" not in result.filters

    def test_lairen_terms_ignored_in_mtg(self) -> None:
        """Términos Lairen (tribus) no generan filtros en MTG."""
        result = parse_search_query("dragones piratas", game_code="mtg")
        assert "subtype" not in result.filters
