"""Lectura de zonas poligonales GeoJSON y proyección para medir superficies."""

from __future__ import annotations

import json
import math
import re
from collections.abc import Iterator
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any

from pyproj import CRS, Transformer
from pyproj.exceptions import CRSError, ProjError
from shapely import make_valid, transform, union_all
from shapely.errors import GEOSException
from shapely.geometry import GeometryCollection, MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry

CRS_AREA = "EPSG:6933"

_CRS_ENTRADA = CRS.from_epsg(4326)
_PROYECCION = Transformer.from_crs(_CRS_ENTRADA, CRS_AREA, always_xy=True)
_ALIAS_CRS = {"CRS84": "OGC:CRS84", "WGS84": "EPSG:4326", "WGS 84": "EPSG:4326"}


@dataclass(frozen=True)
class Capa:
    """Secciones proyectadas y códigos de las geometrías reparadas."""

    secciones: dict[str, BaseGeometry]
    reparadas: tuple[str, ...] = ()


def cargar_geojson(
    archivo: str | Path,
    *,
    campo: str = "CUSEC",
    reparar_invalidas: bool = False,
    municipio: str | None = None,
) -> Capa:
    """Lee una colección de Polygon o MultiPolygon en longitud y latitud.

    Toma el código censal de diez dígitos de ``properties[campo]`` y proyecta
    las geometrías a EPSG:6933 para medir sus superficies en metros cuadrados.
    Con ``municipio``, selecciona las filas SECCIONADO del CUMUN indicado.
    """
    if municipio is not None and (
        not isinstance(municipio, str) or not re.fullmatch(r"[0-9]{5}", municipio)
    ):
        raise ValueError(
            f"El código de municipio debe ser un texto de cinco dígitos. Se recibió {municipio!r}."
        )

    ruta = Path(archivo)
    try:
        documento = json.loads(ruta.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as error:
        raise ValueError(
            f"{ruta}: JSON inválido en la línea {error.lineno}, columna {error.colno}."
        ) from error
    except UnicodeDecodeError as error:
        raise ValueError(f"{ruta}: el GeoJSON debe estar codificado en UTF-8.") from error
    except (ValueError, RecursionError) as error:
        raise ValueError(f"{ruta}: no se pudo interpretar el contenido JSON.") from error

    if not isinstance(documento, dict) or documento.get("type") != "FeatureCollection":
        raise ValueError(f"{ruta}: se esperaba una colección GeoJSON FeatureCollection.")
    _validar_crs(documento, str(ruta))
    features = documento.get("features")
    if not isinstance(features, list):
        raise ValueError(f"{ruta}: se esperaba una lista en features.")
    _validar_descarga_completa(documento, len(features), ruta)
    if not features and municipio is None:
        raise ValueError(f"{ruta}: la colección debe contener al menos una sección.")

    secciones: dict[str, BaseGeometry] = {}
    reparadas: list[str] = []
    for numero, feature in enumerate(features, start=1):
        ubicacion = f"{ruta}, elemento {numero}"
        if not isinstance(feature, dict) or feature.get("type") != "Feature":
            raise ValueError(f"{ubicacion}: se esperaba un objeto Feature.")
        if municipio is not None:
            propiedades = feature.get("properties")
            if not isinstance(propiedades, dict) or "CUMUN" not in propiedades:
                raise ValueError(f"{ubicacion}: falta CUMUN para seleccionar el municipio.")
            if propiedades["CUMUN"] != municipio:
                continue
            tipo = propiedades.get("TIPO")
            if tipo == "DISTRITO":
                continue
            if tipo != "SECCIONADO":
                raise ValueError(
                    f"{ubicacion}: TIPO debe ser SECCIONADO o DISTRITO para {municipio}. "
                    f"Se recibió {tipo!r}."
                )

        identificador = _leer_identificador(feature, campo, ubicacion)
        contexto = f"{ubicacion}, sección {identificador!r}"
        if identificador in secciones:
            raise ValueError(f"{contexto}: identificador duplicado en {campo}.")
        _validar_crs(feature, contexto)
        geometria, reparada = _leer_geometria(feature.get("geometry"), contexto, reparar_invalidas)
        secciones[identificador] = geometria
        if reparada:
            reparadas.append(identificador)

    if municipio is not None and not secciones:
        raise ValueError(f"{ruta}: el municipio {municipio} no contiene secciones en esta capa.")

    return Capa(secciones, tuple(reparadas))


def _validar_descarga_completa(documento: dict[str, Any], cantidad: int, ruta: Path) -> None:
    enlaces = documento.get("links")
    hay_otra_pagina = isinstance(enlaces, list) and any(
        isinstance(enlace, dict)
        and enlace.get("rel") in ("next", "prev")
        and isinstance(enlace.get("href"), str)
        and enlace["href"].strip()
        for enlace in enlaces
    )
    coincidencias = documento.get("numberMatched")
    devueltas = documento.get("numberReturned", cantidad)
    faltan_objetos = (
        type(coincidencias) is int
        and type(devueltas) is int
        and devueltas == cantidad < coincidencias
    )
    if hay_otra_pagina or faltan_objetos:
        raise ValueError(
            f"{ruta}: la descarga contiene solo una página de la capa. "
            "Reúne todas las páginas en un único GeoJSON o descarga la capa completa."
        )


def _leer_identificador(feature: dict[str, Any], campo: str, ubicacion: str) -> str:
    propiedades = feature.get("properties")
    if not isinstance(propiedades, dict) or campo not in propiedades:
        raise ValueError(f"{ubicacion}: falta el identificador {campo!r} en properties.")
    valor = propiedades[campo]
    if not isinstance(valor, str) or not valor.strip():
        raise ValueError(f"{ubicacion}: {campo} debe ser un texto no vacío, recibido {valor!r}.")
    if not re.fullmatch(r"[0-9]{10}", valor):
        raise ValueError(f"{ubicacion}: {campo} {valor!r} debe tener exactamente 10 dígitos.")
    return valor


def _validar_crs(objeto: dict[str, Any], contexto: str) -> None:
    if "crs" not in objeto:
        return

    crs = objeto["crs"]
    propiedades = crs.get("properties") if isinstance(crs, dict) else None
    if not isinstance(propiedades, dict) or crs.get("type") != "name":
        raise ValueError(f"{contexto}: se esperaba un CRS geográfico WGS 84 o CRS84.")

    nombre = propiedades.get("name")
    if not isinstance(nombre, str) or not nombre.strip():
        raise ValueError(f"{contexto}: falta el nombre del CRS geográfico.")
    nombre = nombre.strip()
    try:
        declarado = CRS.from_user_input(_ALIAS_CRS.get(nombre.upper(), nombre))
    except CRSError as error:
        raise ValueError(f"{contexto}: CRS desconocido {nombre!r}.") from error
    if not declarado.equals(_CRS_ENTRADA, ignore_axis_order=True):
        raise ValueError(f"{contexto}: CRS {nombre!r} incompatible, se requiere WGS 84 o CRS84.")


def _leer_geometria(
    objeto: Any, contexto: str, reparar_invalidas: bool
) -> tuple[BaseGeometry, bool]:
    if not isinstance(objeto, dict) or objeto.get("type") not in ("Polygon", "MultiPolygon"):
        raise ValueError(f"{contexto}: la geometría debe ser Polygon o MultiPolygon.")
    _validar_crs(objeto, contexto)
    coordenadas = objeto.get("coordinates")
    try:
        if objeto["type"] == "Polygon":
            geometria = _leer_poligono(coordenadas, contexto)
        else:
            if not isinstance(coordenadas, list) or not coordenadas:
                raise ValueError(f"{contexto}: MultiPolygon debe contener al menos un polígono.")
            geometria = MultiPolygon([_leer_poligono(poligono, contexto) for poligono in coordenadas])

        geometria, reparada = _validar_geometria(geometria, contexto, reparar_invalidas)
        proyectada = transform(
            geometria, partial(_PROYECCION.transform, errcheck=True), interleaved=False
        )
        proyectada, reparada_en_proyeccion = _validar_geometria(
            proyectada, contexto, reparar_invalidas
        )
    except (GEOSException, ProjError) as error:
        raise ValueError(f"{contexto}: no se pudo procesar ni proyectar la geometría.") from error

    if not math.isfinite(proyectada.area) or proyectada.area <= 0:
        raise ValueError(f"{contexto}: la geometría proyectada no tiene un área positiva finita.")
    return proyectada, reparada or reparada_en_proyeccion


def _leer_poligono(coordenadas: Any, contexto: str) -> Polygon:
    if not isinstance(coordenadas, list) or not coordenadas:
        raise ValueError(f"{contexto}: Polygon debe contener al menos un anillo.")

    anillos: list[list[tuple[float, float]]] = []
    for numero, anillo in enumerate(coordenadas, start=1):
        ubicacion = f"{contexto}, anillo {numero}"
        if not isinstance(anillo, list) or len(anillo) < 4:
            raise ValueError(f"{ubicacion}: un anillo debe tener al menos cuatro posiciones.")
        posiciones = [_leer_posicion(posicion, ubicacion) for posicion in anillo]
        if anillo[0] != anillo[-1]:
            raise ValueError(f"{ubicacion}: la primera y la última posición deben coincidir.")
        anillos.append(posiciones)

    return Polygon(anillos[0], anillos[1:])


def _leer_posicion(posicion: Any, contexto: str) -> tuple[float, float]:
    if not isinstance(posicion, list) or len(posicion) not in (2, 3):
        raise ValueError(f"{contexto}: se esperaba longitud, latitud y una altitud opcional.")
    if not all(_es_coordenada_finita(valor) for valor in posicion):
        raise ValueError(f"{contexto}: cada coordenada debe ser un número finito.")
    longitud, latitud = posicion[:2]
    if not -180 <= longitud <= 180 or not -90 <= latitud <= 90:
        raise ValueError(f"{contexto}: longitud o latitud fuera de rango.")
    return float(longitud), float(latitud)


def _es_coordenada_finita(valor: Any) -> bool:
    if type(valor) not in (int, float):
        return False
    try:
        return math.isfinite(valor)
    except OverflowError:
        return False


def _validar_geometria(
    geometria: BaseGeometry, contexto: str, reparar_invalidas: bool
) -> tuple[BaseGeometry, bool]:
    if not geometria.is_empty and geometria.is_valid:
        return geometria, False
    if not reparar_invalidas:
        raise ValueError(f"{contexto}: geometría poligonal inválida.")

    poligonos = list(_partes_poligonales(make_valid(geometria)))
    if not poligonos:
        raise ValueError(f"{contexto}: la reparación no conservó ninguna superficie poligonal.")
    reparada = union_all(poligonos)
    if not isinstance(reparada, (Polygon, MultiPolygon)) or reparada.is_empty or not reparada.is_valid:
        raise ValueError(f"{contexto}: la reparación no produjo una geometría poligonal válida.")
    return reparada, True


def _partes_poligonales(geometria: BaseGeometry) -> Iterator[Polygon]:
    if isinstance(geometria, Polygon) and not geometria.is_empty:
        yield geometria
    elif isinstance(geometria, (GeometryCollection, MultiPolygon)):
        for parte in geometria.geoms:
            yield from _partes_poligonales(parte)
