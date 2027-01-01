# Casas bajas y medianeras

[Segunda revisión con fotos por huella, accesos y vistas desde la calle](barrio/README.md).

Las imágenes son renders de Map Generator con huellas reales de [OpenStreetMap](https://www.openstreetmap.org/copyright) © sus colaboradores, ODbL. Cada pareja usa la misma cámara ortográfica, luz, resolución (768 × 512) y recorte. La columna izquierda corresponde a `4f2475f`. Las fotos públicas enlazadas sirven de contexto barrial. No se incorporaron fotos al modelo ni se estableció una correspondencia fotográfica por dirección.

| Antes | Después |
|---|---|
| ![Ñuñoa base](nunoa-antes.jpg) | ![Ñuñoa con cubiertas inclinadas](nunoa-despues.jpg) |
| ![Liverpool base](anfield-antes.jpg) | ![Liverpool con hileras](anfield-despues.jpg) |
| ![Sídney base](sydney-antes.jpg) | ![Sídney con hileras](sydney-despues.jpg) |

## Qué se puede verificar

* **[Ñuñoa, Santiago](https://www.openstreetmap.org/#map=19/-33.448561/-70.588462)**. Entre las 24 huellas residenciales elegibles que tocan el cuadro, 17 indican pisos y 17 forma de techo. La [casa de 88,9 m² en planta](https://www.openstreetmap.org/way/659809110) indica dos pisos, cuatro aguas y cero pisos bajo cubierta. Ahora se distingue el volumen del techo, mientras la [vecina de 130,2 m²](https://www.openstreetmap.org/way/659809133) conserva la cubierta plana. [Referencia de pareada en el sector](https://www.mandaat.cl/es/compra-arrienda/residencial/santiago/garc%C3%ADa-moreno/648bbd6f2dccca6648bc2d9d).
* **[Anfield, Liverpool](https://www.openstreetmap.org/#map=19/53.426/-2.955292)**. Las [dos](https://www.openstreetmap.org/way/1472965773) [huellas](https://www.openstreetmap.org/way/1472965772) centrales de 42,3 m² cada una comparten pared. Ninguna de las 138 casas candidatas indica pisos ni forma. Se estiman dos plantas y cumbreras paralelas al frente en las hileras. Mejora la continuidad visible en [la referencia barrial](https://www.creatingasenseofplace.com/place/200/anfield-housing). El acabado claro o rojo de algunas filas sigue siendo una aproximación frente a la pizarra descrita.
* **[Surry Hills, Sídney](https://www.openstreetmap.org/#map=19/-33.88705/151.21325)**. Siete de las 14 casas candidatas indican pisos. Dos tramos de [tres](https://www.openstreetmap.org/way/759558856) y [cuatro](https://www.openstreetmap.org/way/759558862) comparten orientación y acabado. La profundidad variable aún desplaza algunas cumbreras. Las [terrazas del barrio](https://commons.wikimedia.org/wiki/File:Surry_Hills_terrace_001.jpg) muestran detalles de fachada que esta inferencia no reproduce. Cámara desplazada 24 m al oeste y 14 m al sur en ambas versiones.

Las áreas son cálculos sobre polígonos completos en proyección local, no mediciones de terreno. Las candidatas se cuentan antes del corte y del descarte de fragmentos. En las tres muestras faltan alturas métricas y materiales de cubierta para esas casas. Sin imagen satelital ni fotos, los acabados se estimaron. Las escenas aíslan edificios, vías y barreras de OSM, sin relaciones ni relieve. Las calles pueden carecer de contexto, incluido el sentido de circulación.

## Integración

`mapgen/casas.py` trabaja sobre las huellas completas en `scene.generate` antes del recorte. Usa un índice espacial y busca, a 65 m del centro, viviendas del mismo tipo y área comparable. Tres votos explícitos y un acuerdo de al menos 75 % permiten estimar pisos, forma o material. El material local cede ante el color propio o imágenes disponibles. Las estimaciones se mantienen separadas de las etiquetas de entrada. [Los pisos de cubierta](https://wiki.openstreetmap.org/wiki/Key:roof:levels) y [la altura o pendiente](https://wiki.openstreetmap.org/wiki/Key:roof:*) son magnitudes distintas.

Una medianera de al menos 3 m, que cubre al menos el 55 % del ancho menor y concuerda con el eje de la planta y la calle cercana, permite compartir semilla de acabado y orientar techos. Las huellas con patios, usos mixtos o edificios por partes quedan fuera de esta agrupación. No se crean parcelas ni se subdivide una terraza sin datos. Se mantienen las reglas de clima, fachadas, cercos y niveles de detalle del motor. En `frontyards.plan`, un sendero mapeado que llega a la casa puede localizar el portón peatonal del cierre estimado. No identifica la puerta exacta. Esta decisión se probó con geometrías de control.

## Coste de la escena completa

| Escena | Edificios | Casas agrupadas | Triángulos antes → después | Materiales | Superficies Godot | Segundos antes → después |
|---|---:|---:|---:|---:|---:|---:|
| Ñuñoa | 27 | 2 | 22 756 → 22 512 | 36 | 39 | 12,0 → 12,2 |
| Anfield | 137 | 114 | 42 155 → 41 479 | 41 | 51 | 17,4 → 16,4 |
| Surry Hills | 29 | 7 | 16 667 → 16 641 | 46 | 54 | 17,3 → 14,0 |

Materiales y superficies se mantuvieron en cada pareja. Las superficies estiman envíos de dibujo por pasada. No se midieron draw calls de GPU ni FPS en SMS2 o Merval. Tiempos de una ejecución con carga concurrente. Godot 4.7.2 headless cargó los seis GLB y las cuatro teselas de Anfield en ambos niveles. Con `--tiles 110`, el conjunto pasó de 41 479 triángulos y 137 superficies a 20 499 y 67 en LOD lejano.

## Repetir

Desde la raíz, con las dependencias del proyecto, Blender 4.3 y Godot 4. El ejemplo descarga recortes públicos actualizables de la API OSM una vez y guarda una caché aislada. Utilizar una carpeta nueva. Para repetir el ensayo de teselas añadir `--tiles 110` al comando de generación de Anfield y cambiar su salida a un directorio.

```sh
git worktree add --detach /tmp/casas-base 4f2475f
script="$PWD/examples/casas.py"
(cd /tmp/casas-base && PYTHONPATH=. python "$script" /tmp/casas base)
PYTHONPATH=. python examples/casas.py /tmp/casas final
blender -b -t 6 -P examples/casas_render.py -- /tmp/casas/{base,final}/*.glb
echo 'config_version=5' > /tmp/casas/project.godot
godot --headless --path /tmp/casas --script "$PWD/examples/casas_check.gd" -- /tmp/casas/{base,final}/*.glb
python -m pytest -q tests/test_casas.py tests/test_antejardines.py tests/test_techos.py
```
