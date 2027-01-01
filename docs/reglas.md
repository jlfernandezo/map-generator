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
| `lamps` | Distancia entre faroles para un farol de `lamps.height` (se estira en proporción al alto del estilo; a un lado, en tresbolillo o enfrentados según el ancho); 0 los quita |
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
| `lamps.offset`, `lamps.height` | Distancia al borde de la calzada y altura del farol de barrio | 0,6 m y 8 m |
| `lamps.heights` | Alto de los otros estilos (`highway`, `avenue`, `median`, `utility`, `bracket`, `wall`, `heritage`, `park`) | 12, 10, 12, 7,5, 7,5, 5, 4,5 y 3,8 m |
| `lamps.path_spacing` | Como `lamps` de una vía, para senderos de parques y calles peatonales | 40 |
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

## Manchas del suelo (`terrain.satellite_shade`)

Con `true` (por omisión) el suelo toma luz y tono de la imagen satelital, suavizada a unos 2,5 m, donde
esta ve el suelo: rompe las explanadas y estacionamientos de un solo tono. `false` deja solo la variación
de siempre (que sale de la posición y no de la imagen).

## Costa baja (`terrain.coast`)

| Regla | Qué controla | Por omisión |
|---|---|---|
| `band_m` | Hasta dónde tierra adentro llega la corrección | 200 m |
| `probe_m` | Distancia de la sonda que mide la tierra junto a la orilla (se usa la más baja de tres, a 0,8, 1,6 y 2,4 veces) | 25 m |
| `freeboard_m` | Altura del borde sobre el mar después de corregir | 2 m |
| `max_drop_m` | Más que esto sobre el borde es un acantilado de verdad y no se toca | 25 m |

Solo se corrige la orilla construida: a menos de 30 m de una calle, una vía o un edificio; dentro de un
puerto, una zona industrial, comercial o la arena; junto a un muelle o un rompeolas; o una orilla recta de
60 m o más con la ciudad a menos de 150 m. Un tramo de menos de 100 m sin corregir entre dos corregidos
(la punta de un muelle) se corrige también.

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
| `street_plane` | Rebaja mesetas construidas con evidencia de calles más bajas a los cuatro lados, entre 20 y 105 m. Conserva la cota si falta un lado o el desnivel de las calles es excesivo. | sí |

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

Con `"step_on_slopes": true` (por omisión) un edificio en una cuesta más fuerte de lo que su planta baja
aguanta (más de unos 3,3 m de desnivel bajo su contorno) se corta en franjas a lo ancho de la pendiente, de
unos 2,5 m de desnivel y al menos 5 m de ancho, cada una con su propio piso: un bloque largo o una fila de
casas en un cerro queda escalonado, sin ventanas bajo tierra. Con `false` queda entero:

```json
{ "buildings": { "step_on_slopes": false } }
```

Con `"colours_by_region": true` (por omisión) el muro sin `building:colour` ni foto toma el tono de su material
de OSM o un color de la paleta del clima, distinto del de su vecino contiguo y parejo dentro de un conjunto de
bloques iguales (ver `mapgen/wallcolour.py`). Con `false` vuelve la paleta neutra de blancos y beiges.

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
| Mercado cubierto | `amenity=marketplace`, `shop=marketplace` o `building=market` con edificio, más de 400 m² | Techo metálico a cuatro aguas con una linterna vidriada a lo largo de la cumbrera; si OSM dibuja la nave central como parte más alta, va sobre esa parte |
| Estadio | Edificio con `building=stadium`/`grandstand`, o dentro de un recinto `leisure=stadium`, más de 300 m² | Graderías en pendiente que suben desde la cancha (anillo o tribuna suelta, en este caso desde la cancha más cercana), filas de asientos con pasillos, muro perimetral de hormigón y, en los anillos, cuatro torres de iluminación; sin altura en OSM se estima por la profundidad de la tribuna |
| Arco | `building=triumphal_arch`, `historic=city_gate`, `memorial=arch` o un monumento llamado arco de triunfo | Pilares, vano abovedado y ático en vez del bloque |

El estilo (`building:architecture`, o el estilo de Wikidata, o el año de construcción si es de 1930 en
adelante) elige el remate de las torres: aguja en el gótico, cúpula con linterna en el barroco y el
neoclásico, bulbo en el bizantino, pirámide en el resto. `roof:material` da el color del techo cuando
falta `roof:colour` (cobre, pizarra, plomo, oro, zinc...).

Si OSM ya dibuja la torre o el minarete como parte (`building:part` alta y delgada pegada al templo), no
se agrega otra: esa parte recibe lo que la hace campanario (vanos bajo la cornisa, cornisa y el remate de
su estilo) o minarete (balcón y remate con media luna). Si la parte trae `roof:shape`, ese techo manda y
solo se agregan los vanos. Entre partes de un mismo edificio no hay medianero: lo que asoma de una sobre
otra lleva fachada. Las partes de edificio muy chicas (pilares de un minarete, columnas de una galería) se
conservan aunque midan menos de medio metro cuadrado.

Cada grupo se puede apagar:

```json
{ "buildings": { "iconic": { "enabled": true, "temples": true, "skyscrapers": true, "malls": true, "arches": true, "stadiums": true, "setback_share": 0.0 } } }
```

`setback_share` vale cero por defecto. Un valor positivo activa el escalonado estilístico estimado en rascacielos sin partes, siempre para art déco y en esa fracción para los demás. Las partes OSM completas tienen prioridad. Véase [volúmenes escalonados](../examples/massing/README.md).

`buildings.roof_observations` admite una lista opcional de levantamientos. Cada objeto lleva `source` (fuente), `datum` igual a `roof_above_ground_m` y `samples` con filas [latitud, longitud, metros sobre el suelo local]. Deben convertirse las elevaciones absolutas antes de importarlas. Solo se ajustan partes con cubiertas planas y evidencia coherente. [Método, límites y ejemplo de uso](../examples/massing/bands.md).

Los monumentos puntuales (`historic=memorial/monument`, `tourism=artwork`) llevan gradas, pedestal,
placa de bronce mirando a la calle más cercana, cadenas alrededor de los grandes y focos en el suelo que
los iluminan de noche. Una estatua ecuestre (`statue=equestrian`, o la palabra «ecuestre»/«equestrian»
en el nombre o la descripción) lleva caballo y jinete. Una columna (`memorial=column`) lleva su figura
arriba.

Una estatua grande (`memorial=statue` o `artwork_type=statue` con `height` de 5 m o más) se dibuja con
túnica larga y a su altura; si su punto cae dentro de un edificio de hasta 400 m², ese edificio es su
pedestal: techo plano, sin torres ni cúpulas, y la figura encima, mirando hacia donde el terreno baja
más (una estatua en un cerro mira al valle). Es clara si es de piedra, hormigón o fierro pintado
(`material`), del color de `colour` si viene, y de bronce si no. Las de nombre religioso llevan aureola.

Una cara de techo más empinada que unos 57° en un techo de 8 m o más (la punta inclinada de una torre de
vidrio, una mansarda muy alta) se dibuja con la fachada del edificio y no con el material del techo; un hastial de 8 m o más lleva también
la fachada con ventanas en vez de muro liso.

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
| `signs.offset`, `height`, `max` | Distancia al borde de la calzada, altura del centro de la placa y tope de señales | 0,7 m, 2,2 m, 800 |
| `signs.osm` | Leer los nodos `traffic_sign=*` de OSM (consulta aparte y opcional) | sí |
| `signs.implied`, `implied_clearance`, `implied_max` | Señal en la calle local que llega a una principal sin control en OSM (`stop`, `give_way` o `none`), distancia libre de semáforos y señales de OSM, y tope | `stop`, 30 m, 200 |
| `signs.one_way`, `bus_stop_poles` | Placa de sentido único al comienzo de cada cuadra `oneway`; poste con placa en los paraderos con `shelter=no` | sí, sí |
| `decals.enabled` | Tapas de cámara, rejillas, parches y grietas selladas sobre el asfalto | sí |
| `signs.offset`, `height`, `max` | Distancia al borde de la calzada, altura del centro de la placa y tope de señales | 0,7 m, 2,2 m, 400 |
| `decals.enabled` | Desgaste del pavimento: tapas, sumideros, parches, zanjas, grietas, baches, rodadas, pintura gastada y baldosas rotas | sí |
| `decals.max_per_hectare` | Tope de cuadros sueltos de desgaste por cada cuadro de 100 × 100 m | 260 |
| `decals.wheel_tracks` | Rodadas por pista (aceite al centro, huellas pulidas) | sí |
| `decals.paint_wear` | Pintura gastada a trozos, más en vías viejas que en autopistas | sí |
| `decals.slab_length` | Largo de las losas cuando `surface=concrete` (metros) | 4,5 |
| `shop_signs.max`, `awnings`, `logos` | Tope de letreros con el nombre de los locales (0 los apaga), si algunos llevan toldo y si las marcas con `brand:wikidata` llevan su logo | 160, sí, sí |
| `shop_signs.totems` | Tótem con el logo junto a la calle, para el centro comercial y las tiendas grandes con edificio propio | sí |
| `station_signs.enabled` | Nombre de la estación en los accesos (tótem o fachada) y placas en los andenes | sí |
| `station_signs.logos` | Logo de la red o del operador (Wikidata) en el cubo del tótem, sobre el vano y junto a las placas | sí |
| `station_signs.board_every` | Metros entre placas a lo largo de un andén | 45 |
| `shop_signs.brand_bands`, `institutions` | Franja del color de la marca bajo el alero de un edificio de una sola marca; logo del dueño en universidades, hospitales, edificios públicos, museos y hoteles | sí, sí |
| `tags` | Etiquetas propias por objeto de OSM (`{"way/123": {"building:material": "brick"}}`), encima de las del mapa; un valor vacío la borra | vacío |
| `grass.enabled`, `spacing`, `max` | Matas de pasto en prados del campo y en los bordes de los céspedes; distancia entre matas y tope | sí, 1,2 m, 12 000 |
| `parked_cars.max`, `occupancy` | Con `--parked-cars`: tope de autos y fracción de los puestos que se ocupa | 500, 0,6 |
| `traffic.density` | Con `--traffic`: vehículos por km y por pista según el tipo de vía (los enlaces, el 60 %) | autopista 26 … residencial 3 |
| `traffic.bus_share_route`, `bus_share`, `truck_share` | Fracción de buses donde pasan recorridos (o por tipo de vía si no se conocen) y de camiones por tipo de vía | 0,22; principal 0,06; principal 0,07 |
| `traffic.scale`, `queue` | Multiplicador de la densidad; largo máximo de la cola ante un semáforo en rojo | 1, 6 |
| `traffic.max`, `per_tile`, `tile` | Tope general de vehículos, tope por tesela y lado de la tesela (m; con `--tiles`, el de las partes) | 1500, 150, 250 |
| `vehicles.mix`, `street`, `zones` | Proporción base de cada tipo de auto (sedán, hatch, familiar, SUV, pickup, furgón, moto, taxi) y sus multiplicadores por tipo de vía y por zona `landuse` (`truck` en una zona multiplica los camiones) | sedán 0,265, familiar 0,035 … taxi 0,06; principal taxi ×1,6; industrial furgón ×3 |
| `vehicles.semi_share` | Fracción de camiones con semirremolque por tipo de vía y zona. Ver [flota](fleet/README.md) | vacío |
| `vehicles.model_scale` | Conversión a metros por clave de vehículo propio, compartida con el LOD lejano | 1 |
| `vehicles.country`, `country_mix` | Proporciones propias de cada país (reemplazan las de `mix`) y si se usan | US pickup 0,18; VN moto 0,75; sí |
| `vehicles.taxi`, `bus`, `detail` | Estilo de taxi por país (`default` para el resto); libreas de bus [principal, franja] por país cuando OSM no trae el color del recorrido; `full` o `low` (modelos livianos) | white, CL black_yellow, US yellow; GB rojo; full |
| `parked_cars.curbside` | Autos junto a la solera sin franja dibujada: `roads` (tipo de vía → ancho libre que debe quedar), `oneway_clear`, `max_speed`, distancias libres `corner`, `driveway`, `crossing`, `hydrant`, `stop`; `empty_sides` y `density` (ocupación por cuadra); `enabled` | residential 4, living_street 3, unclassified 4,5, tertiary 5,5; 3; 60; 5, 1, 5, 3, 12; 0,15, 0,6–1 |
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

### Pista central, anchos por pista y más señales

- **Pista de viraje central** (`lanes:both_ways=1` con `turn:lanes:both_ways=left`): se pinta con dos
  líneas a cada lado (continua por fuera, a trazos por dentro) y flechas de viraje espalda con espalda
  cada 40 m. Sin `turn:lanes:both_ways` es una pista **reversible**, con doble línea a trazos.
- **Anchos por pista** (`width:lanes`, `width:lanes:forward` y `:backward`): las líneas van donde dicen
  los anchos y la calzada mide su suma más las bandas laterales.
- **Señales** además de PARE, ceda el paso y velocidad: contramano (`oneway` visto desde su final),
  rotonda (con el giro según el lado del tránsito), prohibido estacionar o detenerse (`parking:*` o
  `parking:lane:*` = `no_parking`, `no_stopping`, `no`), paso de peatones (antes de un cruce sin
  semáforo) y altura máxima en la boca de un túnel (`maxheight`). Cada una en el estilo de su país
  (Viena o MUTCD).
- **Semáforos** con cabeza peatonal donde el cruce tiene paso de cebra o se juntan dos o más vías, y con
  flecha de viraje cuando alguna pista solo gira hacia el lado lejano.
- **Estacionamientos:** si la playa tiene sus pasillos dibujados (`service=parking_aisle`), los autos se
  ponen en batería a ambos lados de cada pasillo, de frente a él; si no, según el rectángulo de la playa.
- **Letreros de local:** su ancho sale del frente del edificio (entre 1,8 y 5 m, repartido entre los
  locales); un local sin nombre lleva un pictograma de su rubro (panadería, farmacia, café…).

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
| `window_bars` | fracción (0 a 1) de viviendas con rejas en ventanas y puerta de la planta baja | la tabla de `mapgen/groundfloor.py`; sin país en ella, 0,35 |

Vienen anotados, entre otros: eje amarillo en casi toda América, Noruega y parte de Asia; pasos de dos
líneas con semáforo en Estados Unidos y Canadá; líneas segmentadas con semáforo en Alemania, Austria,
Reino Unido e Irlanda; cebra amarilla en Suiza; ciclovías rojas en los Países Bajos, Bélgica o Alemania y
azules en Dinamarca y Japón; `PARE` en Sudamérica y `ALTO` en México y Centroamérica. Para agregar o
corregir un país:

```json
{ "country_styles": { "CL": { "cycle": "red" }, "FI": { "centre": "yellow" } } }
```

### Primer piso (`ground_floor`)

Ver `mapgen/groundfloor.py`. Todas las fracciones son deterministas por `osm_id`.

| Clave | Qué hace | Por omisión |
|---|---|---|
| `enabled` | vitrinas por uso mixto o suelo comercial, cortinas, toldos, rejas por país y portones | `true` |
| `closed_shutters` | fracción de zócalos comerciales con dos cortinas metálicas bajadas | 0,25 |
| `awnings` | probabilidad de toldo en cada muro a la calle de un local sin letrero (el doble en cafés, panaderías…) | 0,35 |
| `mixed_use_share` | edificios de uso mixto frente a una calle importante que tienen locales abajo | 0,85 |
| `commercial_zone_share` | departamentos de 3 pisos o más en suelo comercial frente a una calle importante con locales | 0,6 |
| `garages` | portones de garaje como pieza aparte donde llega un `service=driveway` | `true` |
| `garage_share` | casas con portón donde el barrio no tiene accesos dibujados (a 150 m) | 0,35 |
| `max_garages` | tope de portones por mapa | 600 |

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
| `platform_roofs` | Techo sobre postes en los andenes con `covered`/`shelter`/`roof` que no están bajo un edificio | sí |
| `platform_width` | Ancho del andén cuando OSM lo dibuja como una línea | 3 m |
| `platform_edge` | Franja de seguridad: `yellow`, `white` o `none` | `yellow` |

No se dibujan las vías en túnel (`tunnel`, `covered`, `layer` negativo) ni los andenes subterráneos
(`layer` o `level` negativos, `indoor=yes`). Un andén de `public_transport=platform` sin vía a menos
de 8 m es una parada de bus y queda como vereda.

### Trincheras y terraplenes (`earthworks`)

Donde OSM marca una vía o calle con `cutting=*` o `embankment=*`, el terreno se excava o se rellena bajo
ella antes de dibujar nada, y todo lo demás (calzada, balasto, árboles) cae solo en la zanja o sobre el
terraplén (ver `mapgen/earthworks.py`).

| Regla | Qué controla | Por omisión |
|---|---|---|
| `cutting_depth`, `embankment_height` | Cuánto baja la trinchera o sube el terraplén de una vía férrea | 5 m y 4 m |
| `road_share` | Fracción de esa diferencia para una calle | 0,7 |
| `slope` | Talud de tierra a cada lado: metros de base por metro de alto | 1,5 |
| `rail_grade`, `road_grade` | Pendiente con que la diferencia vuelve a cero en los extremos del tramo | 3 % y 6 % |

`left` o `right` (un solo lado) dejan la mitad de la diferencia. No se toca el terreno bajo edificios ni
agua, ni en puentes y túneles. El terraplén de un puente ferroviario usa el talud más suave que cabe
(1,5, 1,0 o 0,67) antes de pasar a muro.

### Catenarias, desvíos, topes, señales y pasos a nivel (`rail_gear`)

| Regla | Qué controla | Por omisión |
|---|---|---|
| `catenary` | Dibujar postes y cables donde la vía está electrificada (`electrified=contact_line` o `yes`, o `voltage`) | sí |
| `mast_spacing`, `tram_mast_spacing` | Distancia entre postes en tren y en tranvía | 50 m y 30 m |
| `max_masts` | Tope de postes por mapa | 3.000 |
| `third_rail` | Riel conductor con aisladores y cubierta en las vías con `electrified=rail` o `4th_rail` | sí |
| `viaduct_railings` | Pasamanos de acero sobre el parapeto de los puentes ferroviarios | sí |

Los postes van al lado de la vía, donde no tapan una calle, un edificio ni otra vía; el hilo de contacto
va en zigzag y en el tren lleva sustentador con péndolas. De los nodos de OSM salen: la caja del motor de
agujas (`railway=switch`), el tope con su placa (`buffer_stop`), la señal con su cabeza y luz verde
(`signal`, en el lado de `railway:signal:direction` y `position`; enana si solo tiene señales de
maniobra) y el paso a nivel (`level_crossing`): poste a la derecha del conductor con cruz de San Andrés
(`crossing:saltire`), luces rojas (`crossing:light`) y barrera levantada (`crossing:barrier`).

El tranvía va sobre pasto si OSM dice `surface=grass` (o `railway:surface`), sobre balasto si dice grava,
balasto, `railway:track_ballast=yes` o `embedded=no`, y a ras en losa en los demás casos.

## Aeropuertos y muelles

**Pintura de aeródromo** (OACI, igual en todo el mundo; ver `mapgen/airfield.py`): en la pista
(`aeroway=runway`), línea central blanca a trazos, bordes continuos, teclas de piano en cada umbral, el
número de pista en cada cabecera (cifras de 9 m, con su letra L, C o R más cerca del umbral) y franjas del
punto de visada a 400 m. El número sale de `ref` («09/27», «17L/35R»: cada parte va a la cabecera cuyo
rumbo más se le parece); sin `ref`, o si no calza con la pista, del rumbo en decenas de grados; en las calles de rodaje (`taxiway`), línea central amarilla y bordes
dobles si pasan de 15 m; en cada `aeroway=holding_position`, cuatro líneas de lado a lado; en cada
`aeroway=parking_position`, su línea guía amarilla (si es una vía) o una guía desde la calle de rodaje
más cercana (si es un nodo, a menos de 150 m) y una barra de detención; y una línea amarilla a un metro
del borde de cada plataforma (`apron`).

**Muelles** (`quays`): un tramo de orilla es muelle si a pocos metros tierra adentro hay suelo duro, o si
corre a menos de 4 m de un `man_made=quay` (aunque detrás haya pasto). El muro es del material de ese
muelle o del muro mapeado junto a él (`material` o `wall:material`): ladrillo, piedra, hormigón, madera o
tablestaca de acero; sin dato, ladrillo donde la mayoría de los edificios lo son y sillería en los demás.

## Puerto: barcos, contenedores y grúas (`harbour`)

Nadie mapea los barcos ni los contenedores (se mueven), pero se ven en la imagen satelital. Las reglas son
iguales en cualquier puerto (ver `mapgen/harbour.py`):

- **Barcos.** Sobre el mar o una dársena ancha, lo que no tiene el color del agua (más de `ship_contrast`
  de diferencia) y tiene forma de barco: de 10 a 400 m de largo (`ship_length`), al menos 2,2 veces más
  largo que ancho (4 veces si pasa de 60 m), y que llena al menos la mitad de su rectángulo contando las
  bodegas abiertas como casco. Dos barcos abarloados se separan por la rendija entre ellos o erosionando la
  mancha. Una mancha que toca la orilla y sale de ella en más de 45° es la pluma de una grúa, no un barco.
  Proa en la punta más angosta. El tipo sale de la forma y el color: portacontenedores si la cubierta es
  de colores vivos; bote bajo 30 m; buque gris si mide de 50 a 250 m, es al menos 5,5 veces más largo que
  ancho y su saturación mediana es menor que 0,12; granelero desde 90 m; carga general el resto. Casco con
  arrufo, borda y franja de obra viva; casa a popa de un piso cada 40 m de eslora (2 a 7), o al medio en el
  buque gris. Tope `max_ships` (80).
- **Contenedores.** En un terminal (`man_made=container_terminal`) o, si no hay, en un puerto
  (`industrial=port`, `landuse=harbour|port`), celdas de 40 pies alineadas con el patio. Una celda lleva una
  pila de 1 a 4 cajas (la de arriba del color visto, las de abajo de una paleta de 15 colores de flota) si es de color (saturación sobre `container_saturation`) o blanca y bastante más clara
  que el pavimento de ese patio, y solo si tiene otra pila al costado: una celda suelta o una raya de una
  caja de ancho no cuenta. Nunca sobre edificios, calles, vías férreas, agua ni los 35 m junto al agua, bajo el
  pórtico de las grúas. Tope `max_containers` (6000).
- **Grúas pórtico.** Una cada `crane_spacing` m (100) a lo largo del borde de cada terminal de contenedores
  que da al agua: cuatro patas a 30 m, viga a 40 m y pluma sobre el agua. Tope `max_cranes` (40).

`"harbour": {"ships": false}` (o `containers`, `cranes`) apaga cada parte; `"enabled": false`, todo.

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

### Cableado aéreo de barrio (`mapgen/overhead.py`, regla `overhead_lines`)

Esta parte sí se cambia desde `rules.json`. Donde la red de distribución es aérea se agregan postes
(`generated=yes`) por una vereda de las calles `residential`, `tertiary`, `unclassified` y `living_street`,
que luego se dibujan como cualquier poste de distribución (con lo de la sección anterior).

- **Dónde es aérea**, por celdas de 100 m (el barrio es la celda y sus ocho vecinas): sí, si hay un
  `power=pole` o una `minor_line` aérea en la celda o a menos de 150 m; no, si en la celda hay una calle o
  plaza `highway=pedestrian` o un cable de distribución subterráneo (`power=cable` o una línea con
  `location=underground`, hasta 36 kV); no, sin esos postes, en Países Bajos, Alemania, Bélgica,
  Luxemburgo, Dinamarca, Suiza, Austria, Reino Unido, Suecia, Singapur, Hong Kong, Macao y el Golfo; si no,
  sí cuando hay al menos 4 edificios, de alto medio hasta 12 m y que cubren hasta el 55 % del suelo, y solo
  en entorno urbano. `"enabled": true` la pone en todas partes y `false` en ninguna.
- **Dónde va cada poste:** en la vereda con más casas enfrente (si empatan, una fija por la vía), a 0,45 m
  del borde de la calzada, repartidos parejo cada ~35 m dejando 8 m libres más medio ancho de calle desde
  cada cruce. Se corre hasta 3 m a lo largo de la vereda para no caer en un tronco, un acceso de vehículos
  o un sendero que cruza (`highway=service|footway|path…`, no las veredas dibujadas aparte), a menos de
  6 m de un paradero ni a menos de 1,5 m de un farol; si no cabe, se omite. No se ponen donde OSM ya trae
  postes o una `minor_line` a menos de 15 m.
- **Farol en el poste:** si un farol está en la misma vereda a menos de 6 m, el poste toma su lugar y la
  luminaria queda montada en él; por eso los postes generados miden el alto del farol más 1,5 m (10 m).
- **Vanos:** entre postes vecinos de la misma calle hasta 55 m; en los cruces, el poste del extremo se une
  con el más cercano de otra calle a menos de 40 m si el cable no cruza un edificio. Un poste sin vecinos
  no se pone. Bajo los cables de energía van uno o dos de telecomunicaciones a 5,7 y 6,2 m, con más
  flecha, abrazaderas en el poste y a veces una caja de empalme (también en los postes de distribución de
  OSM en entorno urbano).
- Los cables de todo el tendido van en una malla por baldosa (`PowerLines_Cables_<x>_<y>`, del lado de
  `chunk_size`).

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

- Grúas de patio (RTG), grúas de granel y grúas de muelle donde no hay terminal de contenedores mapeado.
- Señales locales poco comunes (el PARE triangular japonés, avisos de obras, paneles de destino).
- Marcas de calzada con texto («SLOW», «BUS»).
- Muros de contención fuera del agua donde OSM no los dibuja: el talud de una trinchera es siempre de tierra.
