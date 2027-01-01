# Estimar torres aisladas a partir de imágenes

Extensión opcional del [perfil de volumen](volumes.md). El modelo de saliencia
U²-Net pequeño detecta un primer plano dominante. No clasifica edificios ni
resuelve escenas de calle arbitrarias. Usa una carpeta de imágenes autorizadas
con una torre centrada por foto, completa y con margen. Requiere CPU y OpenCV
para el análisis, no para generar el mapa desde las reglas ya calculadas.

```sh
python -m pip install -e '.[recognition]'
curl -fL https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2netp.onnx -o u2netp.onnx
python -m mapgen.recognize u2netp.onnx fotos revision
```

Cada torre aceptada para revisión incluye comparison.png con bloque, GLB
y foto a la misma escala aparente. El archivo contiene la foto reducida.

El programa comprueba el SHA-256 de los pesos y procesa archivos locales.
Consulta [U²-Net](https://github.com/xuebinqin/U-2-Net) y
[rembg](https://github.com/danielgatis/rembg) para procedencia y condiciones.
Mantén privados tanto las imágenes como los derivados, incluyendo las reglas
y GLB, que pueden incorporar texturas de las fotos. Usa una carpeta de salida
nueva para cada lote. Lee report.json para saber qué resultados son vigentes.

## Entrada para mapas

```sh
python -m mapgen.recognize u2netp.onnx elevaciones lote --rectified --footprints edificios.geojson
```

- Usa esta opción solo con alzados frontales corregidos y sin deformación de
  escala. La imagen debe mostrar el lado largo. Para dos vistas, añade
  nombre.side.jpg junto a nombre.jpg (mismo formato, mismo intervalo vertical,
  vista contigua desde la derecha). El frente corresponde al lado local -Y
  del marco de volumes.frame, la segunda vista al +X.
- Para asociación por lote, conserva el GPS EXIF de la cámara y el rumbo
  verdadero de la vista centrada. Usa una FeatureCollection WGS84 de huellas
  Polygon con id en la Feature, por ejemplo way/123. Se exige una misma y única
  intersección a 0 y ±3 grados del rumbo en 500 m, orientación frontal y sin
  patios. La huella OSM del mapa sigue siendo la autoridad para modelar.
  La colección debe cubrir todos los edificios cercanos.
  Con properties.height en metros y --rectified, el informe reutiliza
  photos.facade_rhythm para estimar separación entre pisos y fracción de
  ventanas cuando la resolución alcanza. Son indicios de luminancia que no
  generan geometría adicional. No se calcula
  visibilidad en altura. Sin --footprints se usan identificadores en los nombres
  (way_123.jpg, relation_123.png). Otras fotos solo producen vistas previas.
- Usa el archivo lote/rules.json con la opción --rules de Map Generator.
  No sobrescribas reglas preexistentes. La escena exige altura explícita,
  planta casi rectangular y proporciones ancho/altura dentro de ±20 % en
  cada eje observado. Si fallan, cuenta photo_fallback y sigue el generador
  habitual. Una única vista conserva la profundidad de la huella a toda altura.
  No coloques este perfil en la misma entidad que un volumen manual.
- #16 usa esquinas de un paño plano para rectificar texturas. Ese recorte no
  sustituye un alzado completo. Aquí se emplean etiquetas mapgen:volume de #23
  y se mantienen libres facade_profiles y facade_region de #17. No se han
  fusionado ni probado juntas las ramas.

## Interpretación

El componente conectado se mide en 320 × 320 con umbral 0,65. La estabilidad
es el área seleccionada dividida por el área a umbral 0,35. No es probabilidad
de acierto. Se rechazan recortes, huecos grandes, ambigüedad, inestabilidad y
descentrado. Un filtro de mediana suaviza los anchos, normalizados al percentil
98. Se interpolan 97 secciones horizontales centradas, desde el suelo al techo.
Los cambios de ancho son retranqueos o salientes **aparentes**. No se infieren
fondos de ventanas, apoyos, pisos, patios, curvatura en planta ni superficies
ocultas. El atlas de color toma 128 × 256 muestras por vista. Puede contener
oclusores y sombras. La confianza es baja con una foto y como máximo media
con dos alzados admitidos. Una base incierta o IoU frontal inferior a 0,82
limita la salida a revisión. La bandera de rectificación es una declaración del
operador, no un detector automático de perspectiva.

Para las vistas previas aisladas se fija altura 1 y, sin segunda vista,
profundidad igual al ancho como convención de visualización. before.glb es
un prisma de referencia de 12 triángulos. after.glb usa entre 12 y 772 triángulos.
Se releen los GLB para rasterizar el frente ortográfico con la misma escala y
origen. La IoU con la máscara de ajuste no valida la profundidad. Una superficie
por objeto sugiere una llamada por pasada, sin medir el render del juego.
Comprobación con Godot 4 desde un proyecto vacío y rutas absolutas:

```sh
godot --headless --path /ruta/proyecto -s "$PWD/examples/check_elevations.gd" -- "$PWD"/revision/*/*.glb
python -m pytest tests/test_recognize.py tests/test_volumes.py
```

## Piloto inicial de cinco vistas antes de simplificar

Fotos de Wikimedia Commons, sin coordenadas de contorno como entrada. La IoU
visual compara ambas proyecciones con trazados aproximados separados sobre
cuadrículas de 200 × 400. La última columna mide el ajuste al segmentador.

| Torre | Bloque visual | Perfil visual | Perfil vs. máscara |
|---|---:|---:|---:|
| Taipei 101 | 76,8 % | 85,3 % | 88,4 % |
| The Shard | 51,2 % | 83,4 % | 90,8 % |
| John Hancock Center | 52,1 % | 83,6 % | 85,6 % |
| Torre Glòries | 87,1 % | 97,8 % | 97,9 % |
| Cruz del Sur | 84,1 % | 91,4 % | 92,8 % |

Se mantienen como revisiones. Las primeras tres y Cruz del Sur tienen bases
inciertas. En Glòries, el contorno redondeado no demuestra una planta curva.
Una sexta vista aérea del Empire State se descartó. Cruz del Sur conserva el
perfil manual de #23 con sus apoyos y 9.428 triángulos. Se comprobó la carga
de los once GLB en Godot 4.7.2 sin interfaz. Faltan ensayos de juego y alzados
ortogonales reales. No se recuperó la cámara original.

## Esquinas visibles y coste de la malla

El mismo comando busca dos bordes superiores inclinados que se encuentran
en una esquina, con contornos laterales casi verticales. Busca líneas de
alto contraste que convergen hacia un horizonte por fachada. Ajusta los
máximos en la esquina al modelo proyectivo y(t) = a·t / (1 + b·t) con
t entre el techo y el fin de la retícula. Si los intervalos son uniformes en
el edificio y el ancho en pantalla cambia poco, 1 + b aproxima el cociente
entre ancho inferior y superior. No equivale a medir la profundidad. También
se exige periodicidad horizontal en ambos paños. Los ciclos no son un conteo
exacto de ventanas. Una torre lisa o con una sola fachada visible se evalúa
por la ruta de silueta habitual.

Si hay evidencia, report.json incluye corner, con dos cuadriláteros en píxeles
tras orientar la imagen según EXIF (orden superior izquierda, superior derecha,
inferior derecha e inferior izquierda, compatible con los puntos de #16).
Se generan walls.png, walls.glb y corner.png. El GLB es un par de paños abiertos
a 90 grados sobre una planta supuesta cuadrada. Solo representa la retícula
observable, sin apoyos ni caras ocultas. Las vistas oblicuas detectadas quedan
fuera de las reglas incluso con --rectified. Revisa posibles árboles o reflejos
en la textura. No se combinan automáticamente fotos distintas de una esquina.

En cuatro fotos de Cruz del Sur se detectaron 18 intervalos, con cocientes
0,732, 0,807, 0,764 y 0,791. El 0,80 anterior es una estimación manual, no una
medición de control. Tres tomas son cercanas entre sí. Los paños suman 72
triángulos por vista, con una superficie. El detector de esquina no se activó
en los otros cuatro casos del piloto.

La malla general conserva solo las secciones necesarias para interpolar ambos
anchos con error máximo de 0,005 por eje en fracciones de la envolvente.
Las UV conservan las alturas originales. En las cinco fotos del piloto,
after.glb pasó de 3.860 a 1.596 triángulos en total (532, 428, 260, 132 y 244
en el orden de la tabla). Frente a los mismos contornos manuales, el cambio
absoluto de IoU fue inferior a 0,10 puntos porcentuales en cada caso. Esta
métrica solo evalúa la silueta frontal, no la reconstrucción de dos paredes.

Para combinar varias vistas de una misma torre, consulta [Fusión de fotos](fusion.md).

## Proteger edificios que requieren otro tratamiento

```sh
python -m mapgen.recognize u2netp.onnx fotos revision --footprints edificios.geojson
```

Usar una colección GeoJSON de polígonos WGS84, con identificadores como
`way/123` o `relation/456` y etiquetas OSM directamente en `properties`.
El uso proviene del mapa. La red de saliencia mide el primer plano y no
identifica por sí sola un supermercado. No hay listas por ciudad ni por marca.

* Con GPS y rumbo verdadero se busca un único polígono en los tres rayos.
  El nombre `way_123.jpg` sin pose solo asocia la imagen para revisión.
* Para vivienda, comercio, estadio, partes y huellas con patio o concavidad
  marcada se conserva la planta. En `report.json`, `architecture.confidence`
  describe la clasificación por etiquetas, mientras que `confidence`
  describe la propuesta fotográfica. `foreground_rgb` incluye reflejos y
  sombras. No reemplaza el color de los muros.
* Solo usar `--rectified` con alzados rectificados completos. En vivienda
  rectangular, con orientación comprobada y altura conocida, se puede
  proponer `mapgen:floor_height` si hay al menos cuatro períodos, sin
  niveles declarados ni arranque elevado. Se descartan discrepancias de
  más de 25 cm entre fotos. Revisar las reglas antes de aplicarlas.
* El generador registra los recuentos en `stats.architecture`. Con hitos
  activados, el supermercado de 300 m² o más y 4–16 m de altura recibe
  un acceso compacto si cabe. El mall mantiene su tratamiento y el estadio
  utiliza la cancha o el anillo disponible. En vivienda, `balcony=yes/no`
  informa la variante y `mapgen:balconies` permite precisar el tipo.
  La cantidad, posición y dimensiones de los balcones son procedurales.
  Un perfil manual explícito de volúmenes conserva su prioridad.

La protección no deduce giros de planta, voladizos ni vacíos ocultos desde
una vista. Para esos detalles se necesitan partes cartografiadas o mediciones
adicionales. Los oclusores macizos se omiten en estadios y huellas con patio.

### Control de regresión

Comparación con f5c4426, huellas sintéticas, terreno plano, 82 m de radio,
resolución 2 m, sin árboles, calles, fotos ni detección de huellas. Recuento
de escenas completas por `examples/check_elevations.gd` en Godot 4.7.2.

| Caso | Triángulos antes / después | Superficies antes / después |
|---|---:|---:|
| Supermercado 84 × 74 × 8 m | 8044 / 7404 | 13 / 11 |
| Vivienda 50 × 34 × 24 m con balcones | 6056 / 6644 | 15 / 16 |
| Planta en L, 102 m de altura | 5710 / 5802 | 15 / 15 |
| Mall 104 × 68 × 15 m | 7980 / 7980 | 14 / 14 |
| Estadio de radio 55 m con cancha | 27883 / 27789 | 11 / 10 |

Las superficies importadas no miden llamadas de dibujo en ejecución.
En una prueba separada de siete fotografías reales con etiquetas de ensayo
y asociación por nombre, cuatro permitieron extraer color de primer plano
y tres se rechazaron por recorte o contorno inestable. Ninguna emitió
volúmenes. Esta prueba evalúa el rechazo, no la precisión de clasificación.

## Reutilizar un letrero en otras sucursales

Los locales con la misma etiqueta `brand` y el mismo `shop` en el mapa
comparten el identificador de marca cuando hay uno solo inequívoco.
Se reutiliza la búsqueda de P154 de Wikidata y la textura de Commons.
No se deduce la marca desde el nombre de una sucursal ni desde el operador.

También se puede preparar un catálogo privado por país. Con las dependencias
de reconocimiento instaladas y una foto autorizada que muestre el mismo
cartel rectangular dos veces, ejecutar una vez por variante de marca.

```sh
python -m mapgen.sign_photo tienda.jpg marcas.json --country CL --shop supermarket \
  --brand "Mi cadena" --credit "Autor, licencia, fuente y cambios"
```

El detector compara paneles de color con detalle interior y rectifica el mayor
del par. Puede confundir carteles publicitarios repetidos. Revisar el PNG
codificado en `shop_signs.catalog[].png` antes de usar el JSON como reglas.
Para un logo ya recortado agregar `--panel`. Se puede reutilizar el mismo
archivo de reglas para agregar otras marcas. Las fotos originales no se
incluyen. El JSON y el GLB sí contienen la imagen del logo.

Usar `--qid Q123` con el identificador real si se conoce el de la cadena.
Una entrada sin QID solo se usa si tampoco se conoce el de la tienda o
sus pares. No se mezclan entradas de países diferentes. Con códigos
contradictorios no se propaga un QID a locales sin identificar. Si el
país falta, se omite el catálogo local. El mapa requiere detalles urbanos
y logos activados. Para la colocación en un edificio independiente se
necesita una calle cercana. Revisar `stats.brand_signs` y los créditos.
El color de la franja, el tamaño, la ubicación y los tótems son estimaciones.

### Buscar fotografías de otras sucursales

Instalar el extra `recognition` y Tesseract OCR con datos de inglés y el
ejecutable `tesseract` en PATH. En la generación habitual con detalles urbanos
y logos, `shop_signs.branch_photos` está activo por defecto con esas dependencias.
Desactivarlo con `{"shop_signs":{"branch_photos":false}}`. No depende de las
fotos de calle. Utiliza la caché HTTP del mapa y respeta el modo sin conexión.

Se consulta el artículo de la cadena en Wikipedia en inglés y, para algunos
supermercados, en español. Solo se consideran JPEG de Commons con crédito y
licencia reconocidos. Se envía el nombre de la marca, sin las coordenadas
de la sucursal. Se prueban hasta cuatro cadenas de tiendas ancla por mapa y
cuatro fotos por cadena. Se requiere `brand`, rubro y país. Se omiten marcas con
catálogo local, logo P154 disponible o identidad disputada. La región se estima
por topónimos del archivo con GeoNames y subdivisiones ISO. Es una heurística
que puede confundir homónimos y no verifica la dirección de la sucursal.

Se busca un panel repetido, una palabra aislada o un panel circular en
perspectiva. El OCR debe leer la marca completa en una palabra con puntuación
de al menos 65 sobre 100. Los nombres compuestos y símbolos sin letras quedan
fuera. Si falla se conserva el letrero normal. Revisar `stats.branch_photos`,
`stats.brand_signs` y las atribuciones antes de distribuir un mapa. Las texturas
derivadas requieren conservar los créditos y las condiciones de cada fuente.

Prueba con fotos públicas, caché de las consultas y una tienda de ensayo de
34 × 22 × 10 m, sin catálogo ni identificador de marca. La misma cámara
se usó en ambos renders. La foto aporta el letrero, no las medidas del local.

| Referencia | Resultado | Triángulos antes / después |
|---|---|---:|
| [Jumbo, Talca](https://commons.wikimedia.org/wiki/File:Jumbo_Talca.jpg) | Panel circular rectificado | 1998 / 2038 |
| [Walmart, Grundy](https://commons.wikimedia.org/wiki/File:Grundy,_Virginia_Walmart_Supercenter.jpg) | Solo letras, sin símbolo | 1998 / 1998 |
| [ALDI, Franklin](https://commons.wikimedia.org/wiki/File:Exterior_of_an_Aldi_Süd_supermarket_in_Franklin,_North_Carolina,_US_04.jpg) | Panel repetido | 1998 / 2038 |
| [Costco, Fredericksburg](https://commons.wikimedia.org/wiki/File:Costco_Wholesale_-_Fredericksburg,_Virginia.jpg) y [Salt Lake City](https://commons.wikimedia.org/wiki/File:Panorama_of_the_largest_Costco_Wholesale_store,_located_in_Salt_Lake_City,_Utah,_United_States.jpg) | Sin lectura fiable | 1998 / 1998 |

### Detalles de equipamiento urbano

Con detalles de fachada, una cubierta abierta rectangular con `amenity=fuel`
puede recibir dos islas con surtidores. Una tienda cerrada no se convierte en
una bencinera. Las escuelas y hospitales con calle próxima y espacio disponible
reciben una entrada con marquesina o un acceso vehicular cubierto. En iglesias
góticas y románicas de nave rectangular se sustituyen las ventanas genéricas por
arcos. Son detalles procedurales. No se midieron en las fotos comerciales.

### Color de las cubiertas

La generación en modos `tiled` y `satellite` respeta los colores explícitos de OSM y reconoce cubiertas vegetales mediante `roof:material`, `roof:green=yes`, `roof:garden=yes` o `roof:type=green`. Para estimar el tono se muestrea el interior de la huella y se descartan píxeles repetidos, verdes dominantes, sombras profundas y blancos saturados. Se exigen cuatro píxeles válidos y al menos un 40 % de la muestra para la mediana. La proyección directa exige un 90 % porque conserva también las zonas contaminadas.

Si la muestra cruza los límites de la imagen, es insuficiente o el edificio supera el límite de altura, se usa una textura según el material y el uso. El contador `stats.building_details.roofs_estimated` indica cuántas cubiertas recibieron un tono estimado. Un techo de metal pintado de verde sin etiquetar puede confundirse con vegetación. La prueba de regresión simula una imagen verde uniforme y cubiertas etiquetadas en ambos modos.

### Fachadas de escuelas, hospitales e iglesias

Para usar fotografías autorizadas del edificio, ejecutar el comando de
reconocimiento con `--rectified --footprints edificios.geojson` y aplicar el
`rules.json` local al generar la escena. Se exige altura explícita, un único
edificio según GPS y rumbo, planta casi rectangular sin patio y una vista
frontal completa. La relación ancho/alto puede diferir como máximo un 8 %
de la cara cartografiada. Para iglesias se requiere cubierta plana explícita
y se excluyen las que indican altura de torre.

La selección `wall_candidate` guarda hasta 1024 píxeles por lado, sin EXIF.
Por orientación se conserva la observación con contorno más estable.
El generador vuelve a validar la geometría, evita medianeras y cubiertas
inclinadas y registra `stats.building_details.observed_walls`. Cada vista
aceptada añade una superficie de dos triángulos al muro correspondiente.
Se conservan la huella y el techo. Las otras caras mantienen los materiales
del generador. Las reglas y el GLB contienen píxeles fotográficos y deben
mantenerse privados salvo autorización para redistribuirlos.

Sin una referencia utilizable se pueden estimar módulos de salas o
habitaciones según uso y niveles. Los contadores `classroom_bays` y
`ward_bays` registran las estimaciones. Los elementos de iglesias como
arcos, contrafuertes, rosetones y portales son interpretaciones del estilo.
La prueba de integración usa dos vistas sintéticas y una toma repetida.
No mide la fidelidad fotográfica en terreno.
