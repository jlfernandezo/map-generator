# Edificios que se ven desde el tren

La [revisión siguiente](calzada-y-fachadas.md) muestra los cambios en Avenida España, los centros comerciales y los campus. Las comparaciones de esta página corresponden a la primera etapa.

En cada comparación, **arriba** se ve la primera versión del PR (árbol de `f93f4c8`) y **abajo** las fachadas nuevas. Las vistas se tomaron en Godot 4.7.2 Forward+ a 1.280 × 720 con la misma caché, cámara e iluminación en cada par. La cámara está 2,30 m sobre el perfil del riel generado. Se gira hacia el recinto con 43° de campo vertical para inspeccionar las fachadas. Las [tomas en el eje de marcha](cabina.md) complementan esta prueba lateral.

## L5 · Plaza Vespucio

La planta baja ocupa casi toda la manzana. Desde la vía se distingue el ala de seis niveles que sobresale por detrás. Se aprovechan las alturas de las partes de OSM para que la planta baja y los comercios interiores no oculten el nombre del conjunto. El estacionamiento conserva su uso.

[![Plaza Vespucio desde la vía](entorno/l5.jpg)](entorno/l5.jpg)

## L5 · Florida Center

El rótulo usa el nombre de la [huella en OSM](https://www.openstreetmap.org/way/36920839), Cenco Florida. Los montantes enmarcan el paño de vidrio y el nombre se proyecta por delante de la envolvente.

[![Frente de Florida Center](entorno/mall.jpg)](entorno/mall.jpg)

## L5 · INACAP Santiago Sur

Se mantiene el ladrillo en los extremos. La fachada larga alterna bandas oscuras, franjas horizontales y quiebrasoles verticales. La referencia de [GRAA](https://www.graa.cl/proyectos/inacap-santiago-sur/) orienta la composición. Las proporciones son aproximadas.

[![INACAP con fachada de ladrillo y quiebrasoles](entorno/inacap.jpg)](entorno/inacap.jpg)

## L5 · Universidad Técnica Federico Santa María, San Joaquín

En el costado del campus que enfrenta la línea se distinguen marcos de hormigón y paños oscuros. La abreviatura se asignó al edificio F como ayuda de reconocimiento. Su ubicación exacta y la del rótulo de INACAP son decisiones de representación. [Referencia del campus](https://arquitectura.usm.cl/departamento/galeria/) y [edificio K](https://infraestructura.usm.cl/obra-edificio-k/).

[![Campus San Joaquín](entorno/usm.jpg)](entorno/usm.jpg)

## Limache–Puerto · Casa Central de la USM

La [reseña de la universidad](https://infraestructura.usm.cl/noticias/universidad-tecnica-federico-santa-maria-un-icono-arquitectonico-y-un-emblema-de-valparaiso/) documenta el estilo neogótico. Las etiquetas de ejemplo lo aplican a tres huellas. Se representan vanos apuntados, pilares y cornisas sobre el cerro. La pendiente, la vegetación y los vehículos limitan la vista. En el primer plano persisten irregularidades de la calzada y vehículos parcialmente hundidos, visibles en ambas versiones.

[![Casa Central sobre la ladera desde el tren](entorno/oeste2.jpg)](entorno/oeste2.jpg)

## Cómo se eligen las fachadas

El generador conserva los ejes ferroviarios cercanos antes de recortar las piezas de un corredor. Así el edificio sigue orientado hacia la línea aunque la vía quede en la pieza vecina, como en la pieza 31 de L5. La malla ferroviaria se sigue recortando de forma independiente. Se excluyen túneles, vías cubiertas y de servicio. Para cada recinto elegible se priorizan hasta cuatro paños de al menos 12 m a una distancia de 4 a 220 m, de acuerdo con su orientación, tamaño y proximidad. Es una estimación geométrica. Otros edificios y árboles pueden ocultar parte del frente.

La selección se aplica en cualquier ciudad con edificios emblemáticos y detalles de fachada habilitados. La forma y el material dependen de las huellas y etiquetas disponibles. Los rótulos de texto funcionan sin descargar imágenes. Los ejemplos [Santiago](ejemplos/santiago_etiquetas.json) y [Valparaíso](ejemplos/valparaiso_etiquetas.json) contienen los datos locales. Los modelos son interpretaciones procedurales.

## Costo adicional

Comparación con la versión anterior de este PR. Para aislar el costo de la arquitectura se mantienen las condiciones de [la medición original](franjas.md#costo-de-geometría). Se revisaron los metadatos de las 105 piezas de Santiago y se regeneraron las 57 con candidatos comerciales o educativos. Se conservaron las otras 48. Son sumas de GLB individuales, en MB decimales.

| Franja | MB antes | MB después | Triángulos antes | Triángulos después |
|---|---:|---:|---:|---:|
| L2 | 115,64 | 115,65 | 2.616.290 | 2.616.426 |
| L4 | 227,43 | 227,51 | 5.224.576 | 5.225.558 |
| L4A | 113,13 | 113,18 | 2.537.915 | 2.538.595 |
| L5 | 208,68 | 209,06 | 4.854.528 | 4.859.690 |
| **Total** | **664,88** | **665,40** | **15.233.309** | **15.240.269** |

Las capturas de esta página se hicieron en mapas individuales con relieve, vegetación, tráfico y autos estacionados. Se usó `scene.Options` con `rails.cab_views`, texturas de 512 px y sin logos, fotos, edificios ML, grafo, LOD ni colisiones. Cada posición se muestreó sobre el eje generado y se expresa en metros locales de Godot. El campo «objetivo» es el punto hacia el que mira la cámara.

| Escena | Centro y radio | MB antes → después | Triángulos antes → después |
|---|---|---:|---:|
| Campus | −33.4916, −70.6184 · 280 m | 29,16 → 29,39 | 427.188 → 430.424 |
| Florida Center | −33.51065, −70.60750 · 320 m | 48,28 → 48,35 | 770.163 → 771.059 |
| Plaza Vespucio | −33.51745, −70.59895 · 360 m | 49,04 → 49,12 | 790.123 → 790.995 |
| Casa Central | −33.0339, −71.5958 · 405 m | 47,49 → 47,64 | 816.374 → 817.074 |

| Vista | Posición | Objetivo |
|---|---|---|
| Plaza Vespucio | −220.3, 5.5, 23.7 | −68, 8, 99 |
| Florida Center | −150.4, 17.3, 0.3 | −100, 8, −57 |
| INACAP | 64.8, 13.2, −77.5 | 125, 11, −149 |
| San Joaquín | 50.4, 13.2, −152.9 | 11, 10, −143 |
| Casa Central | −39.7, 4.1, 16.6 | 20, 40, 105 |

Datos © [colaboradores de OpenStreetMap](https://www.openstreetmap.org/copyright).
