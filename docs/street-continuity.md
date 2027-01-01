# Continuidad de superficies viales

Las calles, pistas, ciclovías y soleras se construyen desde un eje visual
común. En un nodo sin bifurcación, los dos tramos del mismo tipo y ancho
comparten una curva cuadrática muestreada y una tangente. La regla
`curve_limit` limita cuánto puede alejarse del vértice en metros. El valor
por defecto es 0,8 y cero desactiva el suavizado. El grafo de navegación
conserva los datos OSM. No se unen extremos desconectados.

Se conservan los nodos de cruces, señales y paraderos que comparten
coordenadas con el eje. Se excluyen puentes, rotondas, calzadas sin
pavimentar, curvas de menos de 5° o más de 110° y segmentos muy cortos.
Las veredas explícitas de tipo `footway=sidewalk` se combinan con las
generadas antes de restar agua, edificios, calzada y reservas ferroviarias.
También se recortan los senderos de tierra después de deformar sus bordes.

El color de la pista de bus sigue al tramo etiquetado a través de los cruces,
mientras las demarcaciones respetan las zonas de detención. La vía exclusiva
`highway=busway` recibe el color de bus en todo el ancho. Se mantienen las
reglas de color del país, incluido `none`. Para probar, usar
`{"bus_lanes":{"colour":"red"}}`.

## Comprobación

Desde la raíz, con el proyecto instalado en modo editable:

```sh
python -m pytest -q tests/test_street_continuity.py
python examples/street_review.py /tmp/calles
```

El ejemplo llama al constructor vial y exporta GLB con materiales de
contraste. Los casos usan una grilla de 2 m en un área de 96 × 96 m.
Recuento de triángulos con el terreno incluido, en Godot 4.7.2.

| Archivo | Caso | Base 81d768d | Con el cambio |
|---|---|---:|---:|
| 0.glb | Curva dividida en tres vías | 5476 | 5896 |
| 1.glb | Ondulación de 28 cm y pendiente del 4 % | 5232 | 7242 |
| 2.glb | Veredas separadas junto a ciclovías | 5588 | 6579 |
| 3.glb | Intersección con pista de bus | 5582 | 5526 |

En el caso 1 se compara la unión de los triángulos proyectados con la
calzada y se mide la intersección entre asfalto y color. Ambas diferencias
quedan bajo 0,001 m². En la base, 35 de 131 centroides del asfalto y
la pista estaban bajo el terreno. Ahora los 1108 quedan a 5 cm sobre él.
La subdivisión adicional sigue los planos del terreno cuando la variación
respecto del plano local supera 2,5 cm. La prueba de centroides no garantiza
la cobertura en cualquier mapa. Medir el costo en los corredores finales,
especialmente con relieve de alta resolución.
