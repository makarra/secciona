import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from secciona import cargar_geojson, comparar


PRIMERA = "4109101001"
SEGUNDA = "4109101002"
TERCERA = "4109101003"


def rectangulo(codigo, oeste, este):
    sur, norte = 37.30, 37.31
    anillo = [[oeste, sur], [este, sur], [este, norte], [oeste, norte], [oeste, sur]]
    return {
        "type": "Feature",
        "properties": {"CUSEC": codigo},
        "geometry": {"type": "Polygon", "coordinates": [anillo]},
    }


class TestSecciona(unittest.TestCase):
    def setUp(self):
        temporal = tempfile.TemporaryDirectory()
        self.addCleanup(temporal.cleanup)
        self.directorio = Path(temporal.name)

    def cargar(self, nombre, *features, crs=None, municipio=None, **metadatos):
        documento = {"type": "FeatureCollection", "features": features, **metadatos}
        if crs is not None:
            documento["crs"] = {"type": "name", "properties": {"name": crs}}
        ruta = self.directorio / f"{nombre}.geojson"
        ruta.write_text(json.dumps(documento), encoding="utf-8")
        return cargar_geojson(ruta, municipio=municipio)

    def test_detecta_division_aunque_una_parte_conserve_el_codigo(self):
        origen = self.cargar("origen", rectangulo(PRIMERA, -6.00, -5.98))
        destino = self.cargar(
            "destino",
            rectangulo(SEGUNDA, -5.99, -5.98),
            rectangulo(PRIMERA, -6.00, -5.99),
        )

        resultado = comparar(origen, destino)

        self.assertEqual(len(resultado.grupos), 1)
        grupo = resultado.grupos[0]
        self.assertEqual(grupo.tipo, "uno_a_varios")
        self.assertEqual(grupo.origen, (PRIMERA,))
        self.assertEqual(grupo.destino, (PRIMERA, SEGUNDA))
        self.assertAlmostEqual(resultado.origen[0].cobertura_pct, 100.0)
        self.assertEqual(resultado.origen[0].correspondencias, grupo.destino)
        self.assertEqual(
            [(fila.origen, fila.destino) for fila in resultado.correspondencias],
            [(PRIMERA, PRIMERA), (PRIMERA, SEGUNDA)],
        )
        for fila in resultado.correspondencias:
            with self.subTest(destino=fila.destino):
                self.assertAlmostEqual(fila.porcentaje_origen, 50.0)
                self.assertAlmostEqual(fila.porcentaje_destino, 100.0)
                self.assertAlmostEqual(
                    fila.area_interseccion_m2 / resultado.origen[0].area_m2, 0.5
                )

    def test_contacto_por_borde_no_cuenta_como_interseccion(self):
        origen = self.cargar("origen", rectangulo(PRIMERA, -6.00, -5.99))
        destino = self.cargar("destino", rectangulo(SEGUNDA, -5.99, -5.98))

        resultado = comparar(origen, destino, solape_minimo=0, area_minima=0)

        self.assertEqual(resultado.correspondencias, ())
        self.assertCountEqual(
            [(grupo.origen, grupo.destino, grupo.tipo) for grupo in resultado.grupos],
            [((PRIMERA,), (), "sin_correspondencia"), ((), (SEGUNDA,), "sin_correspondencia")],
        )
        self.assertEqual(resultado.origen[0].cobertura_pct, 0)
        self.assertEqual(resultado.destino[0].cobertura_pct, 0)

    def test_cobertura_no_cuenta_dos_veces_la_misma_superficie(self):
        origen = self.cargar("origen", rectangulo(PRIMERA, -6.00, -5.90))
        destino = self.cargar(
            "destino",
            rectangulo(SEGUNDA, -6.00, -5.94),
            rectangulo(TERCERA, -5.98, -5.92),
        )

        resultado = comparar(origen, destino)

        self.assertEqual(len(resultado.correspondencias), 2)
        self.assertAlmostEqual(resultado.origen[0].cobertura_pct, 80.0)
        self.assertAlmostEqual(
            sum(fila.porcentaje_origen for fila in resultado.correspondencias), 120.0
        )
        for seccion in resultado.destino:
            self.assertAlmostEqual(seccion.cobertura_pct, 100.0)

    def test_umbrales_filtran_correspondencias_y_preservan_cobertura(self):
        origen = self.cargar("origen", rectangulo(PRIMERA, -6.000, -5.900))
        destino = self.cargar("destino", rectangulo(SEGUNDA, -5.901, -5.801))
        for umbrales in ({"solape_minimo": 5}, {"solape_minimo": 0, "area_minima": 200_000}):
            with self.subTest(umbrales=umbrales):
                resultado = comparar(origen, destino, **umbrales)
                self.assertEqual(resultado.correspondencias, ())
                self.assertEqual(resultado.origen[0].correspondencias, ())
                self.assertAlmostEqual(resultado.origen[0].cobertura_pct, 1.0)
                self.assertAlmostEqual(resultado.destino[0].cobertura_pct, 1.0)

    def test_rechaza_cusec_duplicado(self):
        with self.assertRaisesRegex(ValueError, "duplicado"):
            self.cargar(
                "duplicado",
                rectangulo(PRIMERA, -6.00, -5.99),
                rectangulo(PRIMERA, -5.99, -5.98),
            )

    def test_rechaza_geojson_con_crs_proyectado(self):
        with self.assertRaisesRegex(ValueError, "incompatible"):
            self.cargar("proyectado", rectangulo(PRIMERA, -6.00, -5.99), crs="EPSG:25830")

    def test_selecciona_el_municipio_antes_de_validar_los_poligonos(self):
        codigo = "0801901001"
        seccion = rectangulo(codigo, 2.10, 2.11)
        seccion["properties"].update(CUMUN="08019", TIPO="SECCIONADO")
        distrito = {"type": "Feature", "properties": {"CUMUN": "08019", "TIPO": "DISTRITO"}}
        vecino = {"type": "Feature", "properties": {"CUMUN": "08904"}}

        capa = self.cargar("mixta", distrito, seccion, vecino, municipio="08019")

        self.assertEqual(list(capa.secciones), [codigo])

    def test_informa_cuando_no_quedan_secciones_del_municipio(self):
        distrito = {"type": "Feature", "properties": {"CUMUN": "41091", "TIPO": "DISTRITO"}}
        with self.assertRaisesRegex(ValueError, "41091 no contiene secciones"):
            self.cargar("solo_distritos", distrito, municipio="41091")

    def test_rechaza_codigos_municipales_invalidos(self):
        for codigo in ("4109", "410910", "٤١٠٩١", "41091 ", 41091):
            with self.subTest(codigo=codigo):
                with self.assertRaisesRegex(ValueError, "texto de cinco dígitos"):
                    self.cargar("municipio_invalido", municipio=codigo)

    def test_informa_de_tipo_invalido_en_el_municipio_seleccionado(self):
        for tipo in ({}, {"TIPO": "PROVINCIA"}):
            with self.subTest(tipo=tipo):
                feature = {"type": "Feature", "properties": {"CUMUN": "41091", **tipo}}
                with self.assertRaisesRegex(ValueError, "TIPO debe ser SECCIONADO o DISTRITO"):
                    self.cargar("tipo_invalido", feature, municipio="41091")

    def test_rechaza_descarga_con_enlace_a_otra_pagina(self):
        for relacion in ("next", "prev"):
            with self.subTest(relacion=relacion):
                enlaces = [{"rel": relacion, "href": "?startIndex=5"}]
                with self.assertRaisesRegex(ValueError, "Reúne todas las páginas"):
                    self.cargar("pagina_enlazada", rectangulo(PRIMERA, -6.00, -5.99), links=enlaces)

    def test_rechaza_descarga_con_menos_objetos_que_las_coincidencias(self):
        for metadatos in (
            {"numberMatched": 999, "numberReturned": 1},
            {"numberMatched": 999},
        ):
            with self.subTest(metadatos=metadatos):
                with self.assertRaisesRegex(ValueError, "solo una página"):
                    self.cargar("coincidencias", rectangulo(PRIMERA, -6.00, -5.99), **metadatos)

    def test_acepta_geojson_completo_o_sin_metadatos_inequivocos(self):
        for metadatos in (
            {},
            {"numberMatched": 1, "numberReturned": 1},
            {"numberMatched": "unknown", "numberReturned": 1},
            {"numberMatched": "999", "numberReturned": 1},
            {"numberMatched": 999.0, "numberReturned": 1},
            {"numberMatched": 999, "numberReturned": True},
            {"numberMatched": 999, "numberReturned": 5},
            {"links": [None, {"rel": "next"}, {"rel": "self", "href": "."}]},
        ):
            with self.subTest(metadatos=metadatos):
                capa = self.cargar("completa", rectangulo(PRIMERA, -6.00, -5.99), **metadatos)
                self.assertEqual(list(capa.secciones), [PRIMERA])

    def test_cli_escribe_informes_con_consola_windows(self):
        ejemplos = Path(__file__).resolve().parents[1] / "ejemplos"
        salida = self.directorio / "resultado"
        proceso = subprocess.run(
            [
                sys.executable, "-m", "secciona",
                str(ejemplos / "origen.geojson"), str(ejemplos / "destino.geojson"),
                "--salida", str(salida),
            ],
            env={**os.environ, "PYTHONIOENCODING": "cp1252"},
            capture_output=True,
            text=True,
            encoding="cp1252",
        )
        self.assertEqual(proceso.returncode, 0, proceso.stderr)
        self.assertIn("2 correspondencias", proceso.stdout)
        self.assertTrue((salida / "correspondencias.csv").is_file())
        self.assertTrue((salida / "cambios.json").is_file())


if __name__ == "__main__":
    unittest.main()
