# Recintos de culto a partir de fachadas documentadas

Para el ensayo automático sin anotaciones por inmueble, ver [predicción de accesos](../access/README.md).

Se comparan dos ejecuciones de `mapgen generate` en el mismo cuadrado de 160 × 160 m, con los mismos datos y cámaras. **Antes** es el primer borrador de este PR (`a1a42cf`). **Después** incorpora las mediciones del frente y el espacio público. Las fotos corresponden a los inmuebles indicados. La primera columna de la segunda fila es la planta OSM proyectada con la cámara aérea sobre el plano de suelo. El naranja indica la huella del templo. Las vistas de calle son aproximadas, sin calibración de cámara externa. Todos los renders son del GLB completo.

## San Francisco de Castro · Chile

| Referencia | Antes | Después |
|---|---|---|
| ![Foto de Wghjxd](CL-reference.jpg) | ![Plaza inicial](CL-before-street.jpg) | ![Desde la plaza](CL-after-street.jpg) |
| ![Planta de Castro](CL-plan.png) | ![Castro antes](CL-before-air.jpg) | ![Castro después](CL-after-air.jpg) |

[Huella 264791850](https://www.openstreetmap.org/way/264791850) · [vista alta y costado, Consejo de Monumentos Nacionales](https://www.monumentos.gob.cl/monumentos/monumentos-historicos/templo-de-san-francisco-de-castro) · [foto del Obispado, p. 7](https://www.obispadodeancud.cl/wp-content/uploads/2019/08/Boletin-agosto.pdf#page=7) · [ficha de Chiloé](https://www.iglesiasdechiloe.cl/castro/).

Se ven los tres accesos de distintas proporciones, dos rosetones, seis lancetas y ventana central. La foto define la posición relativa de las dos torres y su remate. La ficha indica 42 m y la descripción OSM da 32 m para la cúpula. El frente OSM mide 19,29 m, más estrecho que los 25 m citados en la descripción. Se mantuvo la planta cartografiada. Gamboa separa el atrio de la plaza. El jardín se apoya en la vía [659779503](https://www.openstreetmap.org/way/659779503), al lado de la Casa Parroquial. La posición de los árboles, la modulación de la verja y los escalones son estimados. La nave de 22 m, tambor circular y cubierta continua simplifican los cuerpos escalonados y el crucero octogonal. Faltan las aberturas reales en profundidad del pórtico, algunos pináculos y la masa de las copas de la plaza.

## Bevis Marks · Londres, Reino Unido

| Referencia | Antes | Después |
|---|---|---|
| ![Foto de John Salmon](GB-reference.jpg) | ![Patio inicial](GB-before-street.jpg) | ![Entrada y patio](GB-after-street.jpg) |
| ![Planta de Londres](GB-plan.png) | ![Londres antes](GB-before-air.jpg) | ![Londres después](GB-after-air.jpg) |

[Huella 225077614](https://www.openstreetmap.org/way/225077614) · [Historic England 1064745](https://historicengland.org.uk/listing/the-list/list-entry/1064745) · [otra esquina, Universidad de Oxford](https://jch.web.ox.ac.uk/bevis-marks) · [patio y centro cultural](https://www.jewishrenaissance.org.uk/blog/bevis-marks-culture-centre).

Frente NO de 17,80 m. La puerta con lámpara y frontón, el reloj, tres ventanas superiores y dos inferiores se distribuyen según la foto. Se distinguen arcos rebajados y de medio punto. El patio se recorta contra los edificios contiguos y la senda privada 1264716770. Se pudo situar un banco sin ocupar el paso. El segundo no cabía en la posición candidata. La foto histórica y el patio reformado difieren. No se reconstruyeron el pasaje cubierto actual, los textos, la reja de acceso exterior ni el interior. Se estimaron la cota de 12 m, cubierta, aparejo, ancho de juntas y alturas vecinas. La vista alta es deliberadamente cercana a la vertical por las obstrucciones de las oficinas.

## Al Noor · Christchurch, Nueva Zelanda

| Referencia | Antes | Después |
|---|---|---|
| ![Foto de Michal Klajban](NZ-reference.jpg) | ![Acceso inicial](NZ-before-street.jpg) | ![Acceso desde el portón](NZ-after-street.jpg) |
| ![Planta de Christchurch](NZ-plan.png) | ![Christchurch antes](NZ-before-air.jpg) | ![Christchurch después](NZ-after-air.jpg) |

[Huella 102298567](https://www.openstreetmap.org/way/102298567) · [vista desde el acceso, NZ History](https://nzhistory.govt.nz/51-killed-mosque-shootings) · [vista desde Deans Avenue, p. 19](https://www.nswact.uca.org.au/media/0dbjxa1y/churchill-fellowship-report-stephen-robinson.pdf#page=19).

Los 8,65 m corresponden a la arista retranqueada entre alas, no a todo el ancho. Se anotaron el minarete a la izquierda, su punta dorada, tres accesos y cuatro cipreses. El generador comprueba el espacio libre ante la vía de servicio 651156072 y los estacionamientos. Los cierres de OSM se conservan. Los huecos del portón, las especies, los arbustos, el perfil del minarete y las cotas de 5,5, 12 y 16 m se aproximan. El anexo derecho es menos profundo que en la fotografía y el pavimento no reproduce manchas ni señalización fina.

## De la fotografía al GLB

1. Los JSON CL, GB y NZ contienen geometría real de OSM con etiquetas reducidas. El identificador de la vía, QID y un punto interior deben coincidir en un único polígono. Si la foto cambia de contenido o tamaño, el compilador rechaza la calibración.
2. En cada `*-survey.json` una persona identifica la dirección, cuatro esquinas del plano visible en píxeles (inferior izquierda, inferior derecha, superior derecha, superior izquierda), muestras de pared y rectángulos etiquetados de los rasgos. Es una medición asistida. No hay detección automática de objetos ni búsqueda automática de fotos. En elementos fuera del plano como árboles y agujas, la proyección solo aporta una posición y tamaño aproximados.
3. `mapgen.temple_survey` rectifica la perspectiva, proyecta los centros de los lados de cada rectángulo sobre el frente, calcula posiciones y tamaños relativos y obtiene la mediana de parches de color de 7 × 7 píxeles. El tono muestreado aporta 23 % al color de las piezas complementarias para limitar la contaminación por sombra. La altura de alero es un dato de entrada. Las asignaciones manuales, incluidos los tonos base y los parámetros estimados, se ven en `annotations.json`.
4. El resultado portable es `rules.json`. Puede usarse con `--rules` en otra generación que incluya esos mismos inmuebles. El código no busca nombres de ciudades ni ID concretos. Para otro inmueble se compila su propio registro con `compile_rules(survey, elements, rules)`. El objeto debe ser una vía cerrada con Wikidata. No se transfieren detalles entre edificios próximos. El usuario debe verificar que la foto corresponda al inmueble y época deseada.
5. `mapgen.temple_grounds` usa las mallas compartidas de la escena, el relieve local, los anchos de calles, los pasos y las huellas vecinas. Se rechazan tramos de escaleras con pendientes excesivas y se recortan patios a las superficies conectadas. Los elementos laterales repetidos quedan marcados como `estimated_side_bays`. Las fachadas observadas por la ruta original tienen prioridad. En el JSON de la escena, `surveyed_temples` identifica planos asociados y `procedural_temple` indica la alternativa sin plano en las familias cubiertas. Los campos introducidos por reglas pueden aparecer como OSM en metadatos generales. Para procedencia, consultar los archivos separados de geometría, observaciones y estimaciones.

Los vecinos se extruyen de sus huellas y se mantienen como aproximaciones cuando faltan alturas o fotos. Se conservan las calles, plazas, jardines y cierres que pudo leer el generador. Los extractos omiten relaciones y no constituyen un levantamiento catastral. La malla de terreno usa Terrarium, paso de 4 m y suavizado normal del motor. Cotas de origen de 43,01, 14,03 y 11,20 m respectivamente. El relieve resultante tiene menos de 8 cm de variación en estos recortes. Las escaleras no son mediciones del DEM.

## Coste y comprobaciones

Godot 4.7.2 cargó los nueve archivos con GLTFDocument. Cifras por escena completa con vecinos. La columna reducida usa `--no-facade-details`, que afecta también a los vecinos.

| Sitio | Triángulos antes → después | Materiales glTF | Superficies Godot | Triángulos reducidos | Superficies reducidas |
|---|---:|---:|---:|---:|---:|
| Castro | 51 403 → 57 190 | 66 → 66 | 139 → 139 | 44 245 | 116 |
| Londres | 58 540 → 61 557 | 64 → 65 | 116 → 117 | 42 128 | 87 |
| Christchurch | 65 163 → 67 366 | 57 → 56 | 122 → 121 | 59 353 | 106 |

[Mediciones del GLB](metrics.json). Los remates principales permanecen en Buildings. Details usa el alcance de 350 m si el consumidor interpreta `mapgen_range`. Superficies es una aproximación a llamadas por pasada. Faltan mediciones de GPU, FPS y circulación en SMS2/Merval. En la comparación con la base persisten 1 aviso de calzada por sitio, 2 de vereda en Castro y 11 de vereda en Londres. Los identificadores corresponden a otros edificios. No se modificaron calles para ocultar esos avisos.

## Reproducir

Desde la raíz con las dependencias del proyecto, Blender 4.3, Godot 4 y DejaVu Sans. La primera ejecución solicita las baldosas de elevación. El resto del ensayo usa una caché aislada de OSM y CLI offline. `--no-photos` desactiva solamente la búsqueda en red. Las medidas ya están en las reglas.

```bash
root=$PWD/examples/temples/grounds
PYTHONPATH=. python "$root/prepare.py"
git worktree add --detach /tmp/previous-temples a1a42cf
(cd /tmp/previous-temples && PYTHONPATH=. python "$root/run.py" /tmp/oldcourt)
PYTHONPATH=. python "$root/run.py" /tmp/newcourt
PYTHONPATH=. python "$root/run.py" /tmp/lowcourt --no-facade-details
blender -b -P "$root/render.py" -- /tmp/oldcourt /tmp/newcourt
PYTHONPATH=. python "$root/report.py" /tmp/oldcourt /tmp/newcourt /tmp/lowcourt
mkdir -p /tmp/godottest
echo 'config_version=5' > /tmp/godottest/project.godot
godot --headless --path /tmp/godottest --script "$PWD/examples/check_elevations.gd" -- /tmp/{old,new,low}court/??.glb
python -m pytest -q tests/test_temples.py tests/test_temple_grounds.py tests/test_iconic.py tests/test_architecture.py tests/test_typology.py
```

## Créditos

Huellas, calles, zonas verdes, edificios y cierres del extracto de 160 m alrededor de cada inmueble © [colaboradores de OpenStreetMap](https://www.openstreetmap.org/copyright), [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). Vías y nodos de la API 0.6, con etiquetas reducidas. Relieve Mapzen Terrain Tiles (AWS), suavizado de Map Generator.

Las fotografías son miniaturas de Wikimedia Commons de 500 píxeles de ancho sin cambios adicionales. Conservan sus respectivas licencias, independientes de la licencia del código. Solo sirven de referencia y para medir rasgos. No se copian como texturas.

| Archivo | Autor y original | Licencia |
|---|---|---|
| CL-reference.jpg | Wghjxd · [Iglesia San Francisco en Castro](https://commons.wikimedia.org/wiki/File:Iglesia_San_Francisco_en_Castro.jpg) | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) |
| GB-reference.jpg | John Salmon · [Bevis Marks Synagogue, Geograph 1229874](https://commons.wikimedia.org/wiki/File:Bevis_Marks_Synagogue_-_geograph.org.uk_-_1229874.jpg) | [CC BY-SA 2.0](https://creativecommons.org/licenses/by-sa/2.0/) |
| NZ-reference.jpg | Michal Klajban · [Christchurch Mosque, New Zealand](https://commons.wikimedia.org/wiki/File:Christchurch_Mosque,_New_Zealand.jpg) | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) |
