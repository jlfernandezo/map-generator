> [Comparaciones de barrio, casos sin anotaciones y límites actuales](sites/README.md). Abajo se conserva el estudio inicial de fachadas aisladas.

Geometría de los tres archivos numéricos © colaboradores de [OpenStreetMap](https://www.openstreetmap.org/copyright), [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). Extractos de vías con sus nodos en línea y etiquetas seleccionadas. Identificador en el nombre del archivo. Las reglas locales son independientes.

# Oficinas con huella irregular y torres

El generador conserva los vértices y patios de la huella. Usa los tramos exteriores
del propio texturizador después de quitar medianeras. La planta baja consume
una planta del total. Un ancho de vano tomado desde varias vistas se aplica solo
a los tramos compatibles. El vidrio, la retícula de hormigón, las luces nocturnas,
el clima del techo y las piezas de detalle usan los recursos existentes.
Las secciones de ancho variable de [Cruz del Sur](../volumes.md) siguen en su ruta.

El reconocimiento automático exige uso de oficina en el edificio o la parte,
o bien `building:use=office` en un contorno genérico, comercial o rascacielos.
Con detalle activo, el vidrio explícito selecciona muro cortina y compensa la
atenuación doble del color sobre la textura. El hormigón se aproxima con retícula
si una foto no indica vidrio. Un perfil de fachada explícito tiene prioridad.
Se mantiene la variante del motor cuando falta material. La corrección de
filas y el relieve requieren al menos 8 m, cubierta plana y base a nivel de
suelo. No sustituyen perfiles de volumen, hitos seleccionados ni pisos
retrancados del motor. Las partes sin uso propio pueden requerir etiquetas locales.

## Reglas y evidencia

En [rules.json](rules.json) hay ejemplos de las etiquetas locales para
`mapgen generate LAT LON --rules examples/offices/rules.json`.

- `building:levels` admite 2–200 plantas con media de 2–8 m. Son datos
  declarados y no mediciones independientes. `mapgen:floor_height` tiene
  prioridad. En ausencia de ambas se conserva la estimación del motor.
- `mapgen:office_views` recoge hasta 32 observaciones manuales separadas
  por coma. Cada una expresa rumbo normal exterior desde el norte en grados,
  longitud del frente en metros y cantidad de vanos, separados por dos puntos.
  Tolerancias de 10° y 8 %. Si hay conflicto, se vuelve al ancho modular.
  No se triangulan fotos. Los tramos muy curvos quedan fuera del ajuste.
- `mapgen:office_pier` acepta triangle, concrete o metal. Con vistas, solo se
  añaden pilares en las caras emparejadas. Sin vistas, se usa el módulo del
  texturizador. Las profundidades y secciones son aproximaciones.
- `mapgen:office_lobby` indica altura de vestíbulo en metros (2–25, hasta un
  tercio del total). `mapgen:office_screen` distribuye tres perfiles en la
  franja superior indicada en metros (2–40, hasta un cuarto del total).
  No cambia la cota máxima. Requiere detalle de cubierta.
- En `stats.building_details`, office_levels suma niveles válidos,
  office_hits cuenta tramos emparejados y office_piers y office_rails cuentan piezas.

## Comparación

Cada fila muestra antes y después a 210° y luego antes y después a 322°,
con cámara ortográfica de 360 × 660 por vista, misma iluminación dentro de
cada par. Las referencias se enlazan sin redistribuir fotografías. Son
reconstrucciones parciales sobre huellas reales aisladas, con terreno plano
de prueba, sin vecinos ni otras partes del complejo. Se desactivaron los
hitos para aislar la ruta de oficinas.

### Gran Torre Costanera · Santiago

[Huella OSM](https://www.openstreetmap.org/way/1179710949) de 16 segmentos,
300 m, 64 plantas, vidrio y color declarados. [Pelli Clarke](https://pcparch.com/work/gran-torre-santiago)
muestra cuatro paredes facetadas y coronación en celosía. De unas 83 filas
teóricas se pasa a 64 plantas con vestíbulo incluido. Los 16 módulos por
frente y la franja de 13 m son estimaciones. Los perfiles sugieren la
coronación. Quedan pendientes el estrechamiento y los huecos de las esquinas.

![Comparación Santiago](1179710949.jpg)

### Aon Center · Chicago

[Huella OSM](https://www.openstreetmap.org/way/64388609) con entrantes,
340 m y 83 plantas. [Chicago Architecture Today](https://www.flickr.com/photos/chicagoarchitecturetoday/7883197010)
documenta 15 bandas de ventanas por cara entre pilares triangulares.
Se añadieron 14 pilares interiores por cara. El color claro aproxima el
[revestimiento de granito](https://m.wje.com/assets/pdfs/projects/Amoco_Building.pdf).
Los anchos y salientes son estimaciones. Los retornos de esquina conservan vidrio genérico.

![Comparación Chicago](64388609.jpg)

### 599 Lexington Avenue · Nueva York

[Huella OSM](https://www.openstreetmap.org/way/137880206) con chaflán y 50 plantas.
[El edificio](https://www.599lex.com/overview) documenta 653 pies (199 m)
y vestíbulo de 50 pies (15,24 m). La altura total se aporta en ambas pruebas.
[Referencia visual del acceso](https://www.bxp.com/properties/599-lexington-avenue).
Los 12 y 21 módulos y el metal son aproximaciones de dos caras. Se conserva
el chaflán. Falta la huella del cuerpo alto para resolver el escalonamiento.

![Comparación Nueva York](137880206.jpg)

## Coste y reproducción

Godot 4.7.2 en modo headless, GLB completos. Se cuentan superficies como
aproximación a llamadas de dibujo por pasada. No se midieron FPS, sombras
ni llamadas del controlador en SMS2 o Merval.

| Lugar | Triángulos antes → después | Materiales GLB | Superficies | Triángulos en LOD lejano |
|---|---:|---:|---:|---:|
| Santiago | 6171 → 6459 | 16 → 16 | 11 → 11 | 5357 → 5357 |
| Chicago | 6007 → 6343 | 15 → 15 | 11 → 11 | 4899 → 4899 |
| Nueva York | 5317 → 5689 | 15 → 15 | 11 → 11 | 4558 → 4558 |

El LOD lejano omite Details y conserva el ritmo UV. Se sumaron los campos lod_triangles
de los seis archivos tiles.json exportados con compactación. Tope por oficina
de 80 pilares y 48 perfiles, hasta 1536 triángulos de relieve. BuildingTrim
puede sumar una superficie por sector si no existía previamente.

Con el paquete y las dependencias de desarrollo instalados, desde la raíz
de esta rama, usando carpetas vacías y Blender 4.3:

```sh
git worktree add --detach /tmp/base-office 4f2475f6feef82054fc2ff6cf559b3e6af99fe47
PYTHONPATH=/tmp/base-office python examples/offices/compare.py /tmp/before
PYTHONPATH=. python examples/offices/compare.py /tmp/after
PYTHONPATH=/tmp/base-office python examples/offices/compare.py /tmp/tile-before --tiles 150
PYTHONPATH=. python examples/offices/compare.py /tmp/tile-after --tiles 150
blender -b -t 6 -P examples/offices/render.py -- /tmp/before /tmp/after
godot --headless --script examples/offices/check.gd -- /tmp/before/*.glb /tmp/after/*.glb
python -m pytest -q tests/test_offices.py tests/test_volumes.py tests/test_iconic.py tests/test_architecture.py tests/test_mapgen.py
```
