# Control externo de la base y costo del corte

## Múnich, Alemania

Se congeló el método de [Zúrich y Berna](relief.md). Sin ajustar percentiles ni cubiertas, se contrastó la base de cada sólido con el P10 del terreno en su anillo exterior de 5 m. Se usaron [LoD2-BY](https://www.ldbv.bayern.de/produkte/liegenschaftsinformationen/gebaeudemodell.html) y [DGM1](https://www.ldbv.bayern.de/produkte/landschaftsinformationen/gelaende.html) de Bayerische Vermessungsverwaltung, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), y © OpenStreetMap contributors para la escena. Las URL de los archivos están en [base_check.py](../../examples/citymodel/base_check.py).

El identificador AdV de CityGML se interpreta como ETRS89 UTM 32N (EPSG:25832) más DHHN2016 (EPSG:7837), en metros. Antes se perdía la componente vertical al leer la geometría y el lector de terreno desconocía el identificador. Ahora comparten la traducción y se rechaza un datum vertical diferente. El GeoTIFF de 1 m confirma XY. Su datum vertical procede de la ficha del proveedor. Aunque el DGM1 es un producto separado, no se comprobó que sus mediciones sean independientes de las empleadas para modelar LoD2.

Se estudió el cuadrado local de 960 m centrado en E 691500, N 5334500. De 5 499 objetos, 3 680 quedaron fuera o cortados por el límite y 47 se rechazaron por geometría o altura. Los 1 772 sólidos restantes tenían terreno completo. En metros, P10 / mediana / P90 de la diferencia terreno menos base fueron −0,177 / −0,031 / +0,121. La diferencia absoluta media fue 0,114 m. En 634 casos la diferencia era positiva. Ese signo por sí solo no prueba que haya una base artificial. La documentación consultada tampoco la acredita.

**Cero cortes.** No se generó declaración de base artificial. Esto comprueba la abstención fuera de Suiza. Sigue pendiente una validación positiva con una fuente que documente la extensión bajo rasante y una campaña independiente. No se cambió la referencia láser del gimnasio ni se usó GVOL.

En la prueba CLI centrada en Marienplatz, radio 85 m, se asociaron 5 de 64 edificios OSM (23 sólidos candidatos, IoU mediana 0,8852). La identidad es solo espacial. El resto conservó la generación habitual. Con terreno sin declaración se informó `unconfirmed_artificial_base`. El GLB fue idéntico al LoD2 íntegro, 47 573 triángulos en escena, 570 importados. SHA-256 de esta ejecución.

- CityGML `232c75a398ec7ee81736aeb72f7eda374f88b9431f8c35cdbee18a51ff029e87`
- DGM1 `ddfed9fdbe2e69e8f8143acb7f5a483f49e07b381b9f6fe4b9d52a40e02f381c`
- GLB `fb7815df8cc0a0fd94a3d39f566cf30b4595854af913ca7a2d89e990076fa951`

## Escala en Berna

Se amplió la extracción en la tesela suiza 2600-1199. De 770 sólidos con identificador único se tomaron prefijos en orden de archivo. Es una prueba de carga de `cityterrain.apply` con geometrías reales y etiquetas vacías, sin buscar correspondencias OSM. Incluye lectura del GeoTIFF. Excluye descarga, análisis XML, exportación y render. Se alternó el orden de ejecución, con un calentamiento y mediana de cinco medidas de CPU por variante. Se comparó cada matriz de triángulos exactamente contra 454b2f0.

| Sólidos | Cortados | Triángulos iniciales / finales | Anterior (ms) | Actual (ms) | Diferencia |
|---:|---:|---:|---:|---:|---:|
|50|44|6 164 / 7 424|253,1|256,4|+1,3 %|
|200|178|25 164 / 31 270|871,1|887,4|+1,9 %|
|500|462|65 182 / 81 536|2 222,5|2 315,4|+4,2 %|

Los 500 quedan bajo el límite de 100 000 triángulos importados. Las matrices coinciden en todos los lotes. El sobrecosto crece hasta 93 ms. Los 2,3 ms de la muestra pequeña no son una cota general. No se midieron FPS.

## Integración temporal

- #50 (315cc35) combina sin conflicto textual. Se protegen las partes que siguen separadas. Cuando se consolidan en un padre, el LoD2 aceptado se emite antes que la estimación. En `examples/massing/check_lod2.py` el mismo edificio alcanza 7 m con OSM, 6,4 m con observaciones y 6 m con CityJSON, que conserva también el escalón de 3 m. Se emite una vez.
- #28 (7c3c314) aún requiere conciliar photos.py y scene.py. Se probó en copia temporal con frontyards.py de #28, selección SD y licencia de #41, seguimiento de casas opcional, estimación residencial antes de la de partes y LoD2 al final de la selección. En Zúrich, `examples/casas_registro.py` admitió 3 de 16 asociaciones, rechazó 11 por uso y 2 por unidades. El manifiesto filtrado generó los tres sólidos y tres cortes.
- Pasaron 94 pruebas combinadas de ciudad, fotos, casas y volúmenes. El GLB estricto completo de Zúrich fue idéntico al anterior. Godot 4.5.1 con proyecto mínimo y [check.gd](../../examples/citymodel/check.gd) cargó los seis GLB de Múnich, Zúrich completo y residencial, y las tres variantes escalonadas. No se modificaron las ramas de origen.

## Reproducción

Ejecutar en la raíz. Los archivos públicos pueden actualizarse. Para escala, reutilizar el directorio `bern` generado por [relief.py](../../examples/citymodel/relief.py). El módulo de comparación debe proceder del commit indicado porque se ejecuta como código Python.

```sh
pip install -e '.[cityterrain]' laspy lazrs
work=$(mktemp -d)
python examples/citymodel/base_check.py "$work/de" --scene
python examples/citymodel/relief.py "$work/ch"
git show 454b2f0:mapgen/cityterrain.py > "$work/previous.py"
python examples/citymodel/scale.py "$work/ch/bern" "$work/previous.py"
```
