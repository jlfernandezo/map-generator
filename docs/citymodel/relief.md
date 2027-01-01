# Cuándo cortar la base artificial

Desde 454b2f0 cambia el [manifiesto opcional de terreno](volume.md). Se exige declarar `terrain.artificial_base: true` y aportar `terrain.base_reference` con la referencia documental del modelo. Es una declaración de confianza y el programa no descarga ni verifica el texto. Si falta, el datum no coincide, la muestra es insuficiente o el plano no queda entre la base y la cubierta, se mantiene el LoD2 sin corte. El modelo de terreno no corrige el techo.

Se registran P10, P90, mínimo de cubierta y espesor propuesto. El [protocolo previo](acceptance.md) ensayó dos motivos adicionales de abstención. Si P90 alcanza la cota mínima de cubierta o P90 menos P10 alcanza el espesor, se informa `terrain_warning`. Con `terrain.strict_relief: true` se rechaza además el corte. Esta opción experimental queda apagada por la pérdida de cobertura y precisión. En los cuatro conjuntos con fuente documentada, el modo ordinario produjo el mismo GLB byte a byte que 454b2f0.

## Diagnóstico de las seis discrepancias

Cotas absolutas en metros LN02 (EPSG:5728), XY LV95 (EPSG:2056). Se comparan el anillo exterior de 5 m del DTM 2019 de 0,5 m y los retornos clase 2 de la planta ampliada 5 m en 2024. «Mín» es el vértice de cubierta más bajo, que puede pertenecer a un tramo lateral. El P99 clase 6 se mide 35 cm hacia dentro de la planta. Los identificadores OSM solo permiten localizar controles.

| OSM | Base | P10 láser suelo | P10–P90 DTM | Mín | Máx modelo | P99 láser techo |
|---|---:|---:|---:|---:|---:|---:|
|288152475|404,53|407,25|407,31–416,88|422,64|427,05|428,91|
|288353552|418,50|421,20|420,74–424,72|427,30|435,92|438,38|
|288353523|421,07|423,78|423,82–424,60|436,08|438,48|439,87|
|78521297|404,43|407,13|407,18–414,22|418,88|425,86|427,43|
|288353554|417,18|419,85|419,93–422,74|434,43|437,46|440,06|
|314955482|419,20|421,64|421,76–425,77|430,67|430,67|444,10|

En los cinco primeros, el P10 difiere como máximo 0,46 m y el techo láser excede el máximo del modelo entre 1,39 y 2,60 m. Apoyar la base artificial sobre la calle compensaba parte de esa diferencia. La prueba estricta devuelve cuatro de ellos a la altura íntegra. En 288353523 hay poco desnivel y persiste la discrepancia. No hay evidencia para atribuirla a un cambio de datum ni para inferir una rampa, un sótano o una altura de alero real. El anillo puede abarcar varios niveles de calle. Las diferencias de época, clasificación y registro XY limitan la interpretación del láser. Sin puntos topográficos de control no se verificó su exactitud absoluta.

En el gimnasio reservado, 174 de 6 004 retornos interiores superan el techo en más de 5 m. Todos están a 0,35–0,99 m del borde y a 0,44–1,08 m de la escuela vecina (104474380). Con retranqueos de 0,35 / 0,50 / 1 / 2 m, P99 resulta 444,10 / 443,62 / 431,00 / 430,96 m. Es compatible con contaminación del borde, sin demostrar a qué inmueble pertenecen los puntos. Se mantuvo la referencia original de 22,46 m. La abstención reduce el error de 13,54 a 10,99 m al restaurar la base artificial. No acredita una corrección del techo.

## Comparación emparejada

Cada tripleta de MAE sigue el orden íntegro / corte ordinario / estricto. Las columnas integran celdas comunes de 1 m sobre terreno horizontal y no representan GVOL. Se conservan los rechazos con su sólido íntegro. Los recuentos de cambio de altura comparan estricto con ordinario con tolerancia de 0,001 m.

| Zona | LoD2 / candidatos | Cortes ordinario / estricto | Altura (m) | Columnas (m³) | Mejor / peor / igual |
|---|---:|---:|---|---|---|
| Zúrich inicial |16/32|16/4|2,177 / 1,252 / 1,881|280,54 / 42,89 / 231,87|4 / 8 / 4|
| Zúrich reserva |6/20|5/2|3,596 / 2,843 / 2,891|410,61 / 192,67 / 295,30|1 / 2 / 3|
| Zúrich sur |26/68|23/17|2,067 / 1,393 / 1,779|327,13 / 115,11 / 170,14|1 / 5 / 20|
| Berna |42/90|39/39|2,507 / 1,373 / 1,373|411,27 / 70,96 / 70,96|0 / 0 / 42|

De 90 edificios con control láser, 83 admitieron corte ordinario y 62 estricto. Frente al íntegro el estricto mejora 47 alturas, empeora 15 y conserva 28. Frente al ordinario mejora 6, empeora 15 y conserva 69. En columnas empeora 21 y conserva 69 frente al ordinario. Los 90 EGID son distintos, 89 tienen punto GWR dentro de la única huella esperada y uno de Berna carece de comprobación. Zúrich sur comparte campaña con las otras zonas. Berna usa otra tesela, modelo 2021, DTM 2019 y láser 2023. No se validó el corte en otro país.

## Reproducción y compatibilidad

Datos del Federal Office of Topography swisstopo ([OGD](https://www.swisstopo.admin.ch/en/terms-of-use-free-geodata-and-geoservices)), BFS GWR y © OpenStreetMap contributors. Las URL de las teselas están en los scripts. Las consultas OSM y GWR pueden cambiar. Usar un directorio local con espacio para las nubes y archivos descomprimidos. Se guardan GLB, informes y controles por inmueble en cada subdirectorio.

```sh
pip install -e '.[cityterrain]' laspy lazrs
python examples/citymodel/relief.py "$(mktemp -d)"
```

Mediana de cinco ejecuciones de `cityterrain.apply` tras una de calentamiento, en milisegundos de CPU con asociaciones precargadas y etiquetas vacías. En el orden de la tabla, 454b2f0 dio 121 / 74 / 121 / 205, ordinario 123 / 75 / 119 / 207 y estricto 74 / 63 / 105 / 211. Se incluyen lectura TIFF y corte, sin red, búsqueda ni exportación. No se midieron FPS. Godot 4.5.1 cargó los ocho GLB ordinarios y estrictos. En Zúrich, datum incompatible o base sin documentar mantuvieron el GLB íntegro byte a byte. Delft conservó su GLB sin terreno.

La integración temporal con #50 (892393f) fue limpia. #28 (430dc96) requiere conciliar photos.py y scene.py. En copia temporal se conservaron licencia y resolución de #41, se conectó sequence_tracks solo para casas y se mantuvieron las rutas de edificios especiales. Pasaron 63 pruebas con #28, 41 con #50 y 72 juntas. El GLB de Zúrich coincidió byte a byte con #41 en la prueba conjunta. Esto comprueba convivencia del contrato, sin validar inferencia fotográfica en calle.
