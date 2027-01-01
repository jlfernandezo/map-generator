# Arbolado local en cuatro recortes

[Uso y fuentes originales](regional-trees.md) · [Registro de CLI, Godot y distancias](regional-trees/review.txt)

En París se recuperan las 14 coincidencias perdidas. En Singapur, el registro patrimonial permite situar
16 ejemplares del Padang. Sigue faltando un censo completo. En Melbourne quedan 47 registros municipales
sin coincidencia incluso al suministrar el CSV. No se han reubicado para mejorar las cifras.

## Comparativas

Santiago y París parten de efe6ba3. Padang y Melbourne comparan esta misma versión a ciegas y con
inventario. Las cámaras están fijas a 3,1 m y a 118 m (200 m en Melbourne). Las [fotos de referencia](regional-trees.md#medidas-históricas-de-la-primera-versión-efe6ba3)
cubren Santiago, París y Singapur desde otros ángulos. No se usaron para deducir posiciones.

| Recorte | Antes | Después |
|---|---|---|
| santiago · cab | ![antes](regional-trees/final-cl-cab.jpg) | ![después](regional-trees/review-santiago-cab.jpg) |
| santiago · air | ![antes](regional-trees/final-cl-air.jpg) | ![después](regional-trees/review-santiago-air.jpg) |
| paris · cab | ![antes](regional-trees/final-fr-cab.jpg) | ![después](regional-trees/review-paris-cab.jpg) |
| paris · air | ![antes](regional-trees/final-fr-air.jpg) | ![después](regional-trees/review-paris-air.jpg) |
| padang · cab | ![antes](regional-trees/blind-padang-cab.jpg) | ![después](regional-trees/review-padang-cab.jpg) |
| padang · air | ![antes](regional-trees/blind-padang-air.jpg) | ![después](regional-trees/review-padang-air.jpg) |
| melbourne · cab | ![antes](regional-trees/blind-melbourne-cab.jpg) | ![después](regional-trees/review-melbourne-cab.jpg) |
| melbourne · air | ![antes](regional-trees/blind-melbourne-air.jpg) | ![después](regional-trees/review-melbourne-air.jpg) |

### Siluetas

* En Santiago hay 21 Jubaea etiquetadas en OSM. El [MMA](https://clasificacionespecies.mma.gob.cl/wp-content/uploads/2019/10/Jubaea_chilensis_14RCE_FINAL.pdf)
  describe un fuste ceniciento grueso y [hojas pinnadas](https://simbio.mma.gob.cl/Especies/Details/6889).
  Cuatro variantes instanciadas distribuyen las frondas en espiral y varían su caída, anchura y desviación
  lateral. La corona sigue simplificada. Para [Peumus](https://www.chilebosque.cl/fac/fac_peumus_boldus.html)
  se conserva la copa redonda y persistente. No se validó su presencia individual en esta plaza.
* El [plátano de París](https://opendata.paris.fr/api/explore/v2.1/catalog/datasets/fiches-essences-du-guide-des-essences-de-paris/files/150d4fe3baf7cf4ee9a55073bbf4a826)
  admite una copa ovoide de gran extensión. El perfil caduco ancho varía los dos radios horizontales.
  No reconstruye la poda de cada ejemplar.
* [Samanea saman según NParks](https://www.nparks.gov.sg/florafaunaweb/flora/3/1/3106) aporta la copa
  extensa en sombrilla de 15 árboles del Padang. El otro es Libidibia ferrea. Se usa el género observado,
  sin asignar origen nativo por frecuencia ornamental. La plaza original de Singapur se mantiene
  como control sin registros patrimoniales. El Padang es otro recorte.

## Validación

Emparejamiento uno a uno por distancia creciente hasta 2 m en planta. Se excluyen arbustos en densidad y
coincidencias. El registro bruto también cuenta arbustos en procedencia y MultiMesh. Solo entran en clase
los géneros clasificados en el evaluador, y en especie las parejas con dos etiquetas comparables.
Las filas con CSV miden transferencia de datos. Las filas a ciegas miden acuerdo con el catastro reservado,
sin garantizar independencia del origen histórico de las etiquetas OSM. Los perfiles se han afinado con
estos lugares, por lo que esta prueba tampoco estima generalización a otras regiones.

| Escena | Coincidencias | Media (m) | Clase | Especie | Árboles/ha |
|---|---:|---:|---:|---:|---:|
| París a ciegas | 103/212 | 0,497 | 103/103 | 81/81 | 33,11 |
| París con CSV | 212/212 | 0,0038 | 205/205 | 196/196 | 50,79 |
| Padang a ciegas | 0/16 | — | — | — | 8,16 |
| Padang con CSV | 16/16 | 0,0043 | 16/16 | 16/16 | 11,79 |
| Melbourne a ciegas | 20/115 | 0,8623 | 13/20 | — | 8,54 |
| Melbourne con CSV | 68/115 | 0,0042 | 68/68 | 64/64 | 12,86 |
| Santiago OSM | — | — | — | — | 18,37 |

Los milímetros con CSV proceden del redondeo de las mismas coordenadas. En Chile falta un catastro
independiente verificado para este recorte. En Melbourne se inspeccionaron las máscaras de entrada a `clear_sites` para los
115 puntos del CSV. De las 47 exclusiones, 36 corresponden solo a calzada, ocho a la reserva del eje
ferroviario, dos solo a edificios y una a edificio y calzada conjuntamente. Son conflictos con el modelo,
sin comprobación topográfica sobre el terreno.

### París

Los 12 plátanos del Quai de Gesvres y dos almeces de la avenida Victoria caían en la máscara vial.
Doce quedaban entre 0,10 y 0,97 m dentro de la calzada estimada y dos a 0,15 y 0,24 m del borde exterior.
Se conserva el margen de 0,30 m. En vías lentas de sentido único con varios carriles explícitos y sin ancho
declarado, una hilera OSM coherente puede acotar el ancho dibujado y su máscara, con mínimo de 2,75 m por
carril. En las vías 284302748, 1411187696 y 14155058 el cálculo cambia de 13,80 a 11,15, 12,21 y 12,61 m
respectivamente. Son estimaciones y pueden afectar otros elementos de la calle. La cobertura a ciegas pasa
de 89 a 103, igualando la base c0a1646.

De los 43 puntos OSM adicionales de la revisión previa se suprimen 31 solapamientos plausibles.
Se conservan 12. Tras el cruce inicial se registra en `tree_conflicts` cada candidato restante a ≤10 m,
incluidos los tres adicionales que antes no sobrevivían a la máscara vial. Se omite del dibujo un punto a
≤3 m solo sin género OSM, sin contradicción de clase y con al menos tres registros en 6 m. La proximidad
puede confundir individuos distintos. Cada decisión queda asociada a los identificadores y la distancia.

### Gálibo y coste

Se reservan 3,60 m para bases. El radio máximo de toda la malla se limita a la distancia al segmento más
cercano menos 3,55 m. El ajuste horizontal por instancia incluye el tronco, mantiene centro y altura y evita
eliminar el ejemplar por una rama. Puede dar árboles estrechos. Se consideran ejes de superficie y trazados
muestreados. Se conserva la agrupación de LOD lejano. La prueba en Godot lee las caras transformadas
de todos los MultiMesh Trees_ del GLB de detalle de Melbourne y proyecta cada triángulo, incluidas sus
aristas, contra 21 vías de tranvía (1.756,89 m sumados dentro del recorte).

| Melbourne | Ajustes | Caras comprobadas | Distancia mínima | Invasiones bajo 3,50 m |
|---|---:|---:|---:|---:|
| A ciegas | 2 | 112407 | 3,5593 m | 0 |
| Con inventario | 5 | 155303 | 4,3186 m | 0 |

Esto verifica el prisma vertical del modelo estático de detalle en esa escena. No certifica infraestructura
real, animaciones, otros LOD exportados o cultivos. En cabina con CSV, Godot 4.5.1 Forward+ registró
249 llamadas y 209056 triángulos en Melbourne, 90 y 92409 en Padang. La memoria indicada por el motor
para la escena fue 195,4 y 87,3 MB respectivamente. Se usó llvmpipe a 640 × 360. Los tiempos del registro
son muestras de software sin inferencia de FPS en GPU.

En una integración temporal con agricultura #56 (f09c0681), la prueba con cultivo real y los tests de ambos
módulos sumaron 26 casos aprobados. Dentro de 3 m prevalece el árbol observado sobre Crop_orchard y
Crop_orchard_far, y el cultivo sobre el relleno. No se incluye la rama agrícola.

### Reproducción en Linux

Con [mapgen instalado](regional-trees.md) y Godot 4.5.1, usar un volumen que distinga sg de SG.
Las entradas en línea pueden cambiar. Los ejemplos usan nodos y vías OSM y terreno plano.

```sh
python examples/regional_trees.py /tmp/inputs /tmp/newblind
python examples/regional_inventory.py /tmp/inputs /tmp/newblind
python examples/regional_trees.py /tmp/inputs /tmp/new --inventory
python examples/regional_inventory.py /tmp/inputs /tmp/new --inventory
python examples/regional_tree_metrics.py /tmp/inputs/trees.csv /tmp/newblind /tmp/new
godot --path docs/godot --rendering-method forward_plus --resolution 640x360 --audio-driver Dummy \
  --script ../../examples/regional_trees.gd -- /tmp/new/{cl,fr}.glb /tmp/{newblind,new}/{SG,AU}.glb
python examples/regional_clearance.py /tmp/inputs/mel.xml /tmp/{newblind,new}/AU.glb.triangles
```

Geometría © [colaboradores de OpenStreetMap](https://www.openstreetmap.org/copyright) y
[Les arbres, Ville de Paris](https://opendata.paris.fr/explore/assets/les-arbres/export/) bajo ODbL.
Contiene información de [Heritage Trees, National Parks Board](https://data.gov.sg/datasets/d_644ff187b6d14d6316f47284a4a6c81f/view)
bajo [Singapore Open Data Licence](https://data.gov.sg/open-data-licence) y de
[City of Melbourne, Trees with species and dimensions](https://data.melbourne.vic.gov.au/explore/dataset/trees-with-species-and-dimensions-urban-forest/information/)
bajo [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Se seleccionaron registros y se transformaron
a coordenadas locales y modelos procedurales. Los inventarios originales no se incluyen.

### Integración con el tránsito y las parcelas

En el recorte de París (48,8565 N y 2,3505 E, radio 105 m) se conservan cuatro carriles por vía.
La estimación inicial era de 13,8 m. El ajuste por hileras OSM dio estos anchos de calzada.

| Vía OSM | Ancho en metros |
|---|---:|
| 14155058 | 12,61 |
| 284302748 | 11,15 |
| 1411187696 | 12,21 |
| 1598598867 | 13,59 |

En la CLI del ejemplo se añadió `--traffic` y se mantuvo `--instancing`. Se conservaron 315 arcos
y el filtro de colisiones descartó un vehículo, de 18 a 17. Con la estimación activada se
recuperaron 14 coincidencias con el censo sin cargarlo, de 89 a 103. Usando el censo se alcanzaron 212.
El ancho ajustado limita tanto los centros de carril como las líneas pintadas y el tránsito.
En cruces puede interrumpirse la demarcación. El borde del recorte corta parte de los carriles de entrada.

Para verificar el recorrido se usó `res://tests/traffic_capture.gd` en modo `trace` a 20 Hz durante
60 segundos. La caja orientada de cada vehículo usa el largo, ancho y altura de su clase.
Se comparó su planta con triángulos de troncos y copas transformados con el importador de instancias
de Godot Forward+, recortados entre la base y el techo del vehículo. Hay que usar un renderizador
para leer las transformaciones de MultiMesh. El servidor de renderizado simulado puede devolver identidades.
El conteo conservador incluye los triángulos de hojas transparentes.

El ajuste reserva 4,2 m sobre la cota local del pie del árbol en calles a nivel. Las copas por
encima del límite pueden sobresalir. En frondosas procedurales altas se comparte una variante de
tronco despejado cuando estrechar la copa quitaría más del 20 % de su ancho. Para árboles bajos y
modelos externos se limita el radio. Los puentes y desniveles fuertes requieren una revisión independiente.
Los 3,6 m reservados al eje ferroviario se aplican también después del ajuste vial.

### Fachadas y pasos peatonales

Se comprueban las superficies estáticas de edificios, detalles, frentes residenciales,
cierres y medianeros generados. Cada variante de árbol usa 32 intervalos de altura. El radio
máximo en cada intervalo incluye las aristas que cruzan sus límites y la copa simplificada.
Así, un muro bajo no obliga por sí solo a recortar las ramas que lo sobrepasan. Los límites
son conservadores en las esquinas y pueden estrechar el árbol aunque la rama apunte al otro lado.

Se reserva paso junto a puntos de acceso y ejes de senderos trazados a nivel. Se excluyen
posiciones a 72 cm o menos del eje o la puerta y se limita el radio hasta 2,4 m de altura
para conservar 60 cm por lado. Son parámetros visuales. Una vereda puede contener alcorques.
Un eje OSM puede omitir conexiones y el punto de una puerta no describe todo el barrido
de su hoja. No se certifican accesibilidad ni modelos externos o superficies creadas después.
