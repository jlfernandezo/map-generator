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
| `driving_side` | Lado de conducción; decide dónde van semáforos y paraderos | `right` |
| `lane_width` | Ancho de pista | 3,3 m |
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

## Lo que todavía no cubren las reglas

- Bandejones centrales, ciclovías pintadas en la calzada y estacionamientos.
- Flechas de pista, líneas de detención y señales verticales.
- Puentes y pasos a desnivel: siguen el terreno.
