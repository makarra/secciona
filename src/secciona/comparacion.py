from collections import defaultdict
from dataclasses import dataclass
from math import isfinite

from shapely import STRtree, union_all
from shapely.geometry.base import BaseGeometry

from .geojson import Capa

SOLAPE_MINIMO = 5.0
AREA_MINIMA = 1.0
SIMILITUD_MINIMA = 99.0


@dataclass(frozen=True)
class Correspondencia:
    origen: str
    destino: str
    area_interseccion_m2: float
    porcentaje_origen: float
    porcentaje_destino: float


@dataclass(frozen=True)
class Seccion:
    codigo: str
    area_m2: float
    cobertura_pct: float
    correspondencias: tuple[str, ...]


@dataclass(frozen=True)
class Grupo:
    origen: tuple[str, ...]
    destino: tuple[str, ...]
    tipo: str


@dataclass(frozen=True)
class Comparacion:
    correspondencias: tuple[Correspondencia, ...]
    origen: tuple[Seccion, ...]
    destino: tuple[Seccion, ...]
    grupos: tuple[Grupo, ...]


def _resumir_capa(
    secciones: dict[str, BaseGeometry],
    intersecciones: dict[str, list[BaseGeometry]],
    vinculadas: dict[str, list[str]],
):
    for codigo, geometria in sorted(secciones.items()):
        partes = intersecciones[codigo]
        area_cubierta = union_all(partes).area if partes else 0.0
        yield Seccion(
            codigo,
            geometria.area,
            min(100.0, 100 * area_cubierta / geometria.area),
            tuple(sorted(vinculadas[codigo])),
        )


def _agrupar(
    codigos_origen: dict[str, BaseGeometry],
    codigos_destino: dict[str, BaseGeometry],
    enlaces: dict[tuple[str, str], Correspondencia],
):
    # Cada nodo incluye su lado para distinguir códigos que se repiten entre años.
    vecinos = {(0, codigo): [] for codigo in sorted(codigos_origen)}
    vecinos.update({(1, codigo): [] for codigo in sorted(codigos_destino)})
    for origen, destino in enlaces:
        vecinos[0, origen].append((1, destino))
        vecinos[1, destino].append((0, origen))

    vistos = set()
    for inicio in vecinos:
        if inicio in vistos:
            continue
        vistos.add(inicio)
        pendientes = [inicio]
        lados = [[], []]
        while pendientes:
            nodo = pendientes.pop()
            lado, codigo = nodo
            lados[lado].append(codigo)
            for vecino in vecinos[nodo]:
                if vecino not in vistos:
                    vistos.add(vecino)
                    pendientes.append(vecino)

        origen, destino = (tuple(sorted(codigos)) for codigos in lados)
        if not origen or not destino:
            tipo = "sin_correspondencia"
        elif len(origen) == len(destino) == 1:
            enlace = enlaces[origen[0], destino[0]]
            if min(enlace.porcentaje_origen, enlace.porcentaje_destino) < SIMILITUD_MINIMA:
                tipo = "cambio_limites"
            else:
                tipo = "limites_similares" if origen == destino else "cambio_codigo"
        elif len(origen) == 1:
            tipo = "uno_a_varios"
        elif len(destino) == 1:
            tipo = "varios_a_uno"
        else:
            tipo = "varios_a_varios"
        yield Grupo(origen, destino, tipo)


def comparar(
    origen: Capa,
    destino: Capa,
    *,
    solape_minimo: float = SOLAPE_MINIMO,
    area_minima: float = AREA_MINIMA,
) -> Comparacion:
    """Compara capas en EPSG:6933, tal como las entrega cargar_geojson."""
    if not isfinite(solape_minimo) or not 0 <= solape_minimo <= 100:
        raise ValueError("El solape mínimo debe estar entre 0 y 100.")
    if not isfinite(area_minima) or area_minima < 0:
        raise ValueError("El área mínima debe ser un número finito no negativo.")

    codigos_destino = sorted(destino.secciones)
    geometrias_destino = [destino.secciones[codigo] for codigo in codigos_destino]
    indice = STRtree(geometrias_destino)
    intersecciones_origen: dict[str, list[BaseGeometry]] = defaultdict(list)
    intersecciones_destino: dict[str, list[BaseGeometry]] = defaultdict(list)
    vinculadas_origen: dict[str, list[str]] = defaultdict(list)
    vinculadas_destino: dict[str, list[str]] = defaultdict(list)
    enlaces: dict[tuple[str, str], Correspondencia] = {}

    for codigo_origen, geometria in sorted(origen.secciones.items()):
        for posicion in sorted(indice.query(geometria, predicate="intersects")):
            otra = geometrias_destino[posicion]
            interseccion = geometria.intersection(otra)
            area = interseccion.area
            if area <= 0:
                continue
            codigo_destino = codigos_destino[posicion]
            intersecciones_origen[codigo_origen].append(interseccion)
            intersecciones_destino[codigo_destino].append(interseccion)
            pct_origen = min(100.0, 100 * area / geometria.area)
            pct_destino = min(100.0, 100 * area / otra.area)
            if area < area_minima or max(pct_origen, pct_destino) < solape_minimo:
                continue
            enlaces[codigo_origen, codigo_destino] = Correspondencia(
                codigo_origen, codigo_destino, area, pct_origen, pct_destino
            )
            vinculadas_origen[codigo_origen].append(codigo_destino)
            vinculadas_destino[codigo_destino].append(codigo_origen)

    return Comparacion(
        tuple(enlaces.values()),
        tuple(_resumir_capa(origen.secciones, intersecciones_origen, vinculadas_origen)),
        tuple(_resumir_capa(destino.secciones, intersecciones_destino, vinculadas_destino)),
        tuple(_agrupar(origen.secciones, destino.secciones, enlaces)),
    )
