# Vanos y accesos sin anotación manual

La entrada puede ser un centro geográfico. Se recuperan huellas y nodos de OpenStreetMap, se buscan panorámicas públicas, se comprueba la visibilidad y se miden vanos. Las reglas generadas se aplican mediante la entrada habitual de Map Generator. Los identificadores se obtienen del mapa. No hay un catálogo de excepciones por edificio, ciudad o país.

**Alcance experimental.** En el desarrollo se inspeccionaron 18 planos de cinco edificios. Tres edificios dieron resultados parciales. Después de fijar los umbrales se ensayaron 18 planos adicionales de siete inmuebles con vistas admisibles. No se aceptaron vanos en esos siete. No está demostrada la generalización de la extracción visual. No hay datos para calcular una tasa de falsos positivos global.

## Comparación

Cada fila muestra la primera toma, la última usada como control y el GLB renderizado en Blender. La cámara ortográfica muestra el mismo 80 % central de la pared entre 0,5 y 8 m de altura. El color, espesor, carpintería y forma exacta del arco son aproximaciones. La medición detecta zonas oscuras delimitadas. No identifica el material ni confirma que se pueda entrar.

| Fuente rectificada | Control | Geometría del GLB |
|---|---|---|
| ![Ainay](lyon/82254733-1-source.png) | ![Control de Ainay](lyon/82254733-1-control.png) | ![GLB de Ainay](lyon/render.png) |
| ![Saint-André](lyon2/52067460-1-source.png) | ![Control de Saint-André](lyon2/52067460-1-control.png) | ![GLB de Saint-André](lyon2/render.png) |
| ![Saint-Maurice](maurice/34777269-4-source.png) | ![Control de Saint-Maurice](maurice/34777269-4-control.png) | ![GLB de Saint-Maurice](maurice/render.png) |

* [Basilique Saint-Martin d’Ainay](https://www.openstreetmap.org/way/82254733), Lyon. [Cuatro vanos de cuatro propuestos](lyon/report.json), diferencia horizontal de 0,16 a 0,39 m frente al control. Se conserva el ritmo. El muro generado sube por encima del alero visible en la foto.
* [Église Saint-André](https://www.openstreetmap.org/way/52067460), Lyon. [Dos de tres](lyon2/report.json), diferencias de 0,21 y 0,255 m. Un poste oculta el primero en la toma final. La fila superior cortada por el encuadre no se reconstruye.
* [Église Saint-Maurice](https://www.openstreetmap.org/way/34777269), Lille. [Un hueco de dos propuestos en distintos muros](maurice/report.json), diferencia de 0,125 m. La zona oscura de la hoja abierta se representa como un hueco parcial. Faltan el marco esculpido, la otra hoja y la tracería. La diferencia de 0,78 m en otro frente supera la tolerancia. Se conserva la abstención.

Las distancias son diferencias sobre un plano supuesto, no errores topográficos. La última imagen no aporta coordenadas al ajuste, pero puede vetar el resultado. Las fotos consecutivas pueden compartir errores de posición y rumbo. Se revisaron visualmente las imágenes durante el desarrollo. Los controles no constituyen una prueba ciega externa.

## Reglas y límites

El método toma como referencia el [enfoque de visibilidad del PR 37](https://github.com/jlfernandezo/map-generator/commit/d0f7e2528b55f8268533465f8cccafd6481c327a). Usa las funciones existentes de proyección, descarga, OSM y muros de templos. No precisa incorporar ese PR.

1. Se admiten panorámicas de 360° con autor, fecha, rumbo y precisión horizontal declarada de hasta 4 m. La URL SD debe corresponder al UUID en el almacenamiento permitido. Un índice espacial comprueba trece líneas de visión contra huellas y partes. Se exigen entre tres y seis cámaras separadas más de 1,7 m. Sombras, vehículos, vegetación y errores de rumbo siguen siendo posibles.
2. El motor reproyecta la banda del muro a 18 muestras por metro. OpenCV filtra componentes oscuras por proporción, contraste lateral y continuidad. Se requiere apoyo único en al menos dos tomas y en el 60 % de las vistas de ajuste. El control comprueba correspondencia única con tolerancias de posición y tamaño. Confianza moderada requiere cuatro o más vistas y discrepancia horizontal máxima de 40 cm. El resto se marca con confianza baja o abstención.
3. Las reglas guardan la posición geográfica del centro, longitud y normal de cada lado. Al generar, se exige una única cara compatible. Una referencia que no encaja no aporta geometría. El identificador `partial_multiview` en la escena solo se refiere a esos huecos. El resto puede seguir siendo `procedural_temple`. No se aplica ninguna foto como textura. Sin fuente válida el informe registra `abstain` y no aporta vanos al generador.
4. [Accesos](../access/README.md) usa evidencia independiente. Una entrada etiquetada se asigna por pertenencia a la vía y proyección en una única arista. Si el generador sustituye el contorno por partes, se exige una cara coincidente de planta baja, con normal compatible y sin ambigüedad.

También se abstuvo en [Saint-Bonaventure](https://www.openstreetmap.org/way/60803772) y [Saint-Martin de Roubaix](https://www.openstreetmap.org/way/78704808). En el ensayo posterior se descartaron Saint-Nizier, Saint-Pothin, Manécanterie, Saint-Polycarpe, Saint-Paul, Saint-Georges y Sacré-Cœur. [Registro de candidatos y abstenciones](abstentions.json). Solo se contabilizan inmuebles con al menos una terna visible. La ausencia de panorámicas admisibles reduce todavía más la cobertura.

## Reproducción

Se requiere OpenCV del extra `recognition` para el análisis de fotos. La lectura de nodos y el uso de reglas ya calculadas funcionan sin OpenCV.

```bash
python -m mapgen.temple_views --center 45.7531 4.82814 /tmp/medidas
python -m mapgen generate 45.7531 4.82814 -r 150 --rules /tmp/medidas/rules.json -o /tmp/mapa.glb
python -m mapgen.temple_views --center 51.0519514 13.741603 /tmp/nodos --nodes-only

# Repetición con catálogo fijo. Requiere acceso a las fotos o --images con UUID.jpg
root=examples/temples/views
for k in lyon lyon2 maurice; do
  python -m mapgen.temple_views "$root/$k/extract.json" "/tmp/$k" --catalog "$root/$k/sources.json"
  cmp "$root/$k/rules.json" "/tmp/$k/rules.json"
done
PYTHONPATH=. python "$root/run.py" /tmp/ejemplos
blender -b -P "$root/render.py" -- /tmp/ejemplos
python -m pytest -q tests/test_temple_views.py tests/test_temple_access.py
```

Los recortes offline contienen huellas y partes de edificios, con suelo plano. No evalúan calles, vegetación, el relieve o FPS. Godot 4.7.2 headless cargó las escenas de Ainay, Saint-André y Saint-Maurice con 89 634, 78 176 y 94 789 triángulos y 56, 60 y 51 superficies respectivamente. Al generar Saint-André se corrigió una colisión del nombre local de pisos con el objeto de niveles de agua en scene.py. No cambian las reglas de arquitectura de otros edificios.

## Fuentes

Huellas y nodos © [colaboradores de OpenStreetMap](https://www.openstreetmap.org/copyright), [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). Panorámicas públicas de Panoramax recortadas y reproyectadas bajo [Licence Ouverte 2.0](https://alliance.numerique.gouv.fr/licence-ouverte-open-licence/). Los catálogos enlazan a los JPEG originales con autor, fecha y ubicación. Grand Lyon, [1 de diciembre de 2022](lyon/sources.json) y [15 de abril de 2021](lyon2/sources.json). Métropole Européenne de Lille, [23 de septiembre de 2026](maurice/sources.json). No se incluye la caché.
