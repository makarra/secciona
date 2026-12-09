# Contribuir a Secciona

Si usas cartografía censal en un análisis, puedes aportar un caso real, explicar una diferencia inesperada o proponer una mejora al CSV. [Incidencias del proyecto](https://github.com/makarra/secciona/issues)

## Compartir un caso

- Indica el municipio, el código `CUMUN`, la serie del INE y los años comparados.
- Enlaza las descargas originales e incluye el comando que ejecutaste.
- Añade los `CUSEC` afectados, el resultado que obtuviste y cómo comprobaste el resultado esperado.
- Si adjuntas datos de prueba, usa geometrías sintéticas o indica la fuente y el permiso de redistribución.

## Probar un cambio

Desde la raíz de tu copia del repositorio, instala el paquete en un entorno virtual y ejecuta las pruebas.

```sh
python -m pip install -e .
python -m unittest discover -s tests -v
```

Para una corrección geométrica, usa polígonos pequeños en la prueba e incluye el solape esperado. Las pruebas deben poder ejecutarse con los ejemplos del repositorio y sin descargar cartografía.
