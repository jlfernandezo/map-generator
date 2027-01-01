# Flota internacional

## Resumen para revisión

Esta rama añade un familiar, un conjunto tractor y semirremolque de cinco ejes, cabinas detalladas para furgones y camiones rígidos, una moto con conductor y dos cuadros de bicicleta. Los autos incorporan montantes curvos, ópticas envolventes o parrilla alta según la carrocería, espejos con cristal y asientos traseros en ultra. El SUV y el familiar llevan tercera ventanilla, rieles y alerón. La pickup suma estribos, nervaduras y portón. La extensión de Godot activa explícitamente el color de vértice en CarPaint para evitar que una pintura compartida se importe blanca.

La selección conserva `kind`, `model`, `length`, pose, pista e instancias del mapa. No se tocan el simulador, los giros ni las prioridades de los PR [18](https://github.com/jlfernandezo/map-generator/pull/18) y [30](https://github.com/jlfernandezo/map-generator/pull/30). En la revisión e83a11e del segundo, el controlador calcula la semilongitud con `length` e identifica buses por `kind` o prefijo. Se revisó el contrato sin integrar esa rama. Se conservan los buses existentes. Ver [cómo preparar un bus local](bus-local.md).

## Configurar y generar

```sh
mapgen generate "$LAT" "$LON" -r 350 --visual ultra --traffic --parked-cars \
  --instancing --rules flota.json --models modelos -o salida/mapa.glb
```

Instalar y activar el complemento de `docs/godot/addons/mapgen` antes de importar con instancias. Sin complemento, omitir `--instancing` y comprobar rangos de visibilidad en el consumidor. El siguiente ejemplo es un perfil ilustrativo, no una estimación de matriculaciones.

```json
{
  "country": "auto",
  "driving_side": "auto",
  "vehicles": {
    "country_mix": true,
    "mix": {"wagon": 0.035},
    "street": {"residential": {"wagon": 1.3}},
    "zones": {"industrial": {"van": 3.0}},
    "semi_share": {"motorway": {"industrial": 0.35, "default": 0.0}},
    "model_scale": {"car_wagon_1": 1.0}
  }
}
```

- Se normalizan los pesos después de aplicar los datos regionales de `vehicles.country` y los multiplicadores de vía y uso de suelo. Con `country_mix: false` se usan los pesos base. El conductor y el volante de las cabinas con interior se sitúan según `driving_side` (auto, left o right). El volante queda al lado opuesto de la vereda. Solo la moto incluye persona.
- `semi_share` reparte la cuota de camiones existente. Busca el tipo exacto de vía, después la zona y finalmente `default` de esa vía. Las fracciones van de 0 a 1. Sin coincidencia se mantienen rígidos. Habilitar solo en corredores comprobados. El conjunto ocupa 16,4 × 2,55 × 4 m, con quinta rueda y batalla de tractor de 3,6 m. Tiene **una sola pose rígida** en el simulador. No se simula el barrido independiente del remolque en curvas. Evitar giros cerrados y revisar restricciones locales.
- Los objetos `bicycle_parking` reciben cuadros bajo y alto con portaequipajes, radios, manillar, transmisión y pedales. Siguen siendo bicicletas estacionadas. El controlador de autos carece de trayectorias ciclistas. Se conserva el límite de bicicletas y la huella del bicicletero.
- La unidad es el metro. Se pueden reemplazar `car_wagon_1.glb`, `car_van_1.glb`, `truck_1.glb`, `semi_1.glb`, `moto_1.glb` y demás claves de tráfico. `model_scale` convierte unidades de un archivo propio, por ejemplo 0.01 para centímetros. No altera las dimensiones físicas del planificador. Para vehículos con GLB propio se admite un segundo archivo `<clave>_far.glb`. Ambos se escalan por igual. Sin el segundo se conserva el primero. Un bicicletero propio `bike_rack_2.glb` sustituye al conjunto completo.
- `--visual high` y `ultra` generan pares a 38 m con margen de 2 m, por grupos espaciales de 36 m. Ultra añade cristales translúcidos y cabina. Medium conserva la malla estándar, low reduce más. El valor por omisión sigue siendo full. Ambos niveles comparten transformaciones y solo el primero interviene al crear colisiones y sombras de contacto.

## Comparación visual en Godot 4.7.2

Izquierda, geometría de main 43e3549. Derecha, esta rama. Se utiliza el mismo importador corregido en ambas columnas para separar los cambios geométricos del problema de pintura. Se mantiene cámara, luz, escala y variante dentro de cada par. Las vistas aisladas reutilizan las mallas importadas de mapas completos. Los modelos nuevos se muestran por separado.

![Furgón, camión rígido, motocicleta y bicicletero](work.jpg)

![Sedán, hatchback, SUV y pickup](light.jpg)

![Familiar y semirremolque, cada uno con encuadre propio](new.jpg)

### Coste por modelo

Triángulos geométricos por copia antes de la importación. Las superficies son primitivas exportadas por nivel. Con instancias una superficie se puede dibujar para muchas copias del mismo grupo.

| Modelo | Low | Full / lejano | High | Ultra | Superficies cerca / lejos |
|---|---:|---:|---:|---:|---:|
| Sedán | 176 | 286 | 1994 | 2550 | 6 / 2 |
| Hatch | 176 | 286 | 2008 | 2564 | 6 / 2 |
| Familiar | 176 | 286 | 2088 | 2644 | 6 / 2 |
| SUV | 176 | 286 | 2176 | 3028 | 6 / 2 |
| Pickup | 178 | 288 | 2288 | 3092 | 6 / 2 |
| Taxi | 188 | 298 | 2006 | 2562 | 6 / 2 |
| Furgón | 174 | 276 | 1016 | 1372 | 6 / 2 |
| Rígido | 162 | 264 | 1382 | 1738 | 6 / 2 |
| Tractor y semirremolque | 158 | 258 | 2878 | 3134 | 6 / 2 |
| Moto y conductor | 152 | 204 | 1674 | 2098 | 4 / 2 |
| Dos bicicletas y arcos | 564 | 564 | 1898 | 1898 | 1 / 1 |

### Escenarios reproducibles

Nueve vías paralelas sintéticas por mapa. El CLI lee caché Overpass de ensayo con geometría, tipo de vía, zona, seis bicicleteros y país. Los códigos regionales solo identifican casos de prueba. Densidad ×2, sin cuota de buses, con 55 % de semirremolques dentro de los camiones de autopista industrial para forzar cobertura. Las diferencias en cantidad se deben también al descarte por espacio. La prueba verifica instancias cercanas y lejanas contra el JSON y confirma los rangos en Godot.

| Contexto de prueba | Vehículos antes → después | Mezcla final destacada | Draw calls antes → después |
|---|---:|---|---:|
| US, autopista industrial | 600 → 586 | 127 conjuntos, 107 rígidos, 117 pickups | 251 → 236 |
| GB, arterial comercial, circulación izquierda | 541 → 538 | 143 hatch, 55 furgones, 48 taxis | 233 → 249 |
| VN, secundaria residencial | 397 → 396 | 161 motos, 59 sedanes, 9 familiares | 166 → 170 |

![Cámara a 2,9 m, tres contextos en el orden de la tabla](mix.jpg)

Lectura de `Performance.RENDER_TOTAL_DRAW_CALLS_IN_FRAME` tras cuatro fotogramas por mapa completo, 800 × 500, OpenGL Compatibility, Mesa llvmpipe, sin sombras direccionales en la vista de tráfico. Es una sola vista por mapa. No mide FPS, coste GPU en hardware de destino, calles reales ni comportamiento dinámico en SMS2 o Merval.

### Reproducir

Con Python 3.12, mapgen instalado en editable, Godot en PATH y un servidor gráfico disponible, ejecutar desde la raíz de la rama. El segundo checkout solo sirve para generar la referencia. Se usa el mismo ejecutable de mapgen con PYTHONPATH apuntando a cada árbol.

```sh
review=$(mktemp -d)
git worktree add --detach "$review/base" 43e3549
mkdir "$review/project"
cp -r docs/godot/project.godot docs/godot/addons examples/fleet_review.gd "$review/project/"
PYTHONPATH="$review/base" python examples/fleet_review.py "$review/project/before"
PYTHONPATH=. python examples/fleet_review.py "$review/project/after"
godot --path "$review/project" --rendering-method gl_compatibility --audio-driver Dummy --resolution 800x500 --script fleet_review.gd
godot --headless --path docs/godot --script tests/road_flow.gd
godot --headless --path docs/godot --script tests/road_turns.gd
pytest -q tests/test_fleet_art.py tests/test_visual.py tests/test_vehiculos.py tests/test_transito*.py \
  tests/test_realismo.py::test_bike_racks_never_stand_on_the_carriageway \
  tests/test_realismo.py::test_scene_urban_details_cars_and_power_lines \
  tests/test_peatones.py::test_peatones_junto_al_transito
```

### Referencias y derechos

Geometría y colores procedurales propios bajo la licencia MIT del repositorio. No se incluyen fotografías, logos, mallas de terceros ni texturas comerciales. Las fichas sirven para contrastar proporciones, no para identificar los modelos con una marca.

- [Toyota Corolla Touring Sports](https://www.toyota.co.uk/new-cars/corolla-touring-sports) para largo, ancho, altura y batalla del familiar.
- [Ford Transit](https://www.ford.co.uk/content/dam/guxeu/uk/documents/brochures/cars/BRO-transit_van_25.5MY.pdf#page=11) para proporciones de furgón alto. Se conserva la huella más corta que tenía mapgen.
- [Volvo FH 4×2](https://www.volvotrucks.co.uk/content/dam/volvo-trucks/markets/uk/classic/newsroom/list/2019/nov/191115/Alcaline-UK-Ltd.pdf) para ejes y quinta rueda.
- [Honda CB500](https://www.honda.co.uk/motorcycles/range/street/cb500-hornet/specifications-and-price.html) para disposición de motor, horquilla y ruedas.
- [Trek FX 3](https://www.trekbikes.com/us/en_US/bikes/hybrid-bikes/active-fitness-bikes/fx/fx-3/a/5293078/) para cuadro, batalla y tamaño de rueda urbana.

## Revisión desde cabina en calles reales

Se conservan las láminas aisladas, las medidas y las pruebas sintéticas del checkpoint 260da8d. En la segunda revisión, las claves de pintura 3, 6 y 9 (y sus equivalentes en camiones) reciben equipamiento alternativo en high y ultra. Se mantiene el número de superficies por nivel. Para conservar la instanciación, la variante queda asociada a la clave de modelo. Según el tipo incorpora discos de acero perforados, intermitentes de espejo, portaequipajes, barra de pickup, espejos auxiliares, luces de gálibo, paño oscuro lateral o maleta de moto. El taxi y el bus conservan su equipamiento. Los máximos en ultra de las nuevas variantes probadas son 3184 triángulos en pickup y 3250 en semirremolque.

Los pares siguientes comparan 43e3549 y la segunda revisión. Se importaron los dos GLB de cada calle con el mismo complemento corregido y el script del proyecto `addons/mapgen/cab_views.gd`. Cámara vial a 2,5 m, FOV 55°, 1280 × 720 por toma. Una cámara externa a altura de cabina no incluye el interior de un tren. Se fijaron dos poses por calle antes de comparar. Los archivos de cámara se usan solo en las pruebas.

![Camión, furgón y sedán](cabina-1.jpg)

![Pickup, moto y compactos](cabina-2.jpg)

| Calle | Centro del mapa | País y circulación en reglas | Vehículos finales | Cámaras |
|---|---|---|---:|---|
| [Van Ness Avenue, San Francisco](https://www.openstreetmap.org/way/527829953) | 37.7862, −122.42125 | US, right | 69 | [US](US-cab.json) |
| [Marylebone Road, Londres](https://www.openstreetmap.org/way/18769878) | 51.52255, −0.155 | GB, left | 69 | [GB](GB-cab.json) |
| [Yasukuni-dōri, Tokio](https://www.openstreetmap.org/way/294519923) | 35.69311, 139.70255 | JP, left | 81 | [JP](JP-cab.json) |

Datos [© OpenStreetMap contributors, ODbL](https://www.openstreetmap.org/copyright). Se descargaron extractos de la API 0.6 `map.json` con estas cajas en orden oeste, sur, este, norte.

- US `-122.424,37.783,-122.417,37.789`
- GB `-0.159,51.520,-0.151,51.525`
- JP `139.697,35.688,139.705,35.694`

Se unieron nodos y vías para obtener geometrías de tipo Overpass, conservando vías etiquetadas, nodos etiquetados y multipolígonos completos. Se precargó la consulta principal en una caché local por ciudad. Se excluyeron las relaciones de rutas, sin cambiar la lógica del simulador. Los buses visibles son los existentes. Los volúmenes y fachadas son interpretaciones procedurales. No se usaron fotos privadas ni se midió el tráfico en terreno.

Para repetir con datos actuales, usar el centro de la tabla y un JSON con `country`, `driving_side` y `"traffic":{"scale":1.7}`. La consulta en vivo puede diferir de la caché de ensayo. Para comparar congelar la misma caché y usar `--offline` en ambas versiones. Las poses están en ejes de Godot relativos al centro de cada mapa.

```sh
mapgen generate "$LAT" "$LON" -r 145 --flat --no-landmarks --no-photos --no-ml-buildings \
  --no-download-textures --texture-size 128 --no-urban-details --no-rails --no-roof-details \
  --resolution 3 --traffic --parked-cars --instancing --visual ultra --rules "$REGION.rules" -o "$REGION.glb"
# WAY es el osm_id de la toma dentro de REGION-cab.json
godot --path docs/godot --resolution 1280x720 --rendering-method gl_compatibility \
  --audio-driver Dummy --script addons/mapgen/cab_views.gd -- "$PWD/$REGION.glb" "$WAY" "$PWD/docs/fleet/$REGION-cab.json"
```
