# Verificación de la integración de #31

[Comparativas y fuentes](README.md) · [Datos por toma y cámara](metrics.json)

Cada celda va de main 2d6a405 a la propuesta. Se usaron las mismas consultas, terreno, tráfico y peatones. La generación de informes de imagen es opcional y previa al CLI. Las entradas de esta comparación no usan las correspondencias manuales de `--assisted`.

## Geometría

| Escena | Partes OSM con altura | Cima OSM (m) | Cima del recorte local (m) | IoU de elevación |
|---|---:|---:|---:|---:|
| Peyrou | 4 | 17.5 | 19.004 → 17.504 | 0.9101 → 0.9879 |
| Saint-Martin | 10 | 18.0 | 19.749 → 17.999 | 0.8768 → 0.964 |
| Saint-Denis | 3 | 25.0 | 25.003 → 24.999 | 0.9966 → 0.96 |
| Brandeburgo | 23 | 20.0 | 20.277 → 21.968 | 0.9066 → 0.8996 |

Se rasteriza a 5 cm por píxel el alzado de los intervalos de las partes de OSM y se compara con la proyección de triángulos del GLB por material y recorte espacial. Se mide consistencia con la entrada. No es validación fotogramétrica independiente. El recorte admite hasta 2 m adicionales sobre la cota superior, incluye detalles próximos y usa el origen local del terreno. En Brandeburgo trunca la escultura. Midiendo por separado los vértices de BuildingTrim dentro de ±9 m de ambos ejes del origen se llega a 26,493 m locales, 25,80 m descontando la base de 0,693 m. Queda 0,20 m por debajo de la referencia de 26 m. La menor IoU de Brandeburgo y Saint-Denis limita cualquier conclusión global.

En Ñuñoa, Iconic llega a 34,07 m locales sobre un datum de unos 2,07 m. La medición excluye mástiles. En Río se conserva la altura estimada del estadio de main. La inspección de Iconic, IconicMetal y Survey no encontró triángulos colapsados ni normales opuestas en la primera esquina. Se mide solape coplanar en la tapa más alta por material. Río mantiene 0,204 m² en ambas versiones. No se certifica estanqueidad ni ausencia de intersecciones internas. No hubo centros de árbol dentro de los polígonos evaluados. El ensayo no descarta cruces de copas con fachadas.

## Coste de los barrios completos

| Escena | Triángulos | Materiales | Primitivas | PBR | Árboles | Llamadas | CPU (ms) | Generación (s) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Peyrou | 216774 → 222296 | 83 → 84 | 252 → 258 | 40 | 53 | 181 | 0.03 → 0.029 | 61.7 → 148.6 |
| Saint-Martin | 188136 → 190952 | 80 → 81 | 289 → 290 | 35 | 36 | 203 → 204 | 0.027 → 0.031 | 58.4 → 142.7 |
| Saint-Denis | 166032 → 166400 | 78 → 79 | 209 → 210 | 32 | 10 | 173 → 174 | 0.024 → 0.03 | 163.3 → 153.2 |
| Brandeburgo | 688092 → 682474 | 97 | 1303 | 44 → 43 | 552 | 883 → 881 | 0.041 → 0.033 | 122.7 → 213.4 |
| Ñuñoa | 737275 → 739953 | 82 | 1031 | 40 | 399 | 891 | 0.037 → 0.04 | 152.8 → 321.6 |
| Maracaná | 777708 | 93 | 1371 | 39 | 355 | 1174 | 0.043 → 0.038 | 219.7 → 272.8 |

Godot 4.5.1 oficial en Linux, Forward+ con Vulkan llvmpipe LLVM 19.1.7. Máximo entre cámaras de la mediana de cinco cuadros tras cuatro de calentamiento. CPU mide preparación del cuadro, sin tiempo de GPU. Generación es tiempo de pared observado con caché y carga concurrente variable, sin inferir aceleración. PBR cuenta los materiales usados con mapas de normales, oclusión y metal/rugosidad según #47. Berlín pierde un material de cubierta de ese tipo. La piedra procedural usa factores y color de vértice. Estos datos no acreditan rendimiento de una GPU dedicada.

## Reproducción en Bash

Con dependencias del proyecto, OpenCV y Godot 4.5.1 en una sesión gráfica. Las fuentes públicas cambian. Se comparte la caché entre control y propuesta. Se debe ejecutar el control desde su propio directorio porque el subproceso invoca el paquete con `-m`.

```bash
export PYTHONPATH=. GODOT=/ruta/Godot_v4.5.1-stable_linux.x86_64
git worktree add --detach /tmp/control 2d6a405
python examples/landmark_panoramas.py /tmp/views /tmp/cache --measure-only
driver=$PWD/examples/landmark_districts.py
(cd /tmp/control && python "$driver" /tmp/base /tmp/cache mtp mart den cl ber rio)
python "$driver" /tmp/fix /tmp/cache mtp mart den cl ber rio --reports=/tmp/views
models=(/tmp/{base,fix}/{mtp,mart,den,cl,ber,rio}.glb)
python examples/landmark_replay.py /tmp/views "${models[@]}"
python examples/landmark_checks.py /tmp/cache "${models[@]}"
```

La primera ejecución de QA en frío superó el límite de 150 s. Se ejecutó el mismo inspector directamente, sin ese límite. El control de QA se repitió con éxito con el ejecutor estándar y la caché caliente. Para repetirlo después de generar los GLB y definir `models` como arriba se puede usar este bloque.

```bash
python examples/landmark_replay.py --plan-only /tmp/views "${models[@]}"
mkdir -p /tmp/landmark-project
echo config_version=5 >/tmp/landmark-project/project.godot
for f in "${models[@]}"; do
  "$GODOT" --path /tmp/landmark-project --audio-driver Dummy --fixed-fps 60 --rendering-method forward_plus --resolution 480x270 --disable-vsync --script "$PWD/examples/qa/inspect_scene.gd" -- "$f" "${f%.glb}.qa" render
done
python examples/landmark_checks.py /tmp/cache "${models[@]}"
```

Huellas SHA-256 de las respuestas OSM usadas para ambas versiones

```
mtp 6cadc95c6b4e3f5a79007c3f31092a2013d803e5f0a4a4d5fa49884b6441b7cd
mart 18af0ecbe198f07611f3b8a148285b469804d55db5f66fdb80d95bf777e8e50d
den 3f1adb268facbe5a01b599f82504e6dad04e7f0d162090a95d9c36184536451e
ber 7ce32d7dfdbfe1c58cb375ce53d4abb60884516dad0a5d60b508a82765b667e9
cl a0cd138f19f00fc5da4d82bc3911c20f150125f626725909c236e8e9f918a366
rio 34b58d223df06dbfe566766ccea24c98d8443021eac768edce6824b10e406ab1
```

## Corredor y capas compartidas

Para el ensayo offline se reutilizó el recorte de Montpellier. El bloque prepara el caché de consultas por tramo con la misma respuesta OSM y supone que ya se generaron las escenas anteriores.

```bash
PYTHONPATH=.:examples python - <<'PY'
from pathlib import Path
import json
from landmark_districts import SITES, WINDOWS, neighbourhood, window
from mapgen import corridor, osm, extras
from mapgen.fetch import Fetcher
SITES["mtp"] = window(*WINDOWS["mtp"])
cache = Path("/tmp/cache")
path = Path("/tmp/route31.json")
path.write_text("[[43.61117,3.87197],[43.61106,3.87322]]")
layout = corridor.plan(corridor.read_path(path), width=35)
store = Fetcher(cache / "tiles")
data = json.dumps({"elements": neighbourhood(cache, "mtp")}).encode()
for piece in layout.parts:
    proj = corridor.Shifted(*layout.origin, *piece.centre)
    s, w = proj.to_geo(-piece.radius, -piece.radius)
    n, e = proj.to_geo(piece.radius, piece.radius)
    fmt = {k: f"{v:.6f}" for k, v in dict(s=s,w=w,n=n,e=e,lat=(s+n)/2,lon=(w+e)/2).items()}
    for query in [osm.QUERY, extras.DETAILS_QUERY]:
        store._write_cache("overpass:" + query.format(**fmt), data)
PY
python -m mapgen corridor --path /tmp/route31.json --corridor-width 35 --cache-dir /tmp/cache/tiles --offline --no-photos --no-ml-buildings --no-download-textures --visual low --texture-size 256 --rules /tmp/views/mtp.rules.json -o /tmp/corr31
```

Se generaron un tramo y su LOD con terreno local, 55.980 triángulos en el tramo, 26 árboles y 8.666.743 bytes en el directorio, en 146,5 s. El relieve lejano opcional no estaba en caché. La escena de control de #47 pasó la revisión del inspector sin diferencias de referencia exigidas, con 13.936 triángulos, 27 a 29 llamadas y 20 sondas de gálibo sin obstrucciones. La calzada estaba a 0,050 m y ambos carriles a 0,102 m. El ayudante de rutas de Godot se ejecutó por separado. No se ejecutaron SMS2 ni Merval.

## Regresión y entrega a QA

La suite completa iniciada en f31f9b4 pasó en Linux con 1.391 aprobadas, 22 omitidas y cinco avisos de dependencias en 860,23 s. Quedaron fuera las 21 pruebas de red de MAPGEN_WORLD y el ayudante de Godot, que pasó después por separado. Tras añadir la abstención por mástil aislado y su prueba pasaron 121 controles específicos. La suite completa no se volvió a ejecutar en esa última revisión. Antes de integrar hay que validar el SHA publicado tanto en Linux como en Windows.

```bash
python -m pytest -q -n 4 --dist worksteal --durations=10
MAPGEN_GODOT="$GODOT" python -m pytest -q tests/test_datos.py::test_godot_helper_finds_the_same_routes
python -m pytest -q tests/test_landmark*.py tests/test_citymodel.py tests/test_massing*.py tests/test_iconic.py tests/test_typology.py
python examples/qa/run.py render /tmp/landmark-qa
```
