# Corredores viales

Se comparan tres recortes de 300 × 300 m con la base `048ca75` de #25. Son calles de [© colaboradores de OpenStreetMap, ODbL](https://www.openstreetmap.org/copyright). Usamos las vías y nodos del API público, sin relaciones, con el país suministrado al lector. La prueba de `scene.generate` usa suelo plano, texturas procedurales, sin edificios, mobiliario ni árboles. Las capturas muestran el modelo, sin fotos de referencia ni verificación en terreno.

| Recorte | Vías leídas | Pintura duplicada en m² | Triángulos de escena | Llamadas de dibujo | Constructor vial en s |
|---|---:|---:|---:|---:|---:|
| Santiago, Alameda | 131 | 150,4309 → 0,0011 | 58 492 → 57 609 | 18 → 18 | 1,383 → 1,249 |
| Valparaíso | 83 | 8,3781 → 0,0004 | 37 275 → 37 289 | 14 → 14 | 1,192 → 0,903 |
| Londres | 117 | 16,9708 → 0,0003 | 35 395 → 35 265 | 17 → 17 | 0,955 → 1,114 |

Se suma el área proyectada de los triángulos de Markings y se resta su unión a precisión de 0,01 mm. El resultado cuenta capas extra y puede incluir trazos que se cruzan en planta. En Santiago los tramos con `psv:lanes=yes|yes|designated|designated|designated` repetían separadores entre pistas y líneas discontinuas debajo de las continuas. En Londres también hay pintura de ciclovía fuera de la calzada. Al restar Roads y ColouredLanes de Markings en los GLB, la pintura sin soporte en planta pasa de 0,03853 a 0,00007 m² en Londres y permanece en cero en ambos recortes chilenos. Esto no mide la altura sobre el terreno.

Los tiempos son una ejecución por versión en paralelo, con carga variable. No permiten afirmar una aceleración. Godot 4.7.2 usó Compatibility con Mesa llvmpipe, cámara cenital de 800 × 800 y ocho fotogramas por modelo. Los tres archivos de grafo coinciden byte por byte entre versiones.

## Imágenes

Izquierda antes y derecha después. El diagnóstico en planta resalta en fucsia los solapes de pintura mayores a 1 cm² por par de triángulos. Se exagera el grosor para verlos y se omiten materiales, puentes y senderos. Las capturas de Godot muestran la escena completa.

![Alameda, solapes](corridors/stgo-paint.jpg)

| Lugar | Captura de Godot | Diagnóstico |
|---|---|---|
| Santiago | [Escena](corridors/stgo.jpg) | [Pintura](corridors/stgo-paint.jpg) |
| Valparaíso | [Escena](corridors/valpo.jpg) | [Pintura](corridors/valpo-paint.jpg) |
| Londres | [Escena](corridors/london.jpg) | [Pintura](corridors/london-paint.jpg) |

## Ladera de Valparaíso

Repetimos el mismo recorte con la [baldosa pública Terrarium](https://s3.amazonaws.com/elevation-tiles-prod/terrarium/14/4932/9786.png) y el suavizado habitual del generador. Desnivel de 64,54 m sobre la grilla de 4 m. El modelo de elevación es una aproximación del terreno, sin mediciones de rasante en terreno.

En ambas versiones, ninguno de los 4557 centroides de Roads quedó bajo la superficie de altura muestreada. La separación mínima fue 4,16 cm. Para Markings también fueron cero, sobre 1619 y 1616 triángulos respectivamente, con mínimo de 6,51 cm. Esto conserva la cobertura de #25 en la muestra. Los centroides no prueban que todos los puntos estén libres de intersección. El solape proyectado de pintura pasó de 8,378 a 0,0004 m². El constructor tardó 2,212 y 2,235 s, el modelo pasó de 47 486 a 47 483 triángulos, con 15 llamadas de dibujo en ambas versiones y grafo idéntico.

![Godot con elevación, antes y después](corridors/valpo-dem.jpg)

## Integración y límites

- Navegación y vehículos siguen leyendo las geometrías OSM originales y el grafo. Los ensanches visuales no crean pistas ni conexiones. Se mantienen nombres de mallas y materiales. No se editan tráfico, SMS2 ni Merval. Las señales y los datos de cruces siguen a cargo de #19. Su revisión `783ec70` pasó 17 pruebas junto a esta rama en un árbol temporal sin modificar las ramas.
- Los cambios de ancho usan una transición lineal de hasta 12 m hacia el tramo estrecho. Requieren dos extremos coincidentes, misma clase y sentido compatible, ángulo máximo de 12° y espacio disponible. Se omiten pistas laterales, estacionamiento, cruces, puentes y nodos de control. El ancho y la longitud son supuestos visuales. En Santiago la calzada gana 8,64 m² y la vereda 8,26 m².
- Se suavizan únicamente vértices libres de anillos completos con límite de 18 cm o el valor menor de `curve_limit`. Los anillos fragmentados conservan su forma. Los senderos de tierra se recortan también contra ciclovías independientes coloreadas. Las demarcaciones amarillas tienen prioridad en solapes con pintura blanca.
- Rotonda, rampas de ancho, cruce de tierra con ciclovía y relieve ondulado se validan con **casos sintéticos**. Falta revisar mapas extensos en GPU física y calles con ensanches complejos. No se infiere que todo solape o hundimiento haya desaparecido.

## Repetición

Con el paquete instalado en modo editable, descargar cada recorte una sola vez y usar el mismo XML para ambas versiones. Los datos públicos pueden cambiar.

```sh
mkdir -p /tmp/osm /tmp/viewer
api=https://api.openstreetmap.org/api/0.6/map
curl -fsSL "$api?bbox=-70.655,-33.447,-70.650,-33.444" -o /tmp/osm/stgo
curl -fsSL "$api?bbox=-71.631,-33.042,-71.626,-33.039" -o /tmp/osm/valpo
curl -fsSL "$api?bbox=-0.127,51.502,-0.122,51.505" -o /tmp/osm/london
git worktree add --detach /tmp/before 048ca75
PYTHONPATH=/tmp/before python examples/corridor_review.py /tmp/osm /tmp/pre
PYTHONPATH=. python examples/corridor_review.py /tmp/osm /tmp/post
PYTHONPATH=/tmp/before python examples/corridor_review.py /tmp/osm /tmp/dempre valpo --relief
PYTHONPATH=. python examples/corridor_review.py /tmp/osm /tmp/dempost valpo --relief
for name in stgo valpo london; do cmp /tmp/pre/${name}_grafo.json /tmp/post/${name}_grafo.json; done
echo 'config_version=5' > /tmp/viewer/project.godot
godot --path /tmp/viewer --rendering-method gl_compatibility --resolution 800x800 --script "$PWD/examples/corridor_review.gd" -- /tmp/pre/*.glb /tmp/post/*.glb /tmp/dempre/*.glb /tmp/dempost/*.glb
python -m pytest -q tests/test_corridors.py tests/test_street_continuity.py
```

SHA-256 de los XML usados, en el mismo orden de descarga

```
258976501089be931797c45410152e52e546cc15b0d69076107fe9fa7ea27c16
71f64df488207b8efa963b957b9610d1236b624e7882749a97474d2b5ef9be5e
c1fd10a2b244dfb53b185b7efd245316181f3947eee4c31ff5b08df4743edb0a
```
