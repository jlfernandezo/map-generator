# Mallas estáticas por sectores en Godot 4.5.1

Con `--instancing`, los sectores de una misma familia de vegetación, mobiliario estático o equipo de azotea reutilizan la definición de malla cuando coinciden las primitivas, sus materiales y su orden. La lista explícita `STATIC_INSTANCE_FAMILIES` en [gltf.py](../../mapgen/gltf.py) excluye semáforos, barcos, tráfico, peatones y sombras de contacto. Antes compartían los accesores binarios, pero Godot creaba un ArrayMesh por sector. Cada sector conserva su MultiMesh, caja de descarte, transformaciones y reglas de visibilidad y sombras. El recurso toma el nombre del primer sector. Para identificar un sector usa el nombre del nodo. Si necesitas editar la geometría de un solo sector, duplica primero el recurso compartido.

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

## Prueba de extremo a extremo con vegetación (5720747)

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

## Dos corredores urbanos con geometría de OpenStreetMap

Se usaron extractos de [Valparaíso](https://api.openstreetmap.org/api/0.6/map.json?bbox=-71.627144,-33.043314,-71.621431,-33.038416) y [Santiago](https://api.openstreetmap.org/api/0.6/map.json?bbox=-70.747193,-33.484013,-70.742150,-33.478674), © colaboradores de [OpenStreetMap](https://www.openstreetmap.org/copyright), ODbL 1.0. Se tomaron 360 m desde el metro 100 del trazado Puerto–Limache y desde el metro 3500 de la Línea 5. El generador incluyó 41 edificios y 56 vías en Valparaíso, 4 edificios y 88 vías en Santiago. El relieve es plano y las texturas procedurales. Se mantuvo la semilla predeterminada 1. El adaptador local reconstruye las geometrías de vías y miembros disponibles del extracto y fija CL como país. Las consultas suplementarias, fotos y huellas externas quedan desactivadas o sin red. No se distribuyen datos urbanos en este repositorio.

Usa el directorio temporal y la revisión base de la primera prueba. Descarga una vez cada extracto y conserva el archivo para repetir las comparaciones, ya que la API cambia con el tiempo. El script imprime la dirección de descarga si falta el archivo.

```sh
for city in valparaiso santiago; do
  src="$work/$city.json"
  if [ ! -f "$src" ]; then
    url=$(PYTHONPATH=. python docs/godot/tests/sector_city.py "$city" "$src" "$work/base-$city")
    curl -fsSL "$url" -o "$src"
  fi
  PYTHONPATH="$work" python docs/godot/tests/sector_city.py "$city" "$src" "$work/base-$city"
  PYTHONPATH=. python docs/godot/tests/sector_city.py "$city" "$src" "$work/current-$city"
  PYTHONPATH=. python docs/godot/tests/sector_city.py --compare "$work/base-$city" "$work/current-$city"
  a="$work/base-$city/parte_000.glb"
  b="$work/current-$city/parte_000.glb"
  godot --path docs/godot --resolution 320x180 --rendering-method forward_plus \
    --audio-driver Dummy --disable-vsync --script tests/sector_bench.gd \
    -- "$a" "$b" "$b" "$a" --audit
done
```

SHA-256 de los extractos usados

- Valparaíso `e208cf418e49f4fb5ebcaa4ffbe13e5d2790498de1fd7fae9e4f5ce14d8913d2`
- Santiago `6884e7f04c5fb3985efeb0d5661bae86361ea1056e8d6b066903a649594d2da9`

| Ciudad | Sectores / copias | Mallas base → solo vegetación → actual | GLB en bytes, base → actual | Buffers instanciados en bytes, base → actual | Escena importada .scn en bytes, base → actual |
|---|---:|---:|---:|---:|---:|
| Valparaíso | 64 / 1852 | 64 → 63 → 36 | 4419640 → 4414476 | 397516 → 333900 | 2800922 → 2765170 |
| Santiago | 84 / 740 | 84 → 69 → 48 | 4783672 → 4775920 | 297352 → 180740 | 2819330 → 2744429 |

Los tamaños de GLB y escena importada son de disco. Los buffers estimados incluyen 88896 y 35520 bytes de transformaciones respectivamente. El ahorro proviene de compartir la geometría. En Valparaíso las 23 mallas de equipos de azotea se redujeron a 7 y las 7 de faroles a 2. En Santiago se conservaron tres modelos de faroles para 12 sectores.

### Controles de equivalencia

- Los bloques binarios, las texturas y los GLB lejanos coincidieron. También coincidió el JSON al sustituir cada índice de malla por su lista ordenada de primitivas. Se conservaron en Valparaíso 59 materiales opacos, 8 con mezcla y 6 con recorte alfa. En Santiago se conservaron 42, 9 y 4.
- Con `--audit` hay luz direccional con sombras a 100 m. Compara las firmas `sector_state` (rutas, transformaciones, AABB, distancias, márgenes, sombras, sesgo LOD y materiales), `frames` (contadores visibles y sombras de los 100 cuadros) y `pixels` (cuadros 0, 25, 50, 75 y 99). Todas coincidieron por ciudad en la misma máquina. Los contadores no identifican por sí solos cada objeto descartado. La comparación de píxeles depende del controlador y la versión del motor.
- Para comprobar el importador, copia las dos carpetas de cada ciudad a un proyecto de prueba con el complemento activo y copia allí `tests/sector_import.gd`. Ejecuta `godot --headless --import` y luego `godot --headless --script sector_import.gd -- res://base-santiago/parte_000.glb res://current-santiago/parte_000.glb`. Repite para Valparaíso. Coincidieron geometría, materiales comprobados, sombras, visibilidad y datos LOD de 144 nodos en Santiago y 121 en Valparaíso, con 22 y 41 superficies con LOD respectivamente. Esta prueba lee el formato interno de ArrayMesh de Godot 4.5.1.

### Presupuesto y variación de tiempos

El límite funcional para estas escenas es conservar la geometría, las poses y los contadores por cuadro de la base con menos memoria de malla. Las cifras de CPU son muestras del viewport en milisegundos bajo Vulkan por software. Se recorrió cada ciudad en orden base, cambio, cambio, base. Cada celda recoge p50/p95 de 100 cuadros tras 20 de calentamiento. Las llamadas y triángulos medios del pase visible coinciden en las cuatro pasadas.

| Ciudad | Llamadas | Triángulos | Base 1 | Cambio 1 | Cambio 2 | Base 2 |
|---|---:|---:|---:|---:|---:|---:|
| Valparaíso | 136,27 | 82112,21 | 0,535/0,771 | 0,566/0,855 | 0,540/0,819 | 0,527/0,984 |
| Santiago | 133,47 | 99856,93 | 0,490/0,614 | 0,474/0,571 | 0,472/0,626 | 0,486/0,615 |

En una prueba separada de carga sin renderizado se midió desde `GLTFDocument.append_from_file` hasta completar `generate_scene` con la extensión registrada. Se liberó la escena y se esperó un cuadro entre muestras. Tras cuatro calentamientos se alternó el orden por pares durante 60 mediciones por versión y ciudad en un núcleo. En Santiago el tiempo de pared p50/p95 pasó de 192,835/251,104 a 188,532/258,747 ms. En Valparaíso pasó de 365,993/539,069 a 368,029/519,649 ms.

Hay menos memoria de malla en ambas ciudades. En Valparaíso la mediana de CPU por cuadro subió entre 0,005 y 0,039 ms según la pasada y en Santiago bajó entre 0,012 y 0,018 ms. Los percentiles altos se movieron en ambas direcciones. Con estas mediciones no se puede garantizar que la latencia se mantenga en todos los equipos. Si el presupuesto exige cero aumento, valida primero en la GPU y CPU de destino con los tiempos del juego.
