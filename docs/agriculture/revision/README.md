# Revisión agrícola sobre el terreno de #52

[Verificación posterior de tono, hileras e integración con #55](verification/README.md)

**Antes arriba, después abajo.** A la izquierda se ve la cámara a 3 m sobre el datum local, en el
centro la vista cenital y a la derecha la ortofoto cuando la hay. Las dos versiones usan la misma
cámara, luz, extracto y opciones por escena. Comparación temporal sobre `d4d5f42` de #52 con
la capa agrícola anterior (`f09c068`) y la revisada de #56. No se incorporó #52 a la rama.

[Viña reservada](hv.jpg) · [Espalderas](ri.jpg) · [Surcos](po.jpg) · [Peral](or.jpg) ·
[Huerto chileno](cl.jpg) · [Vidrio](gl.jpg) · [Cubierta curva](tu.jpg) · [Westland](nl.jpg)

![Dos parcelas con distinta dirección junto a la vía](ri.jpg)

## Qué se midió

La CLI lee la ortofoto norte arriba, resta la iluminación local y busca el pico de frecuencia
espacial dentro de cada polígono. El eje de las filas es perpendicular a la frecuencia dominante.
Se descartan señales débiles, mal resueltas o ambiguas. Cuando hay dos bordes por fila,
se exige evidencia de la frecuencia fundamental antes de duplicar el paso. Una etiqueta
explícita manda. La textura o el color por sí solos no identifican una especie.

[Control numérico](measure.py). En ventanas interiores se barrió el rumbo, se sumó el brillo
por perfiles y se obtuvo la distancia entre líneas por autocorrelación. Este segundo método usa
los mismos píxeles y no equivale a un levantamiento de campo. El error angular es módulo 180°.
La densidad es el número de filas por metro transversal, no el número de plantas por hectárea.
Se informa del error relativo absoluto de esa densidad. Las columnas comparan las estimaciones
usadas para generar la malla, antes y después, contra el control.

| Escena y referencia | Control | Error de rumbo | Error de densidad |
|---|---:|---:|---:|
| [hv · viña 21876690](hv.jpg) | 89,6° / 2,554 m | 2,96° → 0,40° | 2,17 % → 2,93 % |
| [ri · viña 1264330695](ri.jpg) | 176,2° / 2,503 m | 12,79° → 0,49° | 0,10 % → 0,38 % |
| [ri · viña 1264330700](ri.jpg) | 66,2° / 2,434 m | 2,36° → 0,59° | 2,65 % → 0,20 % |
| [ar · viña 1162458714](ar.jpg) | 17,3° / 2,847 m | 4,74° → 0,08° | 13,88 % → 0,77 % |
| [vi · viña 1162042718](vi.jpg) | 152,3° / 2,999 m | 64,18° → 0,09° | 19,95 % → 0,34 % |
| [po · BRP fb8e2e](po.jpg) | 4,3° / 0,751 m | 0,00° → 0,12° | 6,10 % → 0,27 % |
| [pd · BRP 7f3800](pd.jpg) | 9,9° / 0,753 m | 0,11° → 0,07° | 5,88 % → 0,58 % |
| [or · BRP 635005](or.jpg) | 8,3° / 3,320 m | 0,11° → 0,23° | 33,61 % → 0,71 % |

La viña **hv** se eligió por proximidad a la vía y etiqueta antes de ver la foto y después de
fijar el algoritmo (objeto Git de agriculture.py `48855a2dcd86a7ace20cfce9ed06108b950d6d51`).
Su orientación mejoró y el error de densidad aumentó. Las otras ventanas son diagnósticos,
no una muestra ciega. La viña **ar** reveló el problema de los dos bordes. Se corrigió y se volvió
a medir. En Liechtenstein se repitió el caso sin ortofoto, parcela local ni altimetría.

[Auditoría de huellas y referencias por parcela](audit.json). La proyección del GLB se comparó
contra la unión de las geometrías fuente de cada clase recortadas al cuadro. El máximo exceso
exterior fue 0,00121 m². La diferencia entre superficie original y visible incluye exclusiones
por vías, agua, otras construcciones y prioridad de huellas. Para el **túnel tu** se trazaron
también cuatro esquinas aparentes a mano en la ortofoto. La proyección geométrica mide 16,75 m²
contra 14,75 m² aparentes, distancia de centroides 0,62 m e intersección sobre unión 0,64.
El tamaño reducido, las sombras y la posición de la cubierta limitan la referencia. Se mantiene
la huella OSM. La curvatura procede de `roof:shape=round` en la vía 776850521. No hay confirmación
del material. En **gl** la vía 253305107 sí identifica el vidrio.

## Interpretación y límites

- Las viñas tienen hileras continuas, postes y menor detalle lejos de la vía. El registro no
  confirma el sistema de conducción. La representación en espaldera es ilustrativa. Los
  huertos usan copas de tamaño y posición variables, dos mallas instanciables y un límite por
  escena. En **or** se llegó a las 4.000 copias y parte de la superficie solo lleva suelo.
  En Chile la CLI con `--instancing` exportó 336 copas cercanas y 107 lejanas. No se cambió el
  generador general de árboles.
- En **po** y **pd** el registro agrario indica patatas y la imagen permite medir los surcos.
  No se levanta una plantación completa si no hay color vegetal suficiente. En [fa](fa.jpg) y
  [fb](fb.jpg) se aprecia tierra clara con trazas de laboreo. Se representa suelo expuesto
  sin inferir estado de arado, labor, especie ni fecha. La etiqueta inequívoca de arado
  y las aperturas de ventilación se comprobaron en pruebas sintéticas.
- La película es más difusa y opaca que el vidrio. Los perfiles opacos se retranquean, hay
  nervios en las cumbreras y se descartan caras posteriores para reducir solapes de alfa.
  La transmisión es aproximada mediante alfa y rugosidad, sin refracción física. En vistas
  desde dentro faltan caras, y otras cámaras o importadores pueden ordenar las transparencias
  de manera diferente. El color blanco de pantallas interiores que muestra la foto no se infiere.
- Solo se usan las fechas de fuentes explícitas. 2025-07-01 fija la simulación, no la captura
  de las imágenes. Los encuadres fuera de la vía ilustran la misma altura de cámara.

## Coste de escena completa

Godot 4.5.1 Forward+ Vulkan llvmpipe, 960 × 540. Una ejecución de CLI real por modelo y muestra de
llamadas por fotograma. La CPU incluye tiempo de usuario y sistema. RSS es memoria máxima del
proceso en Linux. La máquina tenía carga compartida. No son FPS ni mediciones de GPU dedicada.
En el peral las filas detectadas son más estrechas y sube el coste. En las cubiertas aumentan
los triángulos por los perfiles físicos. El ahorro geométrico de las viñas no se traduce en
menos CPU de generación.

| Imagen | Triángulos | Dibujo 3 m | Dibujo aérea | CPU s | RSS KiB | GLB MB |
|---|---:|---:|---:|---:|---:|---:|
| [ri](ri.jpg) | 195522 → 119384 | 221 → 207 | 406 → 379 | 10.01 → 10.69 | 126624 → 132048 | 10.28 → 8.87 |
| [vi](vi.jpg) | 135640 → 79136 | 287 → 287 | 338 → 338 | 24.45 → 25.43 | 233396 → 231472 | 10.49 → 9.26 |
| [ar](ar.jpg) | 132974 → 54956 | 89 → 82 | 118 → 112 | 6.15 → 6.58 | 123916 → 125600 | 6.4 → 4.6 |
| [tu](tu.jpg) | 3985 → 4053 | 168 → 168 | 185 → 185 | 16.76 → 17.29 | 223476 → 220376 | 4.07 → 4.11 |
| [po](po.jpg) | 100724 → 20060 | 41 → 31 | 41 → 33 | 2.72 → 3.12 | 109180 → 124060 | 3.64 → 1.55 |
| [pd](pd.jpg) | 122054 → 21286 | 47 → 37 | 47 → 37 | 3.14 → 3.37 | 106376 → 117348 | 4.17 → 1.6 |
| [or](or.jpg) | 88553 → 96364 | 29 → 30 | 31 → 31 | 2.23 → 2.76 | 94936 → 110948 | 3.13 → 4.04 |
| [cl](cl.jpg) | 98724 → 84987 | 133 → 133 | 121 → 121 | 6.06 → 6.55 | 123828 → 129564 | 5.19 → 5.16 |
| [li](li.jpg) | 142686 → 142686 | 519 → 519 | 545 → 545 | 27.18 → 27.16 | 260752 → 260864 | 13.72 → 13.97 |
| [nl](nl.jpg) | 152942 → 158299 | 324 → 324 | 527 → 527 | 24.49 → 25.76 | 241020 → 247044 | 13.35 → 13.93 |
| [gl](gl.jpg) | 27281 → 30115 | 191 → 191 | 213 → 213 | 20.69 → 20.22 | 225940 → 226056 | 6.35 → 6.77 |
| [fa](fa.jpg) | 89698 → 89962 | 329 → 334 | 344 → 349 | 8.88 → 8.43 | 126992 → 126096 | 6.85 → 6.96 |
| [fb](fb.jpg) | 9756 → 9372 | 20 → 25 | 20 → 25 | 2.77 → 2.54 | 105924 → 107116 | 0.93 → 1.03 |
| [hv](hv.jpg) | 232103 → 204615 | 348 → 349 | 346 → 346 | 8.44 → 8.17 | 124852 → 129624 | 13.13 → 12.72 |

## Reproducción y créditos

[Parámetros, costes, URLs y SHA-256 de ortofotos](metrics.json). Datos de [OSM © colaboradores,
ODbL](https://www.openstreetmap.org/copyright) vía Geofabrik. [PNOA MA © IGN, scne.es](https://www.ign.es/wms-inspire/pnoa-ma?SERVICE=WMS&REQUEST=GetCapabilities)
para España y [Beeldmateriaal.nl 2025](https://www.nationaalgeoregister.nl/geonetwork/srv/api/records/7b424340-25c5-4c95-8dbf-bf1d87888566/formatters/xml)
para Países Bajos, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Ortofotos recortadas
y reducidas para comparar, con extracción de patrones y tonos. [BRP RVO vía PDOK](https://api.pdok.nl/rvo/gewaspercelen/ogc/v1/collections?f=json)
con Public Domain Mark 1.0. Elevación Mapzen Terrain Tiles. Europe terrain data produced using Copernicus
data and information funded by the European Union – EU-DEM layers. Global GMTED2010 and SRTM terrain
data courtesy of the U.S. Geological Survey. [Fuentes y atribución completas](../README.md).

Con mapgen instalado, desde una carpeta nueva y con ROOT apuntando al checkout de #56,
crear dos copias temporales de #52. Los datos públicos de última versión pueden cambiar.
Para **ri, vi, ar, hv, fa, fb** se usó el [extracto de La Rioja](https://download.geofabrik.de/europe/spain/la-rioja-latest.osm.pbf)
con SHA-256 `b64fa2dc0512fe7fba8d3ea0b28ed7eb233f25de891ff42090f2f0caa468aed4`.
Ejemplo para repetir **ri** con los scripts de esta carpeta y ambos commits disponibles.

```sh
QA="$ROOT/docs/agriculture/revision"
git -C "$ROOT" fetch origin refs/pull/52/head
for v in prev rev
do
  git -C "$ROOT" worktree add --detach "$PWD/$v" d4d5f42
  tip=f09c068
  if [ "$v" = rev ]; then tip=HEAD; fi
  git -C "$ROOT" diff c0a1646 "$tip" -- mapgen | git -C "$PWD/$v" apply -3
done
osmium extract -b -2.95,42.41,-2.53,42.63 rioja.pbf -o ri.osm.pbf
osmium export ri.osm.pbf -a id,type -f geojsonseq -o ri.seq
python "$QA/prepare.py" ri
PYTHONPATH="$PWD/prev" python "$QA/bench.py" ri 100 prev
PYTHONPATH="$PWD/rev" python "$QA/bench.py" ri 100 rev
echo 'config_version=5' > project.godot
godot --rendering-method forward_plus --resolution 960x540 --script "$QA/render.gd" -- "$PWD/riprev" "$PWD/rirev"
python "$QA/../check.py" rirev
```

Para las demás escenas usar el código, centro y radio de metrics.json. Extraer de Zuid-Holland
con las cajas `4.47,52.26,4.51,52.29` (tu), `4.49,52.02,4.51,52.04` (gl) o
`4.34,51.75,4.39,51.82` (po, pd, or). Reutilizar las cajas de la prueba inicial para cl, nl y li.
Con los archivos de las ocho ventanas disponibles, ejecutar `python "$QA/measure.py"` para el control
de dirección y densidad y, con turev.glb presente, el techo del túnel.
