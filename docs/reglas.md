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
| `street_trees.offset` | Distancia del árbol de vereda al borde de la calzada | 1 m |

## De dónde sale cada elemento

| Elemento | Origen |
|---|---|
| Pasos de cebra | Nodos `highway=crossing` (salvo `crossing=unmarked` o `no`) |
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

## Lo que todavía no cubren las reglas

- Bandejones centrales, ciclovías pintadas en la calzada y estacionamientos.
- Flechas de pista, líneas de detención y señales verticales.
- Puentes y pasos a desnivel: siguen el terreno.
