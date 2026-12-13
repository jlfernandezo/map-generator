# Vehículos, agua y puertos

La web y el panel de Godot abren en **Medio**, que genera lo mismo que la CLI sin `--visual`. Alto y Ultra suman detalle y peso: en un puerto de 450 m de radio, el GLB crece cerca de un 12 % y un 17 %, y los autos tienen hasta siete veces más triángulos. Activa **Tráfico** o **Autos estacionados** para poblar las calles. La CLI conserva las reglas anteriores si se omite `--visual`. Los modelos de `--models` siguen teniendo prioridad.

| Perfil | Autos | Agua y puerto |
| --- | --- | --- |
| `low` | Flota liviana | Material común y geometría básica |
| `medium` | Flota estándar | Material común y geometría básica |
| `high` | Carrocerías por secciones, ruedas de 20 lados y ópticas independientes | Agua por entorno, cascos por secciones, terminal y maquinaria |
| `ultra` | Ruedas de 24 lados, vidrio translúcido, butacas, tablero y volante | Más secciones en mercantes, escaleras y barandas de grúa más densas |

Los perfiles se eligen al generar. El motor sigue controlando sus propios niveles de detalle y el complemento conserva las distancias de visibilidad. En mapas poblados conviene activar `--instancing` y usar el complemento de Godot. Otros importadores requieren soporte para `EXT_mesh_gpu_instancing`. En la exportación con instancias, los grupos espaciales comparten los datos geométricos y conservan sus transformaciones.

## Comparaciones

Izquierda en Medio y derecha en Ultra. Renders estáticos en Blender con la misma cámara en cada par. Los dos primeros pares aíslan los modelos procedurales en escenas de prueba. El último corresponde al mapa generado con los datos de Valparaíso.

![Sedán, SUV y otros vehículos](visual-cars.jpg)

![Granelero y grúa de muelle](visual-ship.jpg)

![Terminal de Valparaíso](visual-port.jpg)

Datos cartográficos de [OpenStreetMap y sus colaboradores](https://www.openstreetmap.org/copyright). Las formas y colores inferidos desde imágenes de referencia son aproximaciones.

## Reproducir el piloto

Guardar en `pilot.json` las reglas para omitir la búsqueda de logos.

```json
{"shop_signs":{"logos":false},"station_signs":{"logos":false}}
```

```sh
mapgen generate -33.0338 -71.631 --radius 480 --traffic --parked-cars --no-photos --no-ml-buildings --no-landmarks --no-download-textures --instancing --rules pilot.json --visual medium -o medium.glb
mapgen generate -33.0338 -71.631 --radius 480 --traffic --parked-cars --no-photos --no-ml-buildings --no-landmarks --no-download-textures --instancing --rules pilot.json --visual ultra --offline -o ultra.glb
```

Resultados con la misma caché en las dos ejecuciones, radio de 480 m y 630 vehículos. Los datos de origen pueden cambiar.

| Métrica | Medio | Ultra |
| --- | ---: | ---: |
| GLB, bytes | 48 642 880 | 57 142 572 |
| Triángulos con copias | 1 159 025 | 2 525 105 |
| Barcos / pilas de contenedores / grúas STS | 7 / 398 / 8 | 7 / 398 / 8 |
| Tractores / grúas horquilla / torres / pórticos de patio | 0 / 0 / 0 / 0 | 6 / 6 / 6 / 3 |

El tamaño creció un 17,5 %. La carga de geometría visible depende de la cámara. No se midieron FPS. El control automático encontró en ambos perfiles los mismos conteos de problemas del mapa, 7 errores y 121 avisos, principalmente calles y veredas tapadas por edificios. Ver `quality.findings` del JSON.

## Agua y compatibilidad

Actualizar toda la carpeta `docs/godot/addons/mapgen`, activar el complemento y reimportar los GLB. En Alto y Ultra el nodo Water conserva superficies PBR independientes. En el visor web, la animación se pausa si la vista está oculta, se pide movimiento reducido o se utiliza `?hq=0`. El complemento de importación de Godot agrega dos capas de ondas, Fresnel, transparencia según profundidad y espuma de contacto. La dirección de deriva es estilizada. La profundidad depende de la geometría visible tras la superficie. Sin niveles de agua (`--no-level-water`) se conserva el material estándar.

## Alcance

- El modelo detallado cubre sedán, hatchback, SUV, pickup y taxi. Se mantienen las versiones existentes de bus, moto, furgón y camión. En Ultra, la ubicación del volante sigue el sentido de tránsito configurado o deducido del país, tanto en autos estacionados como en circulación. Las patentes son ilustrativas.
- Los barcos se clasifican por proporciones, color y brillo. Las variantes de remolcador, pesquero, yate, petrolero y crucero son estimaciones. La posición de las grúas se ajusta cuando se observan dos bandas de contraste sobre el agua. Sin evidencia se conserva el espaciado configurado. Se descartan apoyos fuera del mapa o en el agua.
- Los patios alternan contenedores de 20 y 40 pies y de altura estándar o alta. La maquinaria se ubica en espacios disponibles. La distribución, la altura del terreno y los amarres dependen de las fuentes disponibles.
