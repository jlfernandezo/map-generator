# Reglas de calles

`mapgen rules` imprime todas las reglas con sus valores por omisión. Un archivo propio (`--rules`)
solo necesita las claves que cambian; el resto se hereda. Una clave mal escrita se rechaza con un error.

## Orden de decisión

Para cada vía (`highway=*`) de OpenStreetMap:

1. **Se descarta** si es túnel, está cubierta o tiene `layer` negativo.
2. **Pistas:** `lanes` de OSM; si falta, `lanes` de la regla. En vías de un sentido sin `lanes`, se usa
   cerca de la mitad.
3. **Ancho de calzada:** `width` de OSM; si falta, `pistas × lane_width + 0,6 m` cuando OSM trae `lanes`;
   si no, `width` de la regla.
4. **Veredas:** `sidewalk=no|left|right|both|separate` de OSM decide los lados; el ancho sale de la regla.
   Las vías `footway=sidewalk` y `footway=crossing` se omiten, porque la vereda y el cruce ya salen de la regla.
5. **Demarcación:** eje central si la regla lo pide y la vía es de doble sentido; líneas de pista entre
   pistas del mismo sentido; líneas de borde si la regla lo pide. Nada se pinta dentro de un cruce.

## Por tipo de vía (`roads`)

| Clave | Qué controla |
|---|---|
| `width` | Ancho de calzada en metros cuando OSM no dice nada |
| `lanes` | Pistas totales que se asumen |
| `sidewalk` | Ancho de vereda por lado; 0 la quita |
| `centre_line` | Eje central en vías de doble sentido |
| `edge_lines` | Líneas de borde continuas |
| `lamps` | Distancia entre faroles, alternando lados; 0 los quita |
| `trees` | Distancia entre árboles de vereda; 0 deja solo los que trae OSM |

Ejemplo: avenidas con veredas más anchas y árboles cada 12 m, y calles residenciales sin faroles.

```json
{
  "roads": {
    "primary": { "sidewalk": 4.0, "trees": 12 },
    "secondary": { "sidewalk": 3.0, "trees": 12 },
    "residential": { "lamps": 0 }
  }
}
```

## Generales

| Clave | Qué controla | Valor |
|---|---|---|
| `context` | Entorno: `urban`, `rural` o `auto`. En rural no hay veredas ni faroles (salvo etiqueta de OSM) y los caminos menores pueden ser de ripio | `auto` |
| `driving_side` | Lado de conducción; decide dónde van semáforos y paraderos. `auto` lo deduce del país | `auto` |
| `lane_width` | Ancho de pista | 3,3 m |
| `speeds` | Velocidades máximas (km/h) que el [grafo de calles](../README.md#datos-para-el-juego-grafo-de-calles-lugares-y-direcciones) asume cuando OSM no trae `maxspeed`: `urban`, `rural`, `motorway` o un tipo de vía (`living_street`, `service`, `track`…) | las generales del país |
| `paths` | Ancho de vías peatonales y ciclovías por tipo | 1,6 a 5 m |
| `sidewalk.curb_height` | Altura de la solera | 0,15 m |
| `sidewalk.building_gap` | Espacio entre vereda y fachada | 0 m |
| `markings.line_width` | Ancho de las líneas pintadas | 0,12 m |
| `markings.dash`, `markings.gap` | Trazo y separación de las líneas segmentadas | 3 m y 5 m |
| `markings.solid_centre_from_lanes` | Pistas desde las que el eje central es continuo | 4 |
| `markings.junction_clearance` | Metros sin pintura antes de cada cruce | 2 m |
| `markings.crosswalk_*` | Franja, separación y largo del paso de cebra | 0,5 / 0,5 / 3 m |
| `lamps.offset`, `lamps.height` | Distancia al borde de la calzada y altura del farol | 0,6 m y 8,5 m |
| `lamps.prefer_osm` | Usar los faroles de OSM; la regla solo rellena donde no hay uno a menos de 20 m | sí |
| `lamps.pool` | Con luces de noche: radio del charco de luz bajo los faroles sin luz real, como fracción del alto (0 lo quita) | 0,8 |
| `street_trees.offset` | Distancia del árbol de vereda al borde de la calzada | 1 m |
| `street_trees.pit`, `grates` | Lado del alcorque al pie de los árboles en suelo duro junto a la calle (0 lo apaga); fracción con rejilla de fierro | 1,2 m, 0,3 |

## De dónde sale cada elemento

| Elemento | Origen |
|---|---|
| Pasos peatonales | Nodos `highway=crossing` (salvo `crossing=unmarked` o `no`); estilo según `crossing:markings` o el país |
| Señales | Nodos `highway=stop` y `highway=give_way`; `maxspeed` de la vía |
| Semáforos | Nodos `highway=traffic_signals`; un poste por sentido, al lado derecho de quien llega |
| Paraderos | Nodos `highway=bus_stop` (salvo `shelter=no`); se abren hacia la calle |
| Bancas | Nodos `amenity=bench`; respetan `direction` si existe |
| Bolardos | Nodos `barrier=bollard` |
| Faroles | Nodos `highway=street_lamp` y la regla `lamps` |
| Especie del árbol | `species`, `genus`, `taxon` o `leaf_type`; si faltan, mayoría de hoja ancha |

## Relieve falso (`terrain.flatten`)

La elevación abierta mide la superficie, no el suelo: en ciudad los edificios quedan «pegados» al terreno
como lomos de varios metros, y una calle plana sale subiendo y bajando. La regla decide qué desnivel es
falso y lo aplana:

> Un lomo (o un hoyo) que sube y vuelve a bajar dentro de `window_m` metros, con una pendiente de hasta
> `max_slope_deg` grados, se considera falso. Lo que es más empinado, o sigue subiendo más allá de esa
> distancia, se respeta.

Con los valores por omisión (200 m y 5°), se aplana todo lomo de hasta unos 8,7 m que empiece y termine
dentro de 200 m. Una ladera sostenida no se toca, por empinada que sea, porque no vuelve a bajar.

| Clave | Qué controla | Valor |
|---|---|---|
| `enabled` | Aplicar la regla | sí |
| `window_m` | Distancia dentro de la cual una subida y bajada se considera sospechosa | 200 m |
| `max_slope_deg` | Pendiente máxima de un lomo falso | 5° |
| `remove_dips` | Aplanar también los hoyos | sí |
| `use_buildings` | Un lomo que no supera la altura de los edificios que tiene encima es falso, aunque pase la pendiente | sí |

Cada lomo se juzga entero, por su punto más alto: un cerro real no queda «mordido» en la base.
Desde la línea de comandos: `--flatten-window`, `--flatten-slope` y `--no-flatten`.

Efecto medido sobre las calles (cambios de sentido de la pendiente por kilómetro):

| Zona | Sin la regla | Con la regla | Relieve total con la regla |
|---|---|---|---|
| Centro de Santiago (plano) | 9,8 | 1,3 | de 24 m baja a 10 m |
| Ñuñoa (plano) | 7,1 | 1,3 | de 17 m baja a 11 m |
| Valparaíso (cerros) | 6,2 | 5,3 | 122 m, se conserva |

Si en tu zona se pierde un desnivel real y pequeño (una quebrada baja, un terraplén), baja `window_m`
o `max_slope_deg`. Si quedan lomos falsos, súbelos.

## Techos (`buildings.default_roofs`)

La etiqueta `roof:shape` de OSM siempre manda (`gabled`, `hipped`, `pyramidal`, `dome`, `round`,
`skillion`; cualquier otra queda plana) y `roof:height` o `roof:levels` fijan su alto. Donde no hay
etiqueta, `default_roofs` asigna una forma según el valor de `building`:

```json
{ "buildings": { "default_roofs": { "church": "gabled", "house": "hipped", "warehouse": "gabled" } } }
```

La regla no se aplica si el edificio mide más de 30 m, ocupa más de 2.500 m² o su planta llena menos
del 60 % del rectángulo que la envuelve: en esos casos adivinar el techo sale peor que dejarlo plano.
Para volver a techos planos en todo, deja `default_roofs` vacío.

Con `"roofs_by_climate": true` (por omisión) el techo de los tipos de casa de la tabla se adapta al clima
del lugar: plano en desierto cálido, a dos aguas y más empinado en clima frío, a cuatro aguas y más
tendido en el trópico. Con `false` la tabla se usa tal cual en todo el mundo:

```json
{ "buildings": { "roofs_by_climate": false } }
```

## Edificios icónicos (`buildings.iconic`)

Templos, rascacielos, centros comerciales y arcos reciben piezas propias. El tipo sale de las etiquetas
de OSM y del país, nunca de una lista de edificios con nombre:

| Tipo | Cómo se reconoce | Qué recibe |
|---|---|---|
| Iglesia | `religion=christian` o `building=church/cathedral/chapel` | Campanario (dos en catedrales y basílicas), remate según el estilo, cúpula en el crucero, portal, rosetón y vitrales que brillan de noche |
| Ortodoxa | `denomination=*orthodox*`, o iglesia sin denominación en un país ortodoxo | Lo mismo, con cúpulas de bulbo doradas |
| Mezquita | `religion=muslim` o `building=mosque` | Cúpula sobre tambor con ventanas, media luna, 1, 2 o 4 minaretes según la planta (de lápiz en tierras otomanas), portal apuntado |
| Templo de Asia oriental | budista o sintoísta en Asia oriental | Aleros con las puntas levantadas; pagoda con pisos si `building=pagoda` |
| Templo hindú | `religion=hindu/jain` | Shikhara escalonada, amalaka y remate dorado |
| Sinagoga | `religion=jewish` | Portal |
| Rascacielos | `building=skyscraper`, o más de 90 m y más de 250 m² | Retranqueos (siempre en art déco), vestíbulo de doble altura, aguja si Wikidata da más altura que el techo, antena, helipuerto en las plantas grandes, corona iluminada de noche |
| Centro comercial | `shop=mall/department_store` o `building=retail/mall/commercial`, más de 1.500 m² y más de 6 m | Marquesina y acceso vidriado hacia la calle, letrero grande con el nombre, bolardos, claraboyas; líneas de estacionamiento en el techo con `parking=rooftop` |
| Arco | `building=triumphal_arch`, `historic=city_gate`, `memorial=arch` o un monumento llamado arco de triunfo | Pilares, vano abovedado y ático en vez del bloque |

El estilo (`building:architecture`, o el estilo de Wikidata, o el año de construcción si es de 1930 en
adelante) elige el remate de las torres: aguja en el gótico, cúpula con linterna en el barroco y el
neoclásico, bulbo en el bizantino, pirámide en el resto. `roof:material` da el color del techo cuando
falta `roof:colour` (cobre, pizarra, plomo, oro, zinc...).

Si OSM ya dibuja la torre o el minarete como parte (`building:part` alta y delgada pegada al templo), no
se agrega otra. Las partes de edificio muy chicas (pilares de un minarete, columnas de una galería) se
conservan aunque midan menos de medio metro cuadrado.

Cada grupo se puede apagar:

```json
{ "buildings": { "iconic": { "enabled": true, "temples": true, "skyscrapers": true, "malls": true, "arches": true, "setback_share": 0.5 } } }
```

`setback_share` es la fracción de rascacielos sin estilo conocido que llevan retranqueos.

Los monumentos puntuales (`historic=memorial/monument`, `tourism=artwork`) llevan gradas, pedestal,
placa de bronce mirando a la calle más cercana, cadenas alrededor de los grandes y focos en el suelo que
los iluminan de noche. Una estatua ecuestre (`statue=equestrian`, o la palabra «ecuestre»/«equestrian»
en el nombre o la descripción) lleva caballo y jinete. Una columna (`memorial=column`) lleva su figura
arriba.

## Detalles de la calzada

| Regla | Qué controla | Por omisión |
|---|---|---|
| `markings.crosswalk_style`, `crosswalk_style_signals` | Paso peatonal sin y con semáforo: `auto` (país), `zebra`, `lines`, `ladder`, `dashes`. Manda `crossing:markings` si existe | `auto` |
| `markings.centre_colour` | Eje central: `auto` (país), `white` o `yellow` | `auto` |
| `markings.stop_line_width`, `stop_line_setback` | Ancho de la línea de detención y distancia al paso o al cruce | 0,4 m y 1 m |
| `markings.arrows`, `arrow_length`, `arrow_setback` | Flechas de `turn:lanes`, su largo y la distancia a la línea de detención | sí, 4 m, 6 m |
| `cycleways.lane_width`, `track_width` | Ancho de la ciclovía pintada (`lane`) y de la segregada (`track`) | 1,5 m y 2 m |
| `cycleways.colour`, `colour_paths`, `symbol_every` | Color del pavimento (`auto`, `red`, `green`, `blue`, `none`), si también se pintan las `highway=cycleway`, y cada cuánto va un símbolo | `auto`, sí, 40 m |
| `bus_lanes.text`, `text_every`, `line_width`, `colour` | Letras de la pista de bus (solo A–Z), su separación, la línea y el color del pavimento | `BUS`, 60 m, 0,25 m, `auto` |
| `parking.parallel`, `diagonal`, `perpendicular` | Ancho de la franja de estacionamiento según cómo se estaciona | 2,2 / 4,5 / 5 m |
| `parking.bay_parallel`, `bay_other` | Largo de cada cajón a lo largo de la calle | 5,5 m y 2,6 m |
| `medians.enabled`, `max_width`, `grass_from` | Bandejón entre dos calzadas paralelas de un sentido: separación máxima entre bordes y ancho desde el que lleva pasto | sí, 14 m, 2 m |
| `kerb_ramps.enabled`, `width`, `depth` | Rebaje de solera frente a cada paso peatonal | sí, 2,4 m × 1,2 m |
| `signs.enabled`, `style`, `stop_text` | Señales; forma (`auto`, `vienna`, `mutcd`) y texto del PARE (su forma, octógono o triángulo, sale de `stop_shape` del país) | sí, `auto`, `auto` |
| `signs.speed_limits`, `speed_spacing` | Señales de `maxspeed` y distancia mínima entre dos iguales del mismo sentido | sí, 150 m |
| `signs.offset`, `height`, `max` | Distancia al borde de la calzada, altura del centro de la placa y tope de señales | 0,7 m, 2,2 m, 400 |
| `decals.enabled` | Tapas de cámara, rejillas, parches y grietas selladas sobre el asfalto | sí |
| `shop_signs.max`, `awnings` | Tope de letreros con el nombre de los locales (0 los apaga) y si algunos llevan toldo | 160, sí |
| `grass.enabled`, `spacing`, `max` | Matas de pasto en prados del campo y en los bordes de los céspedes; distancia entre matas y tope | sí, 1,2 m, 12 000 |
| `parked_cars.max`, `occupancy` | Con `--parked-cars`: tope de autos y fracción de los puestos que se ocupa | 500, 0,6 |
| `quays.enabled` | Muelles verticales donde el agua de la ciudad toca suelo duro | sí |
| `portals.enabled` | Bocas de túnel: rampa o escalera bajo el suelo hasta donde la vía entra al túnel | sí |
| `details.enabled`, `osm`, `max_headstones`, `house_numbers` | Líneas de playas y canchas, juegos, tumbas, fuentes, monumentos, lomos de toro, pasos a nivel, grifos, metro, nombres de calle, torres, paneles solares y escaleras; si se hace la consulta aparte de OSM; tope de lápidas; placas con el número de casa | sí, sí, 3000, sí |
| `occluders.enabled` | Cajas de oclusión de los edificios para Godot (`BuildingOccluders-occonly`) | sí |
| `boats.enabled`, `max` | Botes amarrados donde OSM marca marinas y amarres; tope de botes | sí, 400 |
| `street_items.enabled`, `generated_bins`, `max`, `max_bikes` | Basureros, bicicleteros, buzones y bebederos de OSM; si se agregan basureros junto a bancos y paraderos; topes de objetos y de bicicletas | sí, sí, 600, 200 |

Dónde va cada cosa:

- **Línea de detención.** En un nodo que es el cruce mismo, antes de la calle que cruza. En un nodo a mitad
  de tramo, mira a quien va hacia el cruce más cercano (a menos de 50 m), salvo que `direction` o
  `traffic_signals:direction` digan otra cosa; un semáforo peatonal lejos de todo cruce detiene a los dos
  sentidos. Si hay un paso peatonal por delante, la línea retrocede hasta antes del paso.
- **Flechas.** De izquierda a derecha de quien avanza, como las anota `turn:lanes`; valen igual donde se
  conduce por la izquierda. Si `turn:lanes` trae otra cantidad de pistas que `lanes`, manda `turn:lanes`.
- **Franjas laterales.** Desde las pistas hacia afuera: ciclovía pintada, estacionamiento, ciclovía
  segregada (a la altura de la vereda) y vereda.
- **Señales.** Al lado por el que se conduce, de frente a quien llega.

### Estilos por país (`country_styles`)

`country` (por omisión `auto`: el país del punto elegido) escoge una fila de `country_styles`. `default`
vale para todos y cada país anota solo lo que cambia:

| Clave | Valores | `default` |
|---|---|---|
| `crosswalk`, `crosswalk_signals` | `zebra`, `lines`, `ladder`, `dashes` | `zebra` |
| `crosswalk_colour`, `centre` | `white`, `yellow` | `white` |
| `cycle`, `bus` | `red`, `green`, `blue`, `none` | `green`, `none` |
| `signs` | `vienna` (disco con borde rojo), `mutcd` (rectángulo blanco) | `vienna` |
| `stop_text` | texto del octágono | `STOP` |

Vienen anotados, entre otros: eje amarillo en casi toda América, Noruega y parte de Asia; pasos de dos
líneas con semáforo en Estados Unidos y Canadá; líneas segmentadas con semáforo en Alemania, Austria,
Reino Unido e Irlanda; cebra amarilla en Suiza; ciclovías rojas en los Países Bajos, Bélgica o Alemania y
azules en Dinamarca y Japón; `PARE` en Sudamérica y `ALTO` en México y Centroamérica. Para agregar o
corregir un país:

```json
{ "country_styles": { "CL": { "cycle": "red" }, "FI": { "centre": "yellow" } } }
```

## Ferrocarril (`rails`)

| Regla | Qué controla | Por omisión |
|---|---|---|
| `gauge` | Trocha en metros cuando OSM no trae `gauge` | 1,435 |
| `ballast_height`, `ballast_shoulder` | Alto de la cama de balasto y cuánto sobresale a cada lado de los durmientes | 0,3 m y 0,8 m |
| `track_spacing` | Distancia entre ejes cuando una línea de OSM representa varias vías (`tracks`) | 4 m |
| `max_grade`, `tram_max_grade` | Pendiente con que la vía baja de un puente por el terraplén | 3 % y 6 % |
| `sleeper_spacing`, `sleeper_colour` | Distancia entre durmientes y su color (hormigón; para madera, un café oscuro) | 0,6 m |
| `sleepers`, `max_sleeper_meshes` | `mesh` (una pieza por durmiente), `texture` (pintados) o `auto`: piezas hasta ese tope | `auto`, 3.000 |
| `platform_height`, `tram_platform_height` | Alto del andén sobre el riel | 0,9 m y 0,3 m |
| `platform_width` | Ancho del andén cuando OSM lo dibuja como una línea | 3 m |
| `platform_edge` | Franja de seguridad: `yellow`, `white` o `none` | `yellow` |

No se dibujan las vías en túnel (`tunnel`, `covered`, `layer` negativo) ni los andenes subterráneos
(`layer` o `level` negativos, `indoor=yes`). Un andén de `public_transport=platform` sin vía a menos
de 8 m es una parada de bus y queda como vereda.

## Tendido eléctrico (`mapgen/power.py`)

Estas reglas no se cambian desde `rules.json`: son constantes del módulo, iguales en todo el mundo.
Solo se dibuja lo que OSM tiene: una torre o un poste donde hay un nodo `power=tower|pole|portal`, y un
cable entre dos apoyos de la misma `power=line|minor_line`.

### Clase de tensión

`voltage` se lee en voltios (`220000`) o en kilovoltios (`13.2`); con varios valores (`220000;110000`)
manda el mayor. Sin `voltage`, una `minor_line` es de distribución y una `line`, de alta tensión.

| Clase | Tensión | Alto por omisión | Cadena de aisladores | Haz por fase |
|---|---|---|---|---|
| distribución | < 35 kV | 9 m | 0,25 m (aislador de espiga) | 1 |
| subtransmisión | 35–150 kV | 20 m | 1,3 m | 1 |
| alta | 150–400 kV | 32 m | 2,4 m | 1 bajo 220 kV, 2 desde 220 kV |
| extra alta | ≥ 400 kV | 48 m | 4 m | 3 (4 en 500 kV y desde 600 kV) |

Una `line` sin `voltage` colgada de postes se toma como subtransmisión. `wires=single|double|triple|quad`
fija el haz. Los circuitos salen de `circuits`, o de `cables` dividido por 3 (los cables sobrantes, como
el de guarda, no cuentan). El alto viene de `height` del nodo; si no, del de la clase, un 12 % más por
cada circuito adicional y un 20 % menos en los diseños bajos y anchos (`flat`, `guyed_v`, `h_frame`).

### Diseño del apoyo

1. `design` del nodo (`barrel`, `donau`, `delta`, `flat`/`one-level`, `guyed_v`, `monopole`, `h_frame`, …).
2. `structure`: `tubular` o `solid` → monoposte; `guyed` → V atirantada.
3. Si no, según la clase, los circuitos y el país:
   - distribución: poste;
   - subtransmisión colgada de postes: poste, o monoposte metálico en los países de la línea siguiente;
   - subtransmisión en torre: monoposte en EE. UU., Canadá, Australia, Nueva Zelanda, Japón, Corea, Taiwán,
     Singapur y el Golfo; marco H si es un poste de un circuito; delta con un circuito; barril con más;
   - alta y extra alta con dos o más circuitos: *Donau* en Europa central (Alemania, Austria, Suiza,
     Benelux, Dinamarca, Polonia, Chequia, Eslovaquia, Hungría, los Balcanes); barril en el resto;
   - un circuito: delta, o plana (`flat`) en extra alta.

`material` del nodo manda; si no, los postes son de madera en Norteamérica, Reino Unido, Irlanda, los
países nórdicos y bálticos, Australia y Nueva Zelanda, y de hormigón en el resto. Las torres son de acero
reticulado, o tubular con `structure=tubular`.

### Cables, aisladores y anclajes

- Cada fase cuelga de su cruceta por una cadena de aisladores (de suspensión, vertical) y con su haz de
  subconductores; la catenaria baja en el medio del vano según su largo.
- Las líneas de alta y extra alta llevan cable de guarda en las puntas de la torre.
- Un apoyo donde la línea gira 12° o más, o donde termina, es de anclaje: los aisladores van horizontales,
  en la dirección del cable.
- Si dos apoyos tienen distinto número de fases, se unen las que alcanzan.
- Donde una línea termina a menos de 4 m del inicio de un `power=cable` subterráneo, o en un
  `power=terminal`, bajan los cables por el apoyo hasta el suelo.

### Postes de barrio

- **Tirante:** un poste de fin de línea, o donde la línea gira 20° o más, lleva un cable al suelo del lado
  contrario al tiro. Las torres no.
- **Transformador:** donde OSM marca `transformer=*` o un `power=transformer` en el poste; si no, cerca del
  14 % de los postes con tres o más casas a menos de 28 m (siempre los mismos para el mismo lugar).
- **Acometidas:** hasta tres cables por poste hacia las casas a menos de 28 m (600 en todo el mapa).

### Instalaciones

- **Subestación** (`power=substation`): ripio, reja, pórticos de barras y transformadores según su área y
  su tensión; una pequeña o `substation=minor_distribution` lleva un solo transformador. De noche, focos.
- **Aerogenerador** (`power=generator` con `generator:source=wind`): torre blanca, góndola y tres aspas;
  `height:hub` y `rotor:diameter` mandan (con solo `height`, el buje queda a esa altura menos el radio).
- **Ducto aéreo** (`man_made=pipeline` con `location=overground`): tubo sobre soportes cada 8 m, con el
  color de su `substance` (gas amarillo, agua azul, petróleo negro…) y su `diameter`.

### Noche, copias y colisión

- Un apoyo o un aerogenerador cuya punta está a 45 m o más lleva baliza roja de aviación, encendida de
  noche (`night_lights`).
- Los apoyos iguales (mismo diseño, alto, fases y material) se escriben como copias de un solo modelo
  (`PowerTowers_<diseño>_<n>`, `PowerPoles_<diseño>_<n>`) desde tres iguales; el resto va unido en `PowerLines`.
- Una torre choca solo con su base (una caja del ancho de las patas y 6 m de alto), no con sus crucetas
  ni sus cables; un poste, como un cilindro.

## Lo que todavía no cubren las reglas

- Pistas de viraje central (`lanes:both_ways`), anchos por pista (`width:lanes`) y sentidos reversibles.
- Catenarias y señales distintas de PARE, ceda el paso y velocidad.
- Taludes de tierra y trincheras: el terreno no se modifica bajo las vías ni las calles.
