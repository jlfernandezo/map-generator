# Entorno a la altura de la cabina

En las siete zonas se comparan **14 cámaras**. A la izquierda está la base `ce8f40d` y a la derecha el cambio de arquitectura y vías, sin el PR de relieve por manzanas. Arriba se sigue el orden de los nodos de la vía y abajo se mira en sentido contrario. Cada imagen se puede ampliar.

Las capturas se hicieron con Godot 4.7.2 Forward+ a 800 × 450, pasando el JSON nuevo a las dos versiones del GLB. El ojo va a 2,30 m sobre el riel generado y el objetivo sigue la vía 40 m. Es una altura configurable para revisar el entorno. Falta verificar la altura exacta dentro del tren de SMS2 y recorrer las transiciones entre piezas en el simulador.

## L2 · Parque O’Higgins

Centro -33.4626301, -70.6568885 · radio 320 m · [vía 1173506860](https://www.openstreetmap.org/way/1173506860)

[![L2 · Parque O’Higgins en ambos sentidos](cabina/l2.jpg)](cabina/l2.jpg)

## L4 · Vespucio

Centro -33.4833273, -70.5789808 · radio 384 m · [vía 734207230](https://www.openstreetmap.org/way/734207230)

[![L4 · Vespucio en ambos sentidos](cabina/l4.jpg)](cabina/l4.jpg)

## L4A · La Granja

Centro -33.5419693, -70.6217266 · radio 384 m · [vía 577539335](https://www.openstreetmap.org/way/577539335)

[![L4A · La Granja en ambos sentidos](cabina/l4a.jpg)](cabina/l4a.jpg)

## L5 · Camino Agrícola

Centro -33.4913762, -70.6169005 · radio 384 m · [vía 331091812](https://www.openstreetmap.org/way/331091812)

[![L5 · Camino Agrícola en ambos sentidos](cabina/l5.jpg)](cabina/l5.jpg)

## Limache–Puerto · costa

Centro -33.0289743, -71.5868732 · radio 300 m · [vía 482978771](https://www.openstreetmap.org/way/482978771)

[![Limache–Puerto · costa en ambos sentidos](cabina/bahia.jpg)](cabina/bahia.jpg)

## Limache–Puerto · sector puerto

Centro -33.0438710, -71.6130931 · radio 300 m · [vía 421305965](https://www.openstreetmap.org/way/421305965)

[![Limache–Puerto · sector puerto en ambos sentidos](cabina/puerto.jpg)](cabina/puerto.jpg)

## Limache–Puerto · interior

Centro -33.0391320, -71.4748964 · radio 300 m · [vía 384205082](https://www.openstreetmap.org/way/384205082)

[![Limache–Puerto · interior en ambos sentidos](cabina/valle.jpg)](cabina/valle.jpg)

## Qué se ve desde la vía

- En L4 una vía con `tracks=2` tenía otra vía trazada por separado a unos 3,6 m. La escena pasa de 2.326 a 1.549 m de rieles al evitar la tercera vía superpuesta.
- En Camino Agrícola el polígono [172170159](https://www.openstreetmap.org/way/172170159) abarca los dos ejes. La losa cubría los rieles. El recorte de los andenes del metro reserva medio ancho de trocha y 85 cm adicionales a cada lado del eje. Se mantiene el espacio libre en la cubierta.
- En la costa de Valparaíso un valor aislado de unos −15.917 m en el modelo de elevación deformaba las calles y la plataforma. El mínimo del terreno generado pasa de −88,40 a −5,42 m respecto del origen. El filtro exige un entorno somero coherente y un salto superior a 450 m. Este control es independiente del ajuste de relieve con calles.
- Las otras vistas permiten revisar los cruces, fachadas, vegetación y tráfico próximos. Se conservan las limitaciones de OSM en alturas, vías y edificios sin etiquetas. Las [fotos de Santiago](franjas.md) y la [estación Portales](https://commons.wikimedia.org/wiki/File%3AEstacion_Portales_Metro_Valparaiso.jpg) sirven como referencia del entorno.

## Mediciones

| Muestra | MB antes | Triángulos antes | MB después | Triángulos después |
|---|---:|---:|---:|---:|
| L2 · Parque O’Higgins | 36.55 | 735,211 | 36.55 | 735,214 |
| L4 · Vespucio | 20.74 | 395,494 | 21.27 | 402,330 |
| L4A · La Granja | 8.60 | 156,421 | 8.26 | 148,711 |
| L5 · Camino Agrícola | 13.18 | 259,307 | 13.21 | 258,700 |
| Limache–Puerto · costa | 23.41 | 301,894 | 23.34 | 301,278 |
| Limache–Puerto · sector puerto | 35.04 | 531,326 | 34.89 | 527,025 |
| Limache–Puerto · interior | 45.21 | 720,491 | 45.07 | 718,134 |

Estas muestras incluyen relieve en malla de 4 m, tráfico, autos estacionados, árboles y texturas procedurales de 512 px. Se utilizó la misma caché con fotos, logotipos, edificios de aprendizaje automático, colisiones, grafo y LOD desactivados. Los MB son decimales. Las cuatro piezas de Santiago siguen el recorte de [las franjas](franjas.md) con datum local en el centro y sus etiquetas de ejemplo. Las tres zonas de Valparaíso son mapas cuadrados independientes, sin retoques locales. Se verificó el plan de 98 piezas de superficie de [la ruta](ejemplos/metro_valparaiso.geojson), sin generar la línea completa.

[Cómo repetir las capturas](../README.es.md#prueba-del-entorno-desde-la-cabina) · Datos © [colaboradores de OpenStreetMap](https://www.openstreetmap.org/copyright).
