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
un prisma de referencia de 12 triángulos. after.glb usa 772 triángulos.
Se releen los GLB para rasterizar el frente ortográfico con la misma escala y
origen. La IoU con la máscara de ajuste no valida la profundidad. Una superficie
por objeto sugiere una llamada por pasada, sin medir el render del juego.
Comprobación con Godot 4 desde un proyecto vacío y rutas absolutas:

```sh
godot --headless --path /ruta/proyecto -s "$PWD/examples/check_elevations.gd" -- "$PWD"/revision/*/*.glb
python -m pytest tests/test_recognize.py tests/test_volumes.py
```

## Piloto privado de cinco vistas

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
