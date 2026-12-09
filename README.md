# Secciona

Secciona compara dos ediciones del seccionado censal español y calcula qué superficie comparten sus secciones. Genera un CSV para cruzar datos y un informe JSON para localizar divisiones, fusiones y cambios de límites.

Un código `CUSEC` puede mantenerse mientras cambia el territorio que representa. Por ejemplo, al dividirse una sección, una de las partes conserva el código original. Secciona usa los polígonos para encontrar esa relación. [Instrucciones del Padrón municipal, apartado 14.2](https://www.boe.es/buscar/act.php?id=BOE-A-2020-4784#a14)

## Instalación

Con Python 3.10 o posterior, instala la [versión publicada](https://github.com/makarra/secciona/releases/latest).

```sh
python -m pip install https://github.com/makarra/secciona/releases/download/v0.1.1/secciona_ine-0.1.1-py3-none-any.whl
```

### Ejemplo mínimo

Si has clonado o descargado el repositorio, ejecuta desde su raíz.

```sh
secciona ejemplos/origen.geojson ejemplos/destino.geojson --salida resultado
```

En este ejemplo ficticio, `0100101001` da lugar a `0100101001` y `0100101002`. El CSV contiene dos filas, cada una con el 50 % de la superficie original y el 100 % de su sección de destino. El JSON registra la relación en un grupo `uno_a_varios`.

## Comparar datos del INE

Descarga las dos ediciones desde el [servicio de cartografía censal del INE](https://www.ine.es/dyngs/DAB/index.htm?cid=1389). Usa la misma serie, fecha de referencia comparable y ámbito geográfico en ambos archivos. Si descargas un Shapefile, expórtalo en QGIS como GeoJSON en WGS 84 (EPSG:4326). Para comparar un municipio con el GeoJSON de la API Features, pasa su código `CUMUN` de cinco dígitos en `--municipio`. Secciona se queda con las filas `SECCIONADO` de ese municipio y omite sus distritos. Comprueba en cada descarga que has recogido todas las páginas si hay paginación.

La entrada es una colección GeoJSON UTF-8 con coordenadas longitud/latitud WGS 84, geometrías `Polygon` o `MultiPolygon` y códigos `CUSEC` únicos de diez dígitos como texto. Si el campo tiene otro nombre, indica `--campo`. Al importar el CSV en una hoja de cálculo, configura `origen` y `destino` como columnas de texto para conservar los ceros iniciales.

```sh
secciona secciones-2024.geojson secciones-2025.geojson --salida comparacion-2024-2025
```

La carpeta indicada en `--salida` se crea con los dos informes. Por defecto se llama `resultado`. Elige una carpeta nueva en cada ejecución.

El cálculo es local. Por defecto, una geometría inválida detiene la comparación. `--reparar-invalidas` intenta conservar sus partes poligonales y deja los códigos reparados en el informe. Para resultados que usen los datos del INE, la [guía del servicio](https://www.ine.es/geoserver/www/guias/OGC_API_Feature_Seccionado.pdf#page=3) indica la atribución «seccionado cedido por el Instituto Nacional de Estadística».

### Caso comprobado en Sevilla

Guarda las dos descargas como `sevilla-2024.geojson` y `sevilla-2025.geojson`. El filtro municipal separa Sevilla de los municipios limítrofes y excluye los distritos de ambas capas. Seccionado cedido por el Instituto Nacional de Estadística. [Descarga 2024](https://www.ine.es/geoserver/ogc/features/v1/collections/WMS_INE_SECCIONES_G01%3ASecciones_2024/items?f=application%2Fgeo%2Bjson&limit=2500&bbox=-6.12%2C37.22%2C-5.75%2C37.58) · [Descarga 2025](https://www.ine.es/geoserver/ogc/features/v1/collections/WMS_INE_SECCIONES_G01%3ASecciones_2025/items?f=application%2Fgeo%2Bjson&limit=2500&bbox=-6.12%2C37.22%2C-5.75%2C37.58)

```sh
secciona sevilla-2024.geojson sevilla-2025.geojson --municipio 41091 --salida resultado-sevilla
```

La comparación encuentra 521 secciones en 2024 y 522 en 2025. La sección de 2025 que conserva el código `4109109001` ocupa el 53,05 % de su superficie de 2024. La nueva sección `4109109072` ocupa el 46,95 %.

## Interpretar los resultados

| Archivo | Contenido |
| --- | --- |
| `correspondencias.csv` | Un registro por par que supera los umbrales, con superficie común en m² y dos porcentajes calculados sobre las áreas de origen y destino, respectivamente. |
| `cambios.json` | Parámetros de cálculo, cobertura por sección, coincidencias y grupos de secciones relacionadas. |

El programa proyecta ambas capas a EPSG:6933, una proyección de áreas equivalentes. Por defecto, una intersección entra en el CSV si mide al menos 1 m² y cubre al menos el 5 % de una de las dos secciones. Ajusta `--area-minima` y `--solape-minimo` si necesitas incluir cambios menores. Con ambos a cero, se incluyen todos los cruces con área positiva. El porcentaje de cobertura se calcula con la unión de todos los cruces, incluidos los que quedan fuera del CSV. Si dos polígonos de una misma edición se pisan, los porcentajes de las filas pueden sumar más del 100 %.

Los grupos `uno_a_varios`, `varios_a_uno` y `varios_a_varios` señalan posibles divisiones, fusiones y redistribuciones. Para un par aislado, el 99 % de solape en ambos sentidos se interpreta como límites similares, con código conservado o cambiado. Un par aislado con menor solape se marca como `cambio_limites`. `sin_correspondencia` indica que ningún cruce superó los umbrales y también puede aparecer por recortes de las capas.

Los porcentajes representan **superficie**. Para estimar población, renta o votos tras un cambio de límites hace falta comprobar su distribución dentro de cada sección. Los grupos reflejan el solape geométrico y requieren revisar la cartografía ante cambios ambiguos.

## Usar desde Python

```python
from secciona import cargar_geojson, comparar

anterior = cargar_geojson("secciones-2024.geojson")
actual = cargar_geojson("secciones-2025.geojson")

for fila in comparar(anterior, actual).correspondencias:
    print(fila.origen, fila.destino, fila.porcentaje_origen)
```

## Contribuir

Si has comparado cartografía censal de otro municipio, comparte el caso y lo que esperabas obtener. La [guía de contribución](CONTRIBUTING.md) explica cómo reproducir un problema y ejecutar las pruebas.

El código se distribuye bajo la licencia [MIT](LICENSE).
