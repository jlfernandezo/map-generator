# Bencineras · reconstrucción por inmueble

**El modo predeterminado es `--fuel-mode evidence`.** Conserva los surtidores con nodo cartografiado. No convierte soportes en surtidores, no completa filas y omite las plazas, vehículos de repostaje, soportes hipotéticos, luminarias y rótulos de marca de respaldo. Cuando falta evidencia, `pump_count` es nulo y `pump_abstained` es verdadero. Una cubierta puede quedar sin pilares. Las medidas de equipos, materiales, puertas y la explanada siguen siendo aproximaciones visuales. El modo opcional `--fuel-mode illustrative` permite completar un entorno para simulación. El JSON registra el modo por cubierta.

**Las primeras cuatro comparativas muestran el modo ilustrativo. Estrasburgo muestra el modo de evidencia.** Salvo la comparación de Estrasburgo, cada par peatonal muestra el [estado anterior del PR](https://github.com/jlfernandezo/map-generator/commit/9e15c79a55000669cb64d73993405bcb23808286) y la nueva exportación. Se reutilizan el extracto OSM, el terreno Terrarium, la cámara y la resolución en ambos lados. Cambian el motor y las observaciones que admite cada versión. Los vehículos y las personas ilustran la escala. Cada escena cubre 190 × 190 m.

En las vistas aéreas, el primer panel proyecta los datos OSM sobre el suelo usando la misma cámara. Verde indica cubiertas, ocre el recinto, gris los vecinos y ejes de calles, azul un punto de tienda y rojo surtidores. La diferencia de altura desplaza el techo en perspectiva. **En las cuatro primeras escenas, dos estaciones tienen una fotografía del inmueble calibrada, una cuenta con mediciones publicadas y una solo con cartografía local.** La quinta escena incorpora observaciones automáticas desde varias cámaras. No se dispone de fotos aéreas.

## Copec · San Pablo con Manuel Rodríguez, Santiago

[Estación](https://www.openstreetmap.org/node/9587694423) y [cubierta](https://www.openstreetmap.org/way/447523621) de 220,6 m². Los tres ramales proceden de OSM. La [tienda Pronto](https://prontocopec.cl/tiendas/pronto-san-pablo/) coincide con [el punto de tienda](https://www.openstreetmap.org/node/12825024918). Se estima su planta a partir de ese punto y del espacio disponible. El tótem se ancla en la única isleta ajardinada compatible con la observación. Su tamaño y las posiciones de los dos surtidores son estimaciones. La foto permite ubicar las cabezas de dos pilares y medir las bandas centrales. Faltan el retranqueo exacto, el semáforo delantero y la pared ciega del [vecino](https://www.openstreetmap.org/way/448180868). Las alturas del fondo difieren mucho.

[Fotografía de Carlos yo, 2023](https://commons.wikimedia.org/wiki/File:Copec_San_Pablo_con_Manuel_Rodr%C3%ADguez,_Santiago_20230416.jpg) · [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) · original alojado en Wikimedia Commons.

<img alt="Copec en la esquina de San Pablo" width="560" src="https://upload.wikimedia.org/wikipedia/commons/a/a1/Copec_San_Pablo_con_Manuel_Rodr%C3%ADguez%2C_Santiago_20230416.jpg">

![Copec a pie](scl.jpg)
![Copec desde arriba](scl-air.jpg)

## Shell · Old Street, Londres

[Recinto](https://www.openstreetmap.org/way/724787115), [cubierta](https://www.openstreetmap.org/way/155366264) de 298,3 m² y [tienda](https://www.openstreetmap.org/way/724787114). La referencia **histórica** permite ajustar la banda roja bajo el amarillo, tres soportes rojos (el central parcialmente oculto) y un nivel de tienda. La [ficha de Shell](https://find.shell.com/gb/fuel/10018892-shell-old-street/en_GB) sirve para contrastar la identidad de la tienda. Se desconoce la posición de los cargadores y faltan los rebajes exactos de la acera. El edificio de atrás muestra ventanas donde la foto deja ver una medianera lisa.

[Fotografía de Oxyman, Geograph, 2009](https://commons.wikimedia.org/wiki/File:Shell_petrol_station,_Old_Street_-_geograph.org.uk_-_1248724.jpg) · [CC BY-SA 2.0](https://creativecommons.org/licenses/by-sa/2.0/) · original alojado en Wikimedia Commons.

<img alt="Shell en Old Street" width="560" src="https://upload.wikimedia.org/wikipedia/commons/2/29/Shell_petrol_station%2C_Old_Street_-_geograph.org.uk_-_1248724.jpg">

![Shell a pie](lon.jpg)
![Shell desde arriba](lon-air.jpg)

## Tesco · Cranbrook Road, Ilford

[Estación](https://www.openstreetmap.org/node/10100812926), [localizador oficial](https://www.tesco.com/store-locator/ilford/796-cranbrook-road/petrol-filling-station), [cubierta](https://www.openstreetmap.org/way/1103805960) de 433,6 m² y seis nodos [12018287859](https://www.openstreetmap.org/node/12018287859) a [12018287864](https://www.openstreetmap.org/node/12018287864). Se comprueba la posición de cada surtidor. El [levantamiento de AccessAble](https://www.accessable.co.uk/tesco/access-guides/tesco-ilford-superstore-petrol-station) aporta pantalla a 115–147 cm y boquilla a 153 cm. La [regla local](../../examples/forecourts/photo/uk.json) interpreta la puerta a la derecha y el [volumen adyacente](https://www.openstreetmap.org/way/1103805959) como tienda. La guía se consultó en texto. No se validaron la cámara ni la paleta contra sus fotos. Se estiman los pilares entre parejas de surtidores. Las flechas siguen las vías de sentido único. Los accesos de hormigón y el patio se dibujan como superficie continua. La exclusión de calzadas se aplica después de simplificar el contorno.

![Tesco a pie](uk.jpg)
![Tesco desde arriba](uk-air.jpg)

## Petrobras · Río de Janeiro

[Estación](https://www.openstreetmap.org/node/2977335333) y [cubierta irregular](https://www.openstreetmap.org/way/920190062) de 523,9 m² con altura OSM de 5,46 m. **Caso de respaldo procedural.** La [foto de Wilfredor, 2023](https://commons.wikimedia.org/wiki/File:BR_fuel_station_in_Rio_de_Janeiro,_Brazil.jpg) solo orienta la paleta de la cadena en Río. No se ha establecido que sea el mismo inmueble. Se estiman tres soportes y tres equipos a partir del espacio útil. Se omiten tienda y tótem. No se conocen las entradas exactas desde las calles.

![Petrobras a pie](rio.jpg)
![Petrobras desde arriba](rio-air.jpg)

## Eni · 9 avenue d’Alsace, Estrasburgo

**Prueba sin calibración manual.** Se usan el [punto de estación](https://www.openstreetmap.org/node/598497991), la [cubierta de 312 m²](https://www.openstreetmap.org/way/41604339), las dos vías de servicio de hormigón y [el edificio contiguo](https://www.openstreetmap.org/way/62910143). El punto indica tienda y la cubierta comparte con ese volumen un identificador de edificio del registro público. La regla busca coincidencias de referencias extensas en un único volumen próximo y sin otro uso conocido. Se estima que alberga la tienda. El [predio de IGN](https://apicarto.ign.fr/api/cadastre/parcelle?geom=%7B%22type%22%3A%22Point%22%2C%22coordinates%22%3A%5B7.76077427%2C48.58714122%5D%7D) intersecta solo un 64 % de la cubierta y se descartó como límite. El motor no contiene excepciones para esta ubicación, marca o registro.

![Panorama de control y exportaciones desde el mismo punto](eni.jpg)

Imagen izquierda © Eurométropole de Strasbourg, 30 de octubre de 2024, [Panoramax](https://api.panoramax.xyz/api/collections/49a27e59-04c5-4cfc-a0e3-5f676b4c6973/items/a3bbc8e4-154d-44d8-ad21-4d8357a29b54), [Licence Ouverte 2.0](https://alliance.numerique.gouv.fr/licence-ouverte-open-licence/). Proyección rectilínea de la panorámica pública, con posición y rumbo de la cámara según los metadatos. Altura de cámara supuesta de 2,2 m. Los paneles central y derecho usan el mismo código y datos OSM, con fotos desactivadas y activadas respectivamente. La referencia queda fuera del ajuste y de los materiales del GLB.

![Suelo OSM y vistas aéreas de Estrasburgo](eni-air.jpg)

El selector prioriza hasta doce vistas próximas por cubierta dentro del presupuesto de fotos. Se prefieren versiones SD de las panorámicas y se rechazan recortes que se apartan más de 0,08 de la proporción 2:1, siguiendo la corrección del [PR 29](https://github.com/jlfernandezo/map-generator/pull/29). Agrupa por celdas de 5 m y favorece cámaras a unos 10 m del borde. El [catálogo de prueba](../../examples/forecourts/photo/eni.geojson) conserva solo los metadatos públicos necesarios para repetir el muestreo. Para cada cara visible el detector proyecta alturas de 3,5 a 8 m cada 5 cm. Busca dos saltos de luminosidad que delimitan el frente sobre el intradós sombreado y bajo cielo claro. Requiere diez rayos por vista, tres imágenes distintas, una separación de al menos 5 m y acuerdo en ambas alturas y color. Se respetan las alturas explícitas y la reserva ferroviaria. Las cotas son aparentes, sensibles a la altura de cámara, pendiente, inclinación, fecha y errores de posición.

Para comprobar la selección también ejecutamos la CLI con un catálogo local de 297 candidatos después de excluir tres controles, con solo los doce archivos SD disponibles en caché. En la revisión ac1cca6 el GLB fue idéntico byte a byte al del catálogo reducido. No se hizo una descarga de los 297 archivos. Sin imágenes y al restringir la entrada a una sola vista, el ajuste se abstuvo y conservó la altura estimada. Las tres ejecuciones usaron la entrada pública sin reglas de calibración. La inspección de fotos mide la cara vertical de la cubierta, no la posición de surtidores.

Cuatro de doce vistas contribuyeron al ajuste. El generador estimó bordes a **5,62 y 6,52 m** frente a los supuestos iniciales de 5,10 y 5,50 m. Los [tres controles reservados](../../examples/forecourts/photo/eni.check.geojson) se procesaron por separado, después de exportar. Son comprobaciones de consistencia del mismo detector, sin medición topográfica.

| Vista de control | Borde inferior | Borde superior |
|---|---:|---:|
| Octubre 2024 | 5,75 m | 6,55 m |
| Junio 2023 | 5,05 m | 6,00 m |
| Noviembre 2020 | Sin detección | Sin detección |

**Apariencia de la tienda y abstenciones.** La huella asociada permite proyectar sobre la panorámica la franja superior del escaparate orientado a la explanada. Hay ocho vistas utilizables de doce, con mediana RGB aproximada de (65, 47, 44) en sombra. En tres controles de tres se pudo volver a muestrear la franja. El error absoluto medio fue de 19,33 niveles por canal sobre 255. Es una prueba de color aparente en una región vinculada a la tienda, sin corregir exposición, sombra u oclusión. No demuestra reconocimiento independiente del comercio.

El [ensayo de OCR](../../examples/forecourts/check_shop.py) con Tesseract 5.5.0 no confirmó el nombre cartografiado en ninguna de las ocho franjas ni en los tres controles. Se exigió palabra completa con confianza de al menos 65. No se publica texto reconocido ni se genera un letrero a partir de esa prueba. No había un detector local validado de islas y surtidores. El algoritmo se abstuvo de asignarles cantidad o posición. Para recuperarlos hacen falta nodos cartografiados o vistas autorizadas más nítidas y despejadas con un detector evaluado para esos objetos. No se infiere ausencia física por falta de datos.

En la comparación de evidencia la cubierta aparece suspendida porque las columnas no están cartografiadas. El resultado conserva confianza baja en la distribución. Faltan los aros del cielo de la cubierta y el revestimiento oscuro del comercio. El árbol central tiene follaje y tapa más superficie que en la foto de otoño.

## Qué procesa el motor

1. [Asociación](../../mapgen/forecourts.py). Identifica la estación por etiqueta directa, punto interior único o recinto que contiene la cubierta. Descarta coincidencias ambiguas y marcas incompatibles. Un techo auxiliar sin uso identificado dentro de un recinto todavía puede clasificarse mal. Conserva huecos, entrantes, altura y gálibo. Sin datos verticales se usan 5,5 m y una losa de 0,4 m salvo restricciones de despeje.
2. [Calibración opcional](../../examples/forecourts/calibrate.py). Una persona identifica la foto y registra [controles](../../examples/forecourts/photo/controls.json) por ID de estación, cubierta y, si existe, tienda. El script comprueba el vínculo espacial, resuelve la homografía del intradós con al menos cuatro vértices OSM y sus píxeles y rechaza residuos mayores de ocho píxeles o cabezas de pilares fuera del techo. Se extraen las medianas RGB por fila de una franja seleccionada, se agrupan por color y se estima el espesor relativo con la altura aparente de los pilares. La perspectiva y la exposición introducen error. No se conoce la precisión métrica. Las reglas se aplican por ID con `--rules`. Esta calibración usa originales aportados localmente. No se usan como texturas.
3. [Conjunto](../../mapgen/fuel_site.py). Prioridad a equipos OSM y después a soportes fotográficos. Si hay un grupo parcial de surtidores se conserva tal cual. En el modo ilustrativo y en ausencia de equipos se usa el espacio libre bajo cubierta solo con anclajes o contexto vial. Se amplía el espaciamiento en entornos de pocos vecinos y cubiertas grandes o con indicación de carga pesada. Esa heurística interurbana solo tiene prueba sintética. El pavimento excluye calles, vegetación cartografiada, vecinos y vías ferroviarias. Se conservan los accesos dibujados, sin añadir rutas ni deducir sentidos. Las plazas pintadas representan posiciones de repostaje estimadas. Los rótulos son texto de OSM o reglas verificadas en tipografía de sistema, con posición estimada y sin logos ni precios.
4. El JSON en `stats.building_details` separa origen, alturas etiquetadas, ausencias, surtidores cartografiados, posiciones y franjas estimadas por foto, equipamiento estimado y autos ilustrativos. Las luminarias son geometría sin luces dinámicas. La consulta Overpass cambia la clave de caché y requiere renovar extractos antiguos.

## Automatización sin fichas por edificio

Cuando hay fotos activadas, el [lector de franjas](../../mapgen/fuel_evidence.py) comparte el buscador Panoramax/Mapillary y los rayos de visibilidad de `photos.sample_photo`. El rayo debe tocar primero la cubierta. Se proyecta el intervalo vertical del borde en la imagen y se exigen seis píxeles de alto, al menos cinco perfiles sobre el mismo lado y dos cámaras separadas al menos tres metros con perfiles de color compatibles. Se conservan proporciones, colores e identificadores. El mecanismo se abstiene si la franja es monocroma, la vista es rasante, falta resolución o los perfiles discrepan. Los colores explícitos y las reglas locales tienen precedencia.

En los cuatro recortes principales la consulta Panoramax no devolvió vistas. En el recorte checo se probaron 15 miniaturas próximas a [una cubierta](https://www.openstreetmap.org/way/383695014). Ningún par superó el filtro. La prueba positiva con panorámicas públicas corresponde a Estrasburgo. Las fotografías de Santiago y Londres usan la vía calibrada manualmente. No hacen falta controles para usar el generador normal.

`stats.fuel_evidence` identifica la cubierta, el origen de la asociación, los equipos, el acabado, las vistas aceptadas y la confianza en la disposición. Alta requiere posiciones cartografiadas de equipos y soportes. Media requiere al menos un equipo cartografiado o un soporte observado. Baja corresponde al resto. Es una escala de evidencia, no una probabilidad de acierto. Una cubierta con surtidor explícito también puede identificarse sin punto de estación, sin copiar la marca de otro comercio cercano.

### Validación con ubicaciones adicionales

[validate.py](../../examples/forecourts/validate.py) procesa [cinco extractos](../../examples/forecourts/holdout/) sin reglas por objeto. Se buscaron nodos `man_made=fuel_pump|fuel_column`, estaciones hasta 55 m y vías y cubiertas hasta 35 m. En la primera corrida se retiran todos los surtidores antes de asociar y generar. Esta prueba solo usa OSM en los módulos de asociación y disposición. Las fotos y la CLI se evalúan por separado en Estrasburgo. La cobertura cuenta referencias dentro de cubiertas reconocidas. La ubicación se evalúa mediante emparejamiento bipartito uno a uno de cardinalidad máxima en un radio de 2 m. En la segunda corrida se comprueba la conservación exacta de las posiciones proporcionadas. Esta última mide integración, no capacidad predictiva.

| Región | Referencias | Dentro de cubierta reconocida sin puntos | Ilustrativo a ≤ 2 m sin puntos | Exactos bajo cubierta con puntos |
|---|---:|---:|---:|---:|
| Viena y alrededores | 21 | 2 | 0 | 19 |
| Países Bajos occidentales | 10 | 8 | 1 | 8 |
| Zúrich y alrededores | 6 | 0 | 0 | 5 |
| Praga y alrededores | 2 | 0 | 0 | 0 |
| Varsovia y alrededores | 3 | 0 | 0 | 2 |

| Entrada OSM | Posiciones generadas | Parejas ≤ 2 m | Falsos positivos | Falsos negativos |
|---|---:|---:|---:|---:|
| Evidencia, puntos ocultos | 0 | 0 | 0 | 42 |
| Evidencia, puntos disponibles | 42 | 42 | 0 | 0 |
| Ilustrativo, puntos ocultos | 22 | 1 | 21 | 41 |
| Ilustrativo, puntos disponibles | 58 | 42 | 16 | 0 |

Los falsos positivos son predicciones sin pareja respecto de los extractos, que pueden estar incompletos. En el modo ilustrativo, incluso con posiciones disponibles se estiman equipos en otras cubiertas sin puntos interiores. Para comprobar la ruta de exportación sin cubierta también se pasó un recorte de prueba de Austria con un solo equipo por la CLI y Godot.

Austria y Países Bajos se usaron para diagnosticar huecos de asociación. Suiza, Chequia y Polonia se reservaron para la comprobación posterior. Las 9 cubiertas identificadas sin puntos recibieron confianza baja. El respaldo geométrico solo acertó en 1 de las 10 posiciones bajo cubiertas reconocidas, sobre 42 referencias totales. No se puede considerar fiable la distribución interior deducida solo de la cubierta y las calles. En la corrida con datos se preservan las 42 coordenadas. De ellas 34 están bajo cubiertas. Las otras 8 quedan fuera de los polígonos conocidos, a más de 15 m de la cubierta más próxima del extracto. Se exportan como equipos independientes en stats.fuel_without_roof sin crear techo ni atribuir marca. Este resultado mide conservación de datos, no mejora la predicción ciega. Los extractos están sesgados hacia lugares con surtidores cartografiados y no contienen todos los vecinos ni todos los accesos.

## Coste medido

Godot 4.7.2 headless, 15 GLB completos. En Estrasburgo la primera cifra corresponde al mismo motor sin fotos. Cada celda sigue el orden **anterior / actual / actual con --no-facade-details**. Las superficies son una aproximación al coste de una pasada. No se midieron llamadas reales de GPU, FPS, transiciones dinámicas de LOD ni ejecución en SMS2 o Merval. El modo reducido afecta a todo el barrio y omite mangueras, luminarias y buena parte de la señalización.

| Escena | Triángulos | Materiales usados | Superficies |
|---|---:|---:|---:|
| Santiago | 98707 / 103171 / 91773 | 59 / 61 / 49 | 213 / 216 / 193 |
| Londres | 94160 / 100899 / 82597 | 70 / 71 / 56 | 210 / 212 / 179 |
| Ilford | 222197 / 231309 / 221315 | 64 / 65 / 57 | 318 / 321 / 309 |
| Estrasburgo | 129676 / 129682 / 120383 | 62 / 62 / 47 | 178 / 178 / 156 |
| Río | 82648 / 89522 / 71473 | 64 / 66 / 48 | 150 / 153 / 125 |

## Reproducción

Desde la raíz con las dependencias del proyecto instaladas. Estrasburgo necesita las imágenes SD de Panoramax para repetir la extracción y la comparación. La primera ejecución requiere acceso a [Terrarium](https://registry.opendata.aws/terrain-tiles/) para poblar la caché. El script carga el extracto local y ejecuta `python -m mapgen generate` en modo offline. Para volver a muestrear los originales de Commons, pasar a calibrate.py un directorio con scl.jpg y lon.jpg. Sin argumento conserva las muestras publicadas.

```sh
python -m pytest -q tests/test_forecourts.py tests/test_architecture.py tests/test_typology.py
export PYTHONPATH=.
case_dir="$PWD/examples/forecourts"
cache=$(mktemp -d)
python "$case_dir/calibrate.py"
python "$case_dir/validate.py"
git worktree add --detach ../mapgen-fuel-before 9e15c79a55000669cb64d73993405bcb23808286
(cd ../mapgen-fuel-before && python "$case_dir/district.py" "$case_dir/pre" "$cache")
python "$case_dir/district.py" "$case_dir/pre" "$cache" eni --without-images
python "$case_dir/district.py" "$cache/sparse" "$cache" eni --single-image
python "$case_dir/district.py" "$case_dir/post" "$cache" --illustrative scl lon rio uk
python "$case_dir/district.py" "$case_dir/post" "$cache" eni
python "$case_dir/check_shop.py" "$case_dir/post/eni.json" "$cache"  # Tesseract
python "$case_dir/district.py" "$cache/reduced" "$cache" --reduced --illustrative scl lon rio uk
python "$case_dir/district.py" "$cache/reduced" "$cache" --reduced eni
godot --headless --script "$case_dir/check.gd" -- "$case_dir"/pre/*.glb "$case_dir"/post/*.glb "$cache"/reduced/*.glb
python -m http.server 8000 --bind 127.0.0.1
```

[Visor GLB sincronizado](http://127.0.0.1:8000/examples/forecourts/compare.html) · [Vista aérea](http://127.0.0.1:8000/examples/forecourts/compare.html?city=scl&air). Los GLB se generan localmente. Los [extractos](../../examples/forecourts/context/) y las capturas usan datos de [© OpenStreetMap contributors](https://www.openstreetmap.org/copyright) bajo [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/).
