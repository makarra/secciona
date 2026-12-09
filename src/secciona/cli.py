import argparse
import csv
import json
from dataclasses import asdict, fields
from pathlib import Path
from tempfile import TemporaryDirectory

from shapely.errors import GEOSException

from .comparacion import (
    AREA_MINIMA,
    SIMILITUD_MINIMA,
    SOLAPE_MINIMO,
    Comparacion,
    Correspondencia,
    comparar,
)
from .geojson import CRS_AREA, cargar_geojson


def _guardar(salida: Path, resultado: Comparacion, metadatos: dict) -> None:
    if salida.exists() or salida.is_symlink():
        raise ValueError(f"La carpeta de salida ya existe: {salida}")
    salida.parent.mkdir(parents=True, exist_ok=True)

    with TemporaryDirectory(dir=salida.parent) as temporal:
        informes = Path(temporal) / "informes"
        informes.mkdir()
        with (informes / "correspondencias.csv").open("w", encoding="utf-8", newline="") as csv_file:
            escritor = csv.DictWriter(csv_file, [campo.name for campo in fields(Correspondencia)])
            escritor.writeheader()
            escritor.writerows(asdict(fila) for fila in resultado.correspondencias)

        informe = {
            "metadatos": metadatos,
            "origen": [asdict(seccion) for seccion in resultado.origen],
            "destino": [asdict(seccion) for seccion in resultado.destino],
            "grupos": [asdict(grupo) for grupo in resultado.grupos],
        }
        with (informes / "cambios.json").open("w", encoding="utf-8", newline="\n") as json_file:
            json.dump(informe, json_file, ensure_ascii=False, allow_nan=False, indent=2)
            json_file.write("\n")

        informes.rename(salida)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="secciona",
        description="Compara secciones censales de dos GeoJSON por superficie común.",
    )
    parser.add_argument("origen", type=Path, help="GeoJSON de la edición de origen")
    parser.add_argument("destino", type=Path, help="GeoJSON de la edición de destino")
    parser.add_argument("--salida", type=Path, default=Path("resultado"), help="carpeta nueva para los informes (resultado)")
    parser.add_argument("--campo", default="CUSEC", help="nombre del campo con el código de diez dígitos (CUSEC)")
    parser.add_argument("--municipio", help="código CUMUN de cinco dígitos para filtrar GeoJSON del INE")
    parser.add_argument("--solape-minimo", type=float, default=SOLAPE_MINIMO, help="porcentaje mínimo de al menos una sección (5)")
    parser.add_argument("--area-minima", type=float, default=AREA_MINIMA, help="superficie mínima de la intersección en m² (1)")
    parser.add_argument("--reparar-invalidas", action="store_true", help="intenta reparar geometrías y registra los códigos")
    args = parser.parse_args(argv)

    try:
        origen = cargar_geojson(
            args.origen, campo=args.campo, municipio=args.municipio, reparar_invalidas=args.reparar_invalidas
        )
        destino = cargar_geojson(
            args.destino, campo=args.campo, municipio=args.municipio, reparar_invalidas=args.reparar_invalidas
        )
        resultado = comparar(
            origen, destino, solape_minimo=args.solape_minimo, area_minima=args.area_minima
        )
        _guardar(args.salida, resultado, {
            "crs_area": CRS_AREA,
            "campo": args.campo,
            "municipio": args.municipio,
            "solape_minimo_pct": args.solape_minimo,
            "area_minima_m2": args.area_minima,
            "similitud_minima_pct": SIMILITUD_MINIMA,
            "geometrias_reparadas": {
                "origen": origen.reparadas,
                "destino": destino.reparadas,
            },
        })
    except (ValueError, OSError, GEOSException) as error:
        parser.exit(2, f"secciona: {error}\n")

    print(f"{len(resultado.origen)} secciones de origen, {len(resultado.destino)} de destino")
    print(f"{len(resultado.correspondencias)} correspondencias. Informes guardados.")
    return 0
