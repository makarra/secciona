"""Compara dos ediciones del seccionado censal por superficie."""

from .comparacion import Comparacion, comparar
from .geojson import Capa, cargar_geojson

__all__ = ["Capa", "Comparacion", "cargar_geojson", "comparar"]
