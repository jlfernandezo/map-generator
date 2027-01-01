# Oficinas en su entorno
[Ensayo adicional con panorámicas reales de Lyon y secuencias reservadas](survey.md).

El control más importante se ejecuta sin fichas, referencias de color ni reglas por inmueble. El segundo ensayo añade observaciones sobre tres edificios para medir cuánto falta en los datos abiertos. Todas las imágenes generadas usan el GLB exportado por `mapgen generate`. Los recortes de mapa son pequeños y acaban en un borde visible. No representan una ciudad completa.

## Control automático

Extractos de 85 m de radio. Coordenadas, identificadores esperados y nombres pertenecen al banco de pruebas. La selección geográfica del motor usa polígonos y distancias. Las seis entradas comparten código y ninguna recibe `--rules` en este ensayo.

| Toronto | Santiago | Londres | Chicago |
|---|---|---|---|
| ![First Canadian Place](CA.auto.jpg) | ![Titanium](CL.auto.jpg) | ![One Canada Square](GB.auto.jpg) | ![Aon](US.auto.jpg) |

Los tres casos reservados para control fueron Toronto, Frankfurt y Sídney. Comparé el resultado con las siguientes fuentes independientes.

* [First Canadian Place, Toronto](https://www.skyscrapercenter.com/building/wd/543). Hay una huella con 72 niveles y acceso, más una parte superior. Las secciones llegan a 292 y 298 m. La altura arquitectónica publicada es 298,1 m. La diferencia de 0,1 m mide concordancia entre fuentes con sus respectivos datums y redondeos. No demuestra precisión centimétrica ni valida el revestimiento.
* [Japan Center, Frankfurt](https://frankfurt.de/english/discover-and-experience/sightseeing/high-rise-buildings/japan-center). El mapa indica 115 m. Sin partes ni entrada asociable se conserva la aproximación de fachada. Faltan el techo en voladizo y el jardín de piedra documentados por la ciudad.
* [8 Chifley, Sídney](https://rshp.com/projects/office/8-chifley/). El mapa indica 140 m y 38 niveles. RSHP describe 30 pisos, una plaza de acceso de cinco plantas y un vacío al nivel 18. La extrusión de respaldo pierde ambos vacíos. Se conserva el dato original y queda sin resolver la discrepancia de niveles.

Solo cuatro de seis objetivos aportan secciones utilizables. En Santiago el mapa no identifica la puerta principal. En Londres el uso de oficinas se infiere de la combinación de uso comercial, vidrio, niveles, partes y entrada. El color y el ancho de perfil aproximados en Chicago no reproducen sus pilares triangulares. No se puede extrapolar una tasa de acierto mundial con estos casos.

### Cómo decide el motor

1. `office_sites.collect` cruza con STRtree las huellas completas, partes, accesos, helipuertos y obstáculos. Conserva el procesamiento existente ante vías férreas próximas, volúmenes explícitos, piezas suspendidas, patios o secciones incompatibles. Cruz del Sur mantiene sus secciones explícitas.
2. En cada altura se unen solo los polígonos aún activos. Se conservan la rotación, los retranqueos, la altura de la pirámide y las posiciones de helipuertos. Se usa la huella principal cuando las partes cubren menos de 80 %. Es una hipótesis geométrica y puede perder huecos.
3. Se prioriza un nodo de entrada a menos de 55 cm del perímetro. Después se puede usar una dirección observada o el extremo de un itinerario peatonal. Una calle postal por sí sola no coloca una puerta. El mobiliario estimado se limita al frente de una plaza mapeada con entrada o a una observación local. Se recortan obstáculos y se reservan circulaciones. Las plazas no equivalen a límites catastrales.
4. El flujo compartido de fotos de calle asigna píxeles al primer edificio que intercepta cada rayo. Para oficinas con secciones, se proyectan sobre la foto dos franjas de un frente completo a intervalos métricos iguales. Se descartan vistas oblicuas, parciales, sin resolución suficiente u ocultas por otra huella. La frecuencia dominante debe concordar en ambas franjas. Para aplicar el conteo se exige azimut dentro de 10°, ancho dentro de 8 % y ausencia de conteos contradictorios. Se usan color y altura de planta estimados en fotos si corresponde. Las escenas congeladas desactivan las descargas de fotos. La rectificación en perspectiva está cubierta por una prueba controlada de oclusión y periodicidad. Falta medir su precisión en fotos callejeras reales con inclinación, árboles y tráfico.
5. `stats.office_sites` devuelve evidencia por atributo en `confidence`, fuente de acceso, muestras, secciones, coincidencias y parámetros estimados. «Mapped» significa registrado en OSM. No certifica un levantamiento. La confianza es cualitativa. `stats.building_details.office_approximate` cuenta fachadas de oficina sin la nueva reconstrucción por secciones.

## Comparación con observaciones adicionales

En cada pareja se ve a la izquierda el borrador anterior `162298e` y a la derecha la revisión con observaciones complementarias. Se usa el mismo terreno, encuadre, lente, tamaño de imagen y luz en cada pareja. Primero se muestra el nivel de calle, después la cubierta y finalmente una cámara orientada para comparar con la referencia externa. Esta tercera vista aproxima una dirección y escala, sin calibración fotogramétrica. Las fotografías de Wikimedia se enlazan sin modificación y se reservaron para la comparación visual. Ninguna se usó como textura.

### Titanium La Portada · Santiago

[Huella](https://www.openstreetmap.org/way/40519640) con dos alturas de 44 y 200 m y dos helipuertos. [CBRE](https://www.propertycbre.cl/edificios-oficinas/113-titanium-la-portada) aporta vistas de la envolvente. En dos regiones se midió color, con ritmo demasiado débil para asignar vanos. La dirección de acceso de 104°, los retornos, las bandas, el podio y los bolardos son estimaciones. No se recuperan la transparencia de la base, los arriostramientos laterales completos ni los mismos árboles y vecinos de la foto histórica.

![Acceso de Titanium](CL.0.jpg)
![Cubierta de Titanium](CL.1.jpg)

| [Juan de Dios Santander Vela](https://commons.wikimedia.org/wiki/File:Titanium_La_Portada,_Vitacura.jpg) · [CC BY-SA 2.0](https://creativecommons.org/licenses/by-sa/2.0/) | Antes y después |
|---|---|
| <img width="250" src="https://upload.wikimedia.org/wikipedia/commons/4/46/Titanium_La_Portada%2C_Vitacura.jpg" alt="Titanium en 2010"> | ![Vista de Titanium](CL.2.jpg) |

### One Canada Square · Londres

[Huella](https://www.openstreetmap.org/way/5986754) con seis partes, terrazas a 194 y 210 m y pirámide de 25 m. Se localiza un acceso principal. [Edificio](https://www.1canadasquare.co.uk/) y [vistas](https://www.offices.co.uk/locations/london/one-canada-square/). Se midieron 14,875 ciclos en la franja seleccionada, redondeados a 15. Los soportes, la marquesina y las puertas giratorias se aproximan. Faltan la profundidad, la iluminación interior y el detalle de la celosía del vestíbulo.

![Acceso de One Canada Square](GB.0.jpg)
![Cubierta de One Canada Square](GB.1.jpg)

| [JRennocks](https://commons.wikimedia.org/wiki/File:One_Canada_Square_foyer.jpg) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | Antes y después |
|---|---|
| <img width="250" src="https://upload.wikimedia.org/wikipedia/commons/e/e0/One_Canada_Square_foyer.jpg" alt="Acceso real"> | ![Detalle del vestíbulo](GB.2.jpg) |

### Aon Center · Chicago

[Huella](https://www.openstreetmap.org/way/64388609) con remate de 340 a 346 m. Las [vistas de la plaza renovada](https://chicagoyimby.com/2021/09/aon-center-plaza-opens-to-public-at-200-e-randolph-street-in-new-eastside.html) y el [contratista](https://bearcc.com/project/aon-center-lobby-plaza-renovation/?market=interiors) documentan el cambio. Solo en la ficha de comparación se ocultan estanques, parterres y una construcción del mapa anterior. Se midieron 14,875 ciclos en un frente. El ritmo de los demás, la sección triangular, las banderas y el trazado del jardín son interpretaciones. El cambio de plaza combina la corrección local de datos y el motor. La corona técnica queda simplificada y el recorte carece del horizonte urbano de la referencia.

![Acceso de Aon Center](US.0.jpg)
![Cubierta de Aon Center](US.1.jpg)

| [Pedro Szekely](https://commons.wikimedia.org/wiki/File:Aon_Center_2022.jpg) · [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) | Antes y después |
|---|---|
| <img width="200" src="https://upload.wikimedia.org/wikipedia/commons/8/81/Aon_Center_2022.jpg" alt="Aon Center en 2022"> | ![Vista de Aon](US.2.jpg) |

## Presupuesto medido

Barrios de radio 154 m con observaciones, GLB sin compactar. Superficies y triángulos leídos mediante GLTFDocument de Godot 4.7.2 headless. LOD es la suma de `lod_triangles` del manifiesto en otra exportación compactada por teselas. Ninguna cifra equivale a llamadas de dibujo medidas en GPU.

| Barrio | Superficies antes → después | Materiales | Triángulos antes → después | LOD | Edificios | Árboles | Vehículos circulando / estacionados | Peatones |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Santiago | 331 → 333 | 73 → 75 | 190732 → 195939 | 44551 | 32 | 166 | 98 / 6 | 59 |
| Londres | 252 → 254 | 75 → 77 | 197699 → 198353 | 48010 | 39 | 90 | 6 / 30 | 83 |
| Chicago | 327 → 329 | 74 → 76 | 385563 → 385759 | 104937 | 25 | 297 | 28 / 77 | 75 |

Los seis controles de 85 m también cargaron en Godot. Triángulos totales de Toronto 38559, Frankfurt 49938, Sídney 100598, Santiago 58964, Londres 56787 y Chicago 51222. Sin prueba de FPS, SMS2 ni Merval. El verificador de barrio conserva incidencias previas. En Londres hay ocho `edificio_sobre_via` junto al DLR, dos objetos flotantes y cinco veredas tapadas. En Chicago hay tres objetos flotantes y una calle tapada. Santiago no marcó incidencias. No se han corregido las vías o tipologías vecinas.

## Repetición

Los seis extractos en `.json.gz` son datos derivados © [colaboradores de OpenStreetMap](https://www.openstreetmap.org/copyright), [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). Proceden de `https://api.openstreetmap.org/api/0.6/map?bbox=...` con vías y nodos seleccionados por `extract.py`. Se filtran etiquetas y se omiten relaciones y ferrocarriles subterráneos. El simulador de red de `district.py` entrega el extracto en el formato que usa la CLI, solicita el DEM Terrarium real y entrega un color neutro para la imagen del suelo. Así no se publican teselas de imágenes. La vegetación, los vehículos, las personas y parte del mobiliario siguen las reglas del proyecto y no se identifican individualmente en fotografías.

Desde la raíz con los requisitos del proyecto instalados, en un directorio temporal nuevo para cada salida:

```sh
export PYTHONPATH=.
d=examples/offices/sites
python "$d/holdout.py" /tmp/holdout --cache-dir /tmp/officecache
python -c 'from examples.offices.sites.district import CENTRES, Path, export
for key, centre in dict(CA=(43.64877,-79.38169), **CENTRES).items():
    assert not export(key, Path("/tmp/raw"), ["--cache-dir","/tmp/officecache"], centre=centre, radius=85, profile=False)'
OFFICE_VIEWS=1 blender -b -t 3 -P "$d/render.py" -- /tmp/raw
git worktree add --detach /tmp/office-v1 162298e
PYTHONPATH=/tmp/office-v1 python "$d/district.py" /tmp/prev --cache-dir /tmp/officecache --rules "$d/before.json"
python "$d/district.py" /tmp/current --cache-dir /tmp/officecache
python "$d/district.py" /tmp/site-tiles --tiles 154 --cache-dir /tmp/officecache
blender -b -t 3 -P "$d/render.py" -- /tmp/prev /tmp/current
godot --headless --script examples/offices/check.gd -- /tmp/prev/*.glb /tmp/current/*.glb /tmp/raw/*.glb /tmp/holdout/*.glb
python -m pytest -q tests/test_office_sites.py tests/test_offices.py tests/test_volumes.py tests/test_iconic.py tests/test_architecture.py tests/test_mapgen.py
```

Para repetir las medidas opcionales de [views.json](views.json), con copias locales autorizadas que correspondan al hash indicado:

```sh
python -m mapgen.office_evidence "$d/views.json" /ruta/a/fotos --rules "$d/rules.json" >/tmp/repeat.json
```

En este ensayo el sujeto geográfico, el recorte de cada foto, el azimut y el ancho de frente fueron seleccionados manualmente. Se exige que un único polígono contenga el punto del sujeto y coincidan nombre e identificador. La mediana RGB y la periodicidad horizontal se calculan automáticamente. Los números de [rules.json](rules.json) permiten repetir el GLB sin redistribuir las fotos. La vía automática de fotos de calle no exige esos recortes, nombres o anchos.
