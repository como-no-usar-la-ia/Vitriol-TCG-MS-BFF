"""Protocolo base para extractores de filtros por juego."""

from typing import Any, Protocol


class GameQueryExtractor(Protocol):
    """Extrae filtros estructurados de una query en lenguaje natural.

    Cada juego implementa este protocolo para mapear términos propios
    (tipos de carta, formatos, atributos) a filtros usables por el pipeline
    de búsqueda híbrida.

    El extractor recibe la query en __REDACTADO_PASSWORDS__ y devuelve:
    - La query con las palabras de filtro removidas (lista para stop words)
    - Un dict con los filtros extraídos

    No realiza limpieza de stop words ni detección de tipo de query;
    esa responsabilidad queda en QueryParser.
    """

    def extract(self, query: str) -> tuple[str, dict[str, Any]]:
        """Extrae filtros específicos del juego de una query en lenguaje natural.

        Args:
            query: Query en __REDACTADO_PASSWORDS__, lista para procesamiento.

        Returns:
            Tupla (cleaned_query, filters) donde:
            - cleaned_query: query con palabras de filtro removidas
            - filters: filtros estructurados extraídos (colores, tipo, formato, etc.)
        """
        ...
