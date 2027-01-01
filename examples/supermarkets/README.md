# Supermercados y grandes tiendas independientes

[Ver escenas completas, validación sin anotación y límites de confianza](sites/README.md). La lámina siguiente conserva el ensayo inicial de accesos aislados.
![Huellas OSM con entradas y vistas de la misma cámara](comparison.jpg)

La vista en planta usa el norte arriba. El punto naranja indica una entrada principal cartografiada y el anillo verde el centro generado. Las dos vistas por fila son renders del GLB con la misma cámara ortográfica, iluminación y escala. Se aisló el edificio sobre un plano neutro. Las cuatro entradas quedan en sus fachadas y a menos de 20 cm de las coordenadas OSM en la proyección del modelo. Esa tolerancia prueba la colocación del motor. La precisión topográfica de OSM es desconocida.

## Qué se comprobó

| Local y fuente de la huella | Datos de entrada | Altura estimada antes → ahora | Triángulos antes → ahora | Superficies y materiales antes → ahora |
|---|---|---:|---:|---:|
| [Lider Express, Providencia](https://www.openstreetmap.org/way/171412821) | Un piso, puerta próxima a la esquina | 3,8 → 4,4 m | 189 → 283 | 2 → 5 |
| [Lidl, Londres](https://www.openstreetmap.org/way/35824055) | Dos accesos en tramos cortos, sin pisos | 14,1 → 6,2 m | 1214 → 944 | 5 → 5 |
| [Netto, Berlín](https://www.openstreetmap.org/way/53190801) | Un piso, cubierta plana, entrada y salida separadas | 3,8 → 6,2 m | 455 → 559 | 2 → 5 |

Los JSON conservan la geometría y etiquetas seleccionadas de cada vía y sus nodos de acceso. Datos de [© colaboradores de OpenStreetMap, ODbL 1.0](https://www.openstreetmap.org/copyright) obtenidos por Overpass. Las fichas de [Providencia](https://sucursales.cl/tarjeta-bip/providencia/lider-express-santa-isabel/), [Londres](https://www.lidl.co.uk/s/en-GB/store-finder/london/falcon-lane/) y [Berlín](https://www.netto-online.de/filialen/berlin-moabit/lehrter-strasse-57/7618/) sirven para contrastar ubicación. No se verificaron fotografías específicas de fachada ni alturas medidas de estas sucursales. Los colores, anchos de puerta, vidrio y marquesinas son aproximaciones. El ejemplo offline usa el rotulado de texto de Map Generator. No contiene fotografías ni logos descargados.

Godot 4.7.2 cargó los seis GLB. Se cuentan las superficies, materiales únicos y triángulos de Buildings y Details en cada escena aislada. Cada superficie representa una posible llamada de dibujo por pasada. No se midieron llamadas de GPU, FPS ni la integración en SMS2/Merval. El volumen de la marquesina entra en la malla principal. Marcos, vidrio, juntas y letreros se agrupan por material en detalles sin colisión, fuera del LOD lejano. El vidrio usa el lote de molduras de día y el vidrio emisivo existente de noche. Sin detalles de fachada se omiten las juntas, marcos, postes y escaparates.

## Integración

- El filtro en mapgen/osm.py pide nodos de acceso de vías comerciales en la consulta existente. La clave de caché cambia con la consulta. Los extractos viejos sin nodos recurren a estimaciones.
- mapgen/supermarkets.py selecciona tiendas por uso y superficie. Se excluyen centros comerciales, edificios residenciales, partes y locales de uso mixto con más de tres plantas en edificios genéricos o retail. Los grandes comercios especializados necesitan al menos 1200 m². Los supermercados necesitan 180 m². Se conserva la familia icónica supermarket y el control de iconos del PR 24.
- mapgen/layers.py conserva height o building:height. Sin metros explícitos, la planta baja se estima en 4,4, 6,2 u 8,4 m según los umbrales de 750 y 3500 m². Las plantas adicionales suman 3,2 m. La cubierta explícita se respeta. El clima local ajusta el vuelo de la marquesina en zonas cálidas.
- mapgen/scene.py reutiliza la marca, paleta, atlas y letreros existentes. stats.supermarkets registra height_source, variant y accesses con posición local, azimut, origen y condición de dato cartografiado. Una etiqueta de altura puede proceder de una corrección manual. No implica una medición de campo.
- Se priorizan main, shop y yes sobre aparcamiento, calle y por último el tramo largo. Solo se dibuja carga con entrada loading y puerta de servicio con service. La salida exit no se convierte en otra entrada. Se admiten dos puertas por categoría y seis muros con juntas. Un muro estrecho, un acceso justo en el vértice o una medianera pueden impedir el encaje. La asociación por ID de nodo requiere una vía, por lo que las relaciones sin nodos enlazados quedan con orientación estimada. El aparcamiento cercano puede pertenecer a otro comercio.

## Reproducción desde la raíz del repositorio

Con las dependencias del proyecto y pytest instaladas, usar un directorio nuevo para la base. El script llama a mapgen generate y sustituye solo la respuesta OSM. Los GLB quedan en los directorios indicados. Para la lámina se usaron Blender 4.3.2, Pillow con soporte para circle y DejaVu Sans.

```sh
git worktree add --detach /tmp/supermarkets-base 4f2475f6feef82054fc2ff6cf559b3e6af99fe47
PYTHONPATH=/tmp/supermarkets-base python examples/supermarkets/generate.py /tmp/before
PYTHONPATH=. python examples/supermarkets/generate.py /tmp/after
godot --headless --script examples/supermarkets/check.gd -- /tmp/before/*.glb /tmp/after/*.glb
blender -b -t 4 -P examples/supermarkets/render.py -- /tmp/before /tmp/after
PYTHONPATH=. python examples/supermarkets/compare.py /tmp/before /tmp/after
python -m pytest -q tests/test_supermarkets.py tests/test_architecture.py tests/test_marcas.py tests/test_branch_photos.py tests/test_iconic.py tests/test_realismo.py
```
