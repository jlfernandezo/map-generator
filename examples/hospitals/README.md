> Primera iteración histórica. Ver la [evaluación actual con entorno y pruebas sin anotaciones](campus/README.md).

# Hospitales y clínicas

Las imágenes son modelos de huellas reales aisladas. Cada par muestra a la izquierda la base `4f2475f` y a la derecha esta rama, con iguales datos, encuadre ortográfico y resolución de 900 × 540 por vista. No representan el recinto completo ni sirven para orientarse en él. Los archivos *.osm.json son extractos de [OpenStreetMap © sus colaboradores, ODbL 1.0](https://www.openstreetmap.org/copyright), con versión y fecha de cada elemento, obtenidos de la API 0.6. Solo se conservaron la geometría y etiquetas pertinentes. Las fotografías se consultan en sus fuentes y no se distribuyen aquí.

## Santiago · Hospital Clínico de la Universidad de Chile

![Santiago antes y después](santiago.jpg)

La [relación 10137438](https://www.openstreetmap.org/relation/10137438) aporta tres plantas y la planta de 13.255 m² con alas y un patio. El modelo conserva el vacío y usa ventanas pareadas también hacia el patio. La altura de 10,2 m es una estimación del motor. La [fotografía institucional, p. 2](https://medicina.uchile.cl/dam/jcr%3Ac5997a7a-e5d4-4c6b-967e-88912ae93f00/presentacin-hcuch.pdf#page=2) permite apreciar la rotulación superior. Su posición exacta y las variaciones de altura entre alas quedan sin resolver.

## Londres · Evelina London Children’s Hospital

![Londres antes y después](london.jpg)

La [vía 116629214](https://www.openstreetmap.org/way/116629214) aporta siete plantas. El motor estima 23 m. [Architects for Health](https://www.architectsforhealth.com/2002/11/evelina-childrens-hospital/) describe cuatro plantas de invernadero en el lado sur. La [vista aérea de Lambeth, p. 13](https://www.lambeth.gov.uk/sites/default/files/2024-03/lambeth-sadpd-psv-sa2-st-thomas-hospital-se1.pdf#page=13) muestra terracota y cubierta curva. En ambas ejecuciones se aplica london.rules.json con un tono aproximado y la normal del muro sur estimada a partir de la huella. Esta rama representa el acristalamiento en plano. Faltan la curva de la cubierta, el retranqueo y la modulación medida del vidrio.

## Berlín · Charité Bettenhochhaus

![Berlín antes y después](berlin.jpg)

La [vía 26211974](https://www.openstreetmap.org/way/26211974) aporta 21 pisos, 75 m, revoque gris claro y techo plano. Se respeta ese alto declarado aunque [Priedemann, p. 15](https://priedemann.net/media/priedemann_leistungen_referenzen_mp.pdf#page=15) describe una altura aproximada de 86 m. La referencia permite comparar las bandas de la fachada renovada. La separación de ventanas es estimada y falta el rótulo de coronación. No hay mediciones de campo independientes en estos tres casos.

## Coste del archivo completo con suelo

| Ciudad | Triángulos antes → después | Superficies Godot | Materiales usados | IoU cubierta / OSM en ambas |
| --- | ---: | ---: | ---: | ---: |
| Santiago | 39146 → 34604 | 15 → 13 | 8 → 6 | 0,999799 |
| Londres | 4618 → 4495 | 12 → 12 | 9 → 9 | 0,999963 |
| Berlín | 3714 → 3124 | 8 → 6 | 8 → 6 | 0,999009 |

Godot 4.7.2 en modo headless importó las seis escenas. Las superficies aproximan las llamadas de dibujo por pasada. No se midieron llamadas de GPU, FPS ni ejecución en SMS2 o Merval. La intersección sobre unión se calcula proyectando los triángulos de techo del GLB sobre la huella OSM original. El cambio de área por diferencia simétrica entre versiones fue menor que 0,01 m² en cada caso. La simplificación de 15 cm del motor sigue vigente.

El atlas de 512 × 512 se comparte por patrón y aprovecha los UV de los muros, sin geometría por ventana. El LOD lejano retiene los muros con textura y descarta las mallas Details de vidrio y remates. El acristalamiento de referencia tiene un máximo de 40 montantes y 21 travesaños. El test de LOD verifica el filtro de capas, no una ruta completa en tren.

## Integración

architecture.classify mantiene la prioridad de building:part. Reconoce también edificios de clínica y usos clínicos explícitos en edificios genéricos. Un punto médico suelto no convierte viviendas en hospitales. scene.generate llama a hospitals.py con detalles de fachada activos. La geometría y alturas de cada parte siguen la ruta común. No se inventan alas, plantas de conexión ni puertas a partir de calles, del país o de emergency=yes. Las elevaciones aceptadas tienen prioridad, así como los perfiles y materiales específicos frente al atlas. El sistema común mantiene los logos institucionales cuando existen.

Las siguientes etiquetas opcionales se aplican mediante `--rules` en `tags` por objeto, como en london.rules.json. Usar únicamente observaciones autorizadas del exterior visible.

- `mapgen:ward_windows` permite `paired` o `ribbon`. En ausencia de referencia se estiman ventanas pareadas en clínicas o hasta cuatro pisos, y corridas en el resto. Se cuentan como hospital_levels_mapped o hospital_levels_estimated según el origen del número de pisos.
- `mapgen:atrium` recibe el rumbo exterior en grados horarios desde el norte y el número de pisos superiores vidriados, separados por coma. Requiere building:levels.
- `mapgen:canopy:public` y `mapgen:canopy:ambulance` reciben rumbo, fracción del segmento desde su inicio en sentido antihorario, ancho, fondo y altura libre en metros, separados por comas. La primera añade puertas exteriores. La segunda representa solo la cubierta. Se descartan coincidencias ambiguas, medianeras e intersecciones con edificios. `mapgen:fascia:public` o `mapgen:fascia:ambulance` permiten el color documentado de la banda. Estas opciones solo se ensayan con polígonos sintéticos en tests. Ninguno de los ejemplos reales incorpora ubicaciones de accesos.
- `mapgen:sign:H` exige rumbo, fracción del segmento, altura de la base sobre el suelo y tamaño en metros. Solo reproduce una H blanca sobre el color observado indicado en `mapgen:sign:colour`. Se prueba con geometría sintética. Nunca se asigna una H por tipo o país.
- No se extrae automáticamente información de fotos externas. Faltan letras y señales específicas cuando no hay evidencia localizada, y las bandas de color por sí solas no indican el uso de un acceso.

## Reproducción

Desde la raíz, con dependencias de desarrollo instaladas y Blender 4.3.2, usar directorios nuevos. El script prepara una caché local de la consulta OSM con la huella aislada y ejecuta `mapgen generate` por cli.main en modo offline y terreno plano. Desactiva fotos automáticas, hitos, vegetación, edificios adicionales y detalles del techo. No evalúa la disponibilidad de Overpass ni la selección de edificios desde la interfaz web.

```sh
git worktree add --detach /tmp/hbase 4f2475f6feef82054fc2ff6cf559b3e6af99fe47
PYTHONPATH=/tmp/hbase python examples/hospitals/compare.py /tmp/before
PYTHONPATH=. python examples/hospitals/compare.py /tmp/after
PYTHONPATH=. python examples/hospitals/verify.py /tmp/before /tmp/after
blender -b -P examples/hospitals/render.py -- /tmp/before /tmp/after
godot --headless --script "$PWD/examples/hospitals/check.gd" -- /tmp/before/*/model.glb /tmp/after/*/model.glb
python -m pytest -q tests/test_hospitals.py tests/test_architecture.py
```
