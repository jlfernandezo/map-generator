# Vegetación por sectores en Godot 4.5.1

Con `--instancing`, los nodos `Trees_*` y `Grass_*` de un GLB reutilizan una definición de malla si coinciden las mismas primitivas, materiales y orden. Antes compartían los accesores binarios, pero Godot creaba un ArrayMesh por sector. Cada sector conserva su MultiMesh, caja de descarte, transformaciones y reglas de visibilidad y sombras. El recurso toma el nombre del primer sector. Para identificar un sector usa el nombre del nodo. Si necesitas editar la geometría de un solo sector, duplica primero el recurso compartido.

Para SMS2 y Merval, activa el complemento de MapGen antes de importar. Genera el corredor con las opciones habituales y `--instancing` en una carpeta nueva, o regenera los tramos con `--restart`. Conserva el origen, el índice `corredor.json`, las texturas y los archivos `.glb.import` junto a sus GLB. Usa el mismo MapgenStreamer. El complemento también lee los GLB anteriores. La reutilización se limita a cada archivo. No cambia el modo predeterminado de mallas fundidas ni se agrupan vehículos, peatones o sus actualizaciones de pose.

## Medición reproducible

Desde la raíz con las dependencias de MapGen instaladas y Godot 4.5.1 en PATH, usa dos directorios nuevos. El mismo generador carga primero el exportador de la revisión base y luego el actual.

```sh
work=$(mktemp -d)
git archive c0a1646435fb3512a4e8a44e204f35c8d63f5713 mapgen | tar -x -C "$work"
PYTHONPATH="$work" python docs/godot/tests/sector_fixture.py "$work/base"
PYTHONPATH=. python docs/godot/tests/sector_fixture.py "$work/current"
for scene in dense rail; do
  for version in base current; do
    godot --path docs/godot --resolution 320x180 --rendering-method forward_plus \
      --audio-driver Dummy --disable-vsync --script tests/sector_bench.gd -- "$work/$version/$scene.glb"
  done
done
```

Semilla 42. Cámara a 3 m de altura, plano lejano a 180 m, 20 cuadros de calentamiento y 100 posiciones cada 20 m sobre los primeros 2 km de [Puerto–Limache](../ejemplos/metro_valparaiso.geojson) (© colaboradores de [OpenStreetMap](https://www.openstreetmap.org/copyright), ODbL, relación 7114437). Se aísla el coste de la vegetación con un modelo procedural de 80 triángulos y una superficie. El escenario ferroviario sitúa 1.000 copias a 6–40 m del trazado y el denso 12.000 a 6–300 m. El entorno es sintético. No incluye el resto de la ciudad ni simula el juego completo.

Vulkan Forward+ con llvmpipe LLVM 19.1.7 en CPU, dos pasadas en orden inverso. Tiempos de CPU del viewport en ms (p50/p95 por pasada). Medias por cuadro de llamadas y triángulos del pase visible. La última columna estima bytes de buffers de geometría y transformaciones combinados.

| Escena | Versión | Mallas / sectores | Llamadas | Triángulos | CPU 1 | CPU 2 | Bytes |
|---|---|---:|---:|---:|---:|---:|---:|
| Densa | Base | 120 / 120 | 12,04 | 103567,2 | 0,171/0,284 | 0,209/0,264 | 734400 |
| Densa | Actual | 1 / 120 | 12,04 | 103567,2 | 0,157/0,195 | 0,144/0,205 | 577320 |
| Tren | Base | 18 / 18 | 2,71 | 12151,2 | 0,078/0,120 | 0,090/0,129 | 71760 |
| Tren | Actual | 1 / 18 | 2,71 | 12151,2 | 0,084/0,135 | 0,072/0,118 | 49320 |

El viewport informó 12,04 y 2,71 objetos visibles respectivamente en ambas versiones. Con una superficie por sector se descartó en promedio el 90,0 % y el 84,9 % de sectores. Para reproducir el resultado exige las mismas copias, sectores, llamadas y triángulos, con una sola malla por modelo. Cambiar el tamaño de sector alteraría este equilibrio.

La estimación de VRAM suma los strides que informa Godot por vértice, índices de 16 bits y 48 bytes por transformación 3D. Excluye alineación, texturas, sombras, buffers auxiliares y memoria del controlador. El ahorro calculado es de 157080 y 22440 bytes. Los tiempos dependen de la carga del host. No establecen FPS ni un presupuesto de GPU física. Antes de adoptar un presupuesto de cuadro en SMS2/Merval, repite en el hardware objetivo con la resolución, las sombras y la distancia del juego.

## Prueba de extremo a extremo

El modo adicional invoca `mapgen corridor` sobre los primeros 20 puntos de la línea (634,4 m) con una respuesta local de Overpass. Incluye una vía ferroviaria, 160 árboles sintéticos, suelo plano y texturas procedurales. El ancho es de 60 m por lado. La cámara recorre el tramo completo en 100 pasos usando el desplazamiento de `corredor.json`.

```sh
PYTHONPATH="$work" python docs/godot/tests/sector_fixture.py "$work/cli-base" --corridor
PYTHONPATH=. python docs/godot/tests/sector_fixture.py "$work/cli-current" --corridor
for version in cli-base cli-current; do
  godot --path docs/godot --resolution 320x180 --rendering-method forward_plus \
    --audio-driver Dummy --disable-vsync --script tests/sector_bench.gd -- "$work/$version/parte_000.glb"
done
```

En una pasada por versión se mantuvieron los 46 MultiMesh con 797 copias, incluidas las 160 de árboles repartidas en 29 sectores. Los recursos de malla de esos MultiMesh bajaron de 46 a 24. Los buffers estimados de esos recursos y transformaciones pasaron de 857760 a 243336 bytes. El GLB completo pasó de 2660392 a 2651728 bytes. El bloque binario fue idéntico y también el JSON una vez resueltas las referencias a mallas por sus primitivas.

En ambas versiones el pase visible del tramo completo promedió 54,37 llamadas y 101186,47 triángulos por cuadro. La CPU p50/p95 fue 0,256/0,378 ms en la base y 0,270/0,347 ms con la reutilización. Aquí hay también mallas convencionales y varias superficies por árbol, por lo que el contador de objetos del viewport no mide sectores visibles. La importación del editor con el complemento activo conservó los 29 sectores de árboles, con 7 mallas distintas.
