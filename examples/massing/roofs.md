# Cubiertas medidas y altura total

Este documento conserva el ensayo de 315cc35. Ver [ajuste posterior de límites entre cuerpos](bands.md).

Se comparó la [versión inicial](README.md) de la envolvente OSM con el ajuste opcional de azoteas. En cada pareja se mantiene la misma cámara ortográfica, iluminación, terreno plano y resolución de 680 × 680. A la izquierda está 892393f y a la derecha el ajuste por parte. El diagrama de Berlín permite contrastar la silueta con el catastro. Las superficies de fachada son aproximaciones PBR.

## Cómo se decide

En un archivo de reglas de la CLI, `buildings.roof_observations` es una lista de levantamientos locales. Cada uno declara `source`, `datum` igual a `roof_above_ground_m` y `samples` con ternas de latitud y longitud WGS84 seguidas de metros sobre el suelo. La CLI no descarga estas fuentes automáticamente. Las coordenadas se proyectan e indexan una vez. Las reglas se aplican a cualquier conjunto de partes compatible sin consultar nombres ni identificadores.

* Se descuentan las partes superiores y se descartan 55 cm de borde. Una superficie debe superar 12 m² y reunir ocho muestras como mínimo. El 68 % debe caer a menos de 0,8 m o el 1,8 % de la mediana, lo que sea mayor. La envolvente convexa de las muestras compatibles debe cubrir el 40 % del interior.
* Se exige una única fuente aceptable, dos partes respaldadas como mínimo y respaldo de todas las piezas más altas. Se conserva OSM si el ajuste excede el máximo original, cambia un plano de apoyo o se desvía más del mayor entre 2 m y el 25 % de la altura de esa parte. Solo se interpola entre cotas confirmadas cuando las alturas de todas las partes procedían de niveles.
* `stats.massing` separa la envolvente OSM, la cota de cubierta ajustada y la punta desconocida. El cambio de altura de la cubierta no demuestra una aguja, antena o sala de máquinas. Los gálibos inferiores se mantienen. El paso de las UV de fachada usa los niveles existentes. Los acabados de terraza respetan las etiquetas de cada pieza y comparten ejes métricos. El color común de las piezas se hereda si todas coinciden y el contorno carece de color.

## Kollhoff-Tower · Berlín

![Dos vistas en Godot de la torre de Berlín](berlin.forward.jpg)

![Sección municipal y modelo sobre el mismo eje este](berlin_calibrated.svg)

El [Umweltatlas de Berlín](https://gdi.berlin.de/geonetwork/geonetwork/api/records/d8b0505d-f1a8-433b-a8e0-867f106cecb3) ofrece 17 polígonos con cotas láser. Se midieron 12 piezas OSM y se interpolaron tres. Las restantes conservan sus niveles estimados. El máximo municipal es de 98,784 m. La diferencia de la cubierta superior pasa de +16,22 a −2,06 m (115 → 96,72 m). El máximo sobre una pieza pequeña y la mediana de la terraza principal pueden diferir.

Frente a 146938 m³ municipales, la envolvente pasa de 165157 a 142553 m³, de +12,40 % a −2,98 %. La intersección sobre unión del volumen sube de 0,834 a 0,951. La planta se mantiene en 0,994. La extrusión municipal hasta el suelo incluye vacíos que el modelo deja abiertos. Se recuperan las terrazas de césped y vidrio etiquetadas. El [mirador de nivel 25](https://www.openstreetmap.org/node/773640801) y la [referencia del operador](https://panoramapunkt.de/kollhoff-tower/) respaldan el uso de la terraza. La posición de los 50 postes y la baranda de 1,13 m son estimaciones activadas con detalles de azotea.

## One Rockefeller Plaza · Nueva York

![Dos vistas en Godot de la torre de Nueva York](plaza.forward.jpg)

Las cinco piezas tienen lecturas del [levantamiento USGS NY_NewYorkCity](https://s3-us-west-2.amazonaws.com/usgs-lidar-public/NY_NewYorkCity/ept.json). A los 149,29 m de elevación de la terraza superior se restan 19,84 m de suelo clasificado local. La cubierta resultante mide 129,45 m. El [BIN municipal 1077286](https://data.cityofnewyork.us/resource/5zhs-2jue.geojson?bin=1077286), reservado para contraste, informa 422,72 pies de cubierta (128,845 m). El error pasa de +20,15 a +0,61 m. OSM y [CTBUH](https://www.skyscrapercenter.com/building/one-rockefeller-plaza/9810) indican 149 m. La coincidencia con la elevación absoluta no resuelve la definición de altura ni acredita una aguja de 20 m.

La planta OSM tiene IoU 0,932 con la municipal. La estimación por columnas reservadas de LiDAR es de 178860 m³ sobre la planta OSM. El modelo pasa de 193241 a 167791 m³ (+8,04 % a −6,19 %). Esta aproximación presupone que las celdas con retornos representan toda la planta. No hay un volumen municipal independiente. La banda baja de 29 m conserva un error de 26,31 m, compatible con retornos de cuerpos más altos cerca del borde. Conviene contrastar esa transición con otro levantamiento.

Las cinco piezas indican color #CAC3A9 y cubierta de hormigón. El revestimiento de oficina claro se estima para representar ese tono en lugar del vidrio oscuro por defecto. Los huecos, la piedra y los equipos técnicos siguen sin verificar.

## Error por banda

Celdas de un metro, mediana de retornos por celda y separación par/impar de casillas para ajustar y comprobar. Los grupos tienen correlación espacial. En Berlín el volumen completo reutiliza la misma fuente municipal del ajuste. En Nueva York la altura municipal es independiente del LiDAR. El sesgo en columnas sobre la muestra reservada de Nueva York pasa de +11,84 % a −3,07 %. [Datos completos de cotas, áreas, volúmenes y errores](evaluation.json).

| Lugar | Cota previa → ajustada (m) | Celdas reservadas | Error medio absoluto antes → después (m) |
|---|---:|---:|---:|
| Berlín | 26,54 → 23,83 | 94 | 2,71 → 0,06 |
| | 30,96 → 29,16 | 344 | 2,30 → 0,50 |
| | 39,81 → 35,58 | 180 | 3,62 → 0,75 |
| | 57,50 → 50,82 | 107 | 6,90 → 0,22 |
| | 66,35 → 57,33 | 145 | 8,95 → 0,56 |
| | 97,31 → 82,69 | 69 | 14,99 → 0,37 |
| | 106,15 → 89,70 | 22 | 15,98 → 0,48 |
| | 115 → 96,72 | 343 | 18,94 → 2,03 |
| **Berlín** | **Todas** | **1304** | **8,91 → 0,88** |
| Nueva York | 25 → 25,52 | 60 | 6,95 → 6,46 |
| | 29 → 36,01 | 82 | 33,13 → 26,31 |
| | 138 → 115,97 | 336 | 20,95 → 3,55 |
| | 149 → 129,45 | 301 | 20,46 → 1,00 |
| **Nueva York** | **Todas** | **779** | **20,96 → 5,19** |

## Coste y reproducción

Godot 4.5.1 Forward+ Vulkan en Mesa llvmpipe. Las dos cámaras dieron las mismas llamadas de dibujo por escena. Se cuenta el GLB completo con terreno. El control prismático de Lyon coincide byte a byte. No se midieron FPS en GPU física, SMS2 ni Merval.

| Escena | Triángulos | Superficies | Llamadas |
|---|---:|---:|---:|
| Berlín | 5123 → 5705 | 5 → 8 | 7 → 10 |
| Nueva York | 3429 → 3429 | 5 → 6 | 7 → 8 |
| Seattle | 3464 | 5 | 7 |
| Lyon | 4878 | 13 | 16 |

Desde la raíz, descargar primero /tmp/berlinref y preparar /tmp/gproject según el [ensayo inicial](README.md). El ejemplo USGS requiere curl, pyproj, laspy y lazrs. Los extractos OSM son de [colaboradores de OpenStreetMap](https://www.openstreetmap.org/copyright), ODbL 1.0. Las alturas de Berlín proceden de Geoportal Berlin / Gebäudehöhen.

```sh
export PYTHONPATH=.
git worktree add --detach /tmp/prior-code 892393f
PYTHONPATH=/tmp/prior-code python /tmp/prior-code/examples/massing/export.py /tmp/prior50
python examples/massing/download_lidar.py /tmp/cloud.npy
python examples/massing/validate_roofs.py /tmp/berlinref /tmp/cloud.npy /tmp/cal
python - <<'PY'
from examples.massing.export import CASES, export
from pathlib import Path
for key in CASES:
    rules = Path('/tmp/cal') / (key + '.rules.json')
    export(key, Path('/tmp/updated50'), ['--rules', str(rules)] if rules.exists() else [])
PY
cmp /tmp/prior50/swiss.glb /tmp/updated50/swiss.glb
godot --path /tmp/gproject --rendering-method forward_plus --audio-driver Dummy --resolution 680x680 --script "$PWD/examples/massing/check.gd" -- /tmp/prior50/*.glb /tmp/updated50/*.glb
```

### Comprobación temporal de #41

Sobre un worktree separado de 6f8383d con estos cambios locales, se situó la rama de sólidos CityJSON antes de la envolvente OSM en scene.py. El [ensayo de integración](check_lod2.py) requiere esa combinación. La CLI produjo una sola construcción de 7 m en OSM, 6,4 m con el levantamiento de prueba y 6 m con el modelo preciso. El GLB con CityJSON tiene cotas 0, 3 y 6 m incluso con escala 0,1, origen vertical 103 y ajuste activo. El volumen local de 386,9 m³ difiere un 0,75 % de los 384 m³ teóricos por la transformación de planta a coordenadas locales. Es una geometría sintética de control. La rama de este PR no incluye el importador.
