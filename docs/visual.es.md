# Vehículos, agua y puertos

[English](visual.md) · Español

La web y el panel de Godot abren en **Medio**. Al omitir `--visual`, la CLI respeta las reglas configuradas. Activa `--traffic` o `--parked-cars` para poblar las calles. Los modelos propios de `--models` tienen prioridad.

| Perfil | Autos | Agua y puerto |
| --- | --- | --- |
| `low` | Flota liviana | Material común y geometría básica |
| `medium` | Flota estándar | Material común y geometría básica |
| `high` | Carrocerías por secciones, ruedas de 20 lados y ópticas independientes | Agua por entorno, cascos por secciones, terminal y maquinaria |
| `ultra` | Ruedas de 24 lados, vidrio translúcido, butacas, tablero y volante | Más secciones en mercantes, escaleras y barandas de grúa más densas |

En Alto y Ultra, el complemento de Godot cambia a la flota estándar a 38 m del centro de cada grupo, con 2 m de histéresis. Los grupos abarcan hasta 36 m por eje. El visor web oculta las copias lejanas. En otros motores, aplica los límites de `extras.mapgen_range_begin` y `extras.mapgen_range` para evitar dibujar ambos niveles. Con `--instancing` se comparten geometría y transformaciones. El importador debe admitir `EXT_mesh_gpu_instancing`.

## Comparaciones de modelos

Medio a la izquierda y Ultra a la derecha. Los dos primeros pares son escenas de prueba en Blender y el tercero usa el mapa de Valparaíso.

![Autos](visual-cars.jpg)

![Granelero y grúa](visual-ship.jpg)

![Terminal de Valparaíso](visual-port.jpg)

## Reproducir el piloto

Guarda las reglas para omitir logos en `pilot.json`. Usa la misma caché para todas las generaciones. Si faltan datos náuticos opcionales, ejecuta Alto una vez con conexión.

```json
{"shop_signs":{"logos":false},"station_signs":{"logos":false}}
```

```sh
mapgen generate -33.0338 -71.631 --radius 480 --traffic --parked-cars --no-photos --no-ml-buildings --no-landmarks --no-download-textures --instancing --rules pilot.json --visual medium -o medium.glb
mapgen generate -33.0338 -71.631 --radius 480 --traffic --parked-cars --no-photos --no-ml-buildings --no-landmarks --no-download-textures --instancing --rules pilot.json --visual high --offline -o high.glb
mapgen generate -33.0338 -71.631 --radius 480 --traffic --parked-cars --no-photos --no-ml-buildings --no-landmarks --no-download-textures --instancing --rules pilot.json --visual ultra --offline -o ultra.glb
```

Cada celda indica bytes del GLB y triángulos con copias, incluidos ambos niveles de detalle. Godot dibuja un nivel por grupo. Los tres primeros casos usan 630 vehículos y un radio de 480 m en Valparaíso. Las otras filas usan los recortes de las pruebas mundiales con las mismas exclusiones del piloto y sin tráfico añadido. La base es `e428236`. Los datos públicos pueden cambiar.

| Escena | Antes | Después |
| --- | ---: | ---: |
| Medium | 48 642 880 / 1 159 025 | 45 843 656 / 1 135 075 |
| High | 54 528 132 / 2 231 925 | 48 970 884 / 2 386 829 |
| Ultra | 57 142 572 / 2 525 105 | 50 527 532 / 2 680 009 |
| Dubai | 14 758 232 / 428 357 | 9 036 472 / 211 203 |
| Cairo | 28 522 504 / 505 632 | 27 121 832 / 472 949 |
| Valparaíso | 37 779 408 / 594 950 | 37 656 140 / 590 286 |
| Zermatt | 35 261 540 / 809 873 | 35 261 540 / 809 873 |

La fila de El Cairo corresponde al ensayo anterior del plano global. La versión actual de `terrain.flatten.street_plane` compara cada manzana con sus calles cercanas y está activa por defecto. En la prueba con las mismas huellas de edificios, El Cairo pasó de 45 a 26 edificios escalonados. En el sector mixto de Valparaíso se conservaron los 621 edificios y las alturas media y máxima de 14,22 y 80,89 m.

## Agua en Godot

[Ondas Gerstner, controles de calidad y muestreo para barcos](gerstner.md)

Actualiza la carpeta completa `docs/godot/addons/mapgen`, activa el complemento y reimporta los GLB. Alto y Ultra usan franjas de 14 m con color por vértice y ondas sincronizadas entre tipos de agua quieta. Forward+ agrega Fresnel, opacidad por profundidad y espuma de contacto. Mobile y Compatibility usan opacidad fija de 0,9 sin leer la profundidad. El agua se dibuja con prioridad 0 y el suelo blando con −1. Sin niveles de agua (`--no-level-water`) se conserva el material estándar. El visor web pausa las ondas al ocultarse, con movimiento reducido o con `?hq=0`.

## Mediciones en Godot

Godot 4.7.2 Forward+, 640 × 360, 6 cuadros de calentamiento y 20 medidos. Renderizado por CPU con llvmpipe. Las cifras varían con la carga y no representan el rendimiento de una GPU.

| Calle con tránsito | FPS antes | FPS después |
| --- | ---: | ---: |
| Medium | 6.79 | 5.41 |
| High | 5.40 | 8.02 |
| Ultra | 3.53 | 8.28 |

En el piloto, la revisión automática registró los mismos 7 errores y 121 avisos en la base y en el PR, principalmente por superposiciones de edificios con calles y veredas.

En Alto se comparó el mismo GLB con el material estándar y con el shader del complemento. Las variaciones de estas muestras cortas no permiten concluir que el shader acelere el renderizado.

| Vista | FPS estándar | FPS con shader |
| --- | ---: | ---: |
| Puerto | 6,74 | 7,29 |
| Costa | 10,62 | 10,50 |

## Comparaciones en Godot

Base a la izquierda y cambios a la derecha, con la misma cámara en cada par. Calle, puerto y costa usan Alto.

![Calle](visual/street.jpg)

![Puerto](visual/port.jpg)

![Costa](visual/coast.jpg)

![Dubái desde arriba](visual/dubai-air.jpg)

![Dubái desde el suelo](visual/dubai-ground.jpg)

![El Cairo](visual/cairo.jpg)

![Valparaíso](visual/valparaiso.jpg)

![Zermatt](visual/alps.jpg)

## Alcance

- El modelo detallado cubre sedán, hatchback, SUV, pickup y taxi. Se mantienen las versiones existentes de bus, moto, furgón y camión. En Ultra, la ubicación del volante sigue el sentido de tránsito configurado o deducido del país, tanto en autos estacionados como en circulación. Las patentes son ilustrativas.
- Los barcos se clasifican por proporciones, color y brillo. Las variantes de remolcador, pesquero, yate, petrolero y crucero son estimaciones. La posición de las grúas se ajusta cuando se observan dos bandas de contraste sobre el agua. Sin evidencia se conserva el espaciado configurado. Se descartan apoyos fuera del mapa o en el agua.
- Los patios alternan contenedores de 20 y 40 pies y de altura estándar o alta. La maquinaria se ubica en espacios disponibles. La distribución, la altura del terreno y los amarres dependen de las fuentes disponibles.

Datos cartográficos de [OpenStreetMap y sus colaboradores](https://www.openstreetmap.org/copyright).

## Relieve local

A la izquierda se ve la corrección apagada y a la derecha el ajuste local. Las dos versiones usan la misma cámara en Godot 4.7.2 Forward+, la misma caché y las opciones de la batería mundial. El conteo de edificios incluye los fragmentos generados al escalonar una planta.

| Vista | Antes y después | MB del GLB | Triángulos |
|---|---|---:|---:|
| Plan y cerros | ![Puerto y cerros](relieve-mixto.jpg) | 50,81 → 50,81 | 1.435.095 → 1.435.095 |
| Centro urbano | ![Manzanas de El Cairo](relieve-manzanas.jpg) | 37,58 → 37,17 | 509.894 → 500.997 |

El puerto conserva 82 edificios escalonados. En El Cairo quedan 196 volúmenes en vez de 228 porque se dividieron menos plantas. El ajuste es conservador si las calles no cierran la manzana o faltan datos.

Los otros dos controles conservan las mismas cotas en las dos versiones. Las cotas son relativas al origen de cada mapa.

| Control | Antes y después | Mínima / media / máxima (m) | MB del GLB | Triángulos |
|---|---|---:|---:|---:|
| Valparaíso, cerros | ![Cerros](relieve-valparaiso-cerros.jpg) | −38,11 / −5,25 / 42,15 | 50,15 | 636.733 |
| Alpes, Zermatt | ![Ladera alpina](relieve-alps.jpg) | −196,07 / 17,83 / 157,65 | 40,91 | 809.873 |
