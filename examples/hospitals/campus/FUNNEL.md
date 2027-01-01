# De la cobertura de calle al muro exportado

**Resultado del ensayo sin anotaciones.** En las tres áreas iniciales se conserva un muro multivista en el GLB, entre 61 edificios iniciales y 56 candidatos en el recorte final. La cuarta zona permite ver por qué añadir observaciones puede reducir la confianza. El selector anterior aceptaba un ritmo para Nantes que no se sostiene al recuperar las vistas omitidas.

## Nantes · Hôpital femme-enfant-adolescent

Se eligió el campus por disponibilidad de cámaras antes de medir las fachadas. En tres consultas de cobertura con el mismo tamaño angular, Nantes tenía 328 panoramas con recurso SD a 36 m o menos de una huella hospitalaria, frente a 7 en Burdeos y 0 en Lille. Es una prueba geográfica fuera de muestra seleccionada por cobertura, no una muestra representativa mundial. Sin reglas locales ni selección manual de las cámaras utilizadas por el motor.

[Edificio OSM](https://www.openstreetmap.org/way/47982446) · [Panorama de referencia](https://api.panoramax.xyz/api/collections/7ee3925d-56be-488c-932f-fc703d24e26f/items/4875c268-d4bb-4e1d-9d91-eb4466568b46) · [Otra estación](https://api.panoramax.xyz/api/collections/7ee3925d-56be-488c-932f-fc703d24e26f/items/eb8eb094-1dc2-4791-9af3-ce0705cc4766) · [Licencias y transformaciones](CREDITS.md).

<img src="nantes-real.jpg" width="540" alt="Referencia del frente real. Panoramax, panoramax_nm e Immergis, Etalab 2.0">

La foto de calle se reproyectó para compararla con la cámara virtual. Participó en el análisis. La captura tiene precisión horizontal declarada de 2 m. La altura de cámara se estima en 2,2 m. Izquierda y derecha muestran respectivamente el generador de `1b3110d` y esta revisión con la misma posición, luz, resolución y datos de entrada.

![Calle de Nantes antes y después](nantes-street-pair.jpg)
![Vista del campus de Nantes antes y después](nantes-air-pair.jpg)

En el frente de unos 114 m, el motor anterior usaba 3 de 4 observaciones para repetir 47 módulos de 2,4 m. La selección ampliada obtiene ocho señales. Se dividen entre dos grupos y ninguno supera la mitad. Al excluir una observación cada vez, el error medio respecto de la toma omitida es de 0,625 m en ocho pruebas. Se descarta el ajuste y queda una fachada estimada por muestreo básico. No se puede afirmar que las ventanas de la derecha sean fieles. La referencia muestra marcos agrupados, una planta superior retranqueada y una visera curva que los modelos no reproducen. Se conservan el contorno, el volumen aproximado de cinco plantas, la calle y los vecinos. El suelo se mantuvo plano en esta prueba y el límite del recorte queda visible en la vista aérea. No hay referencia aérea calibrada.

## Diagnóstico

[Contadores completos y mediciones](funnel.json). La búsqueda admite como máximo 1000 registros del catálogo por área y conserva hasta 90 imágenes cercanas con una cuadrícula inicial de 8 m. La comparación reproduce la misma selección de archivos en las dos versiones mediante la caché local. La primera tabla corresponde al análisis del recorte amplio, previo al cuadrado del CLI. La segunda mide el flujo efectivo de generación.

| Área | Huellas iniciales | Tras filtrar partes | Fotos guardadas | Tras cuadrícula general de 12 m | Muros con señal / acuerdo en análisis |
|---|---:|---:|---:|---:|---:|
| París | 2 | 1 | 72 | 58 | 0 / 0 |
| Lyon | 40 | 40 | 90 | 78 | 4 / 0 |
| Estrasburgo | 19 | 18 | 90 | 69 | 11 / 3 |
| Nantes | 15 | 14 | 90 | 65 | 1 / 0 |

| CLI | Edificios elegibles / con cámara próxima | SD válidos / otras vistas | Pares ocultos / claros | Proyectados | Señales | Muros con varias señales / aplicados |
|---|---:|---:|---:|---:|---:|---:|
| París | 1 / 1 | 6 / 2 | 6 / 0 | 0 | 0 | 0 / 0 |
| Lyon | 37 / 19 | 64 / 8 | 72 / 85 | 80 | 4 | 0 / 0 |
| Estrasburgo | 18 / 10 | 72 / 0 | 53 / 101 | 101 | 9 | 1 / 1 |
| Nantes | 13 / 6 | 64 / 3 | 34 / 43 | 42 | 8 | 1 / 0 |

- El filtro de partes elimina tres contornos en el conjunto de cuatro áreas. No se reasigna evidencia a anexos por proximidad. El CLI además recorta, excluye elementos elevados y limita la selección de imágenes.
- La versión previa ya descargaba SD. En dos comprobaciones directas (Nantes `4875c268-d4bb-4e1d-9d91-eb4466568b46` y Estrasburgo `f8338a50-ca97-4661-a0a9-55e609e70491`) las miniaturas eran de 500 × 300 y los panoramas SD de 2048 × 1024. Se verifica tanto que se usó el recurso SD como su relación 2:1. Una miniatura panorámica etiquetada 360° queda fuera aunque mida 2:1. No se detectaron SD con proporción errónea en el lote analizado. Esto no certifica por sí solo la calibración de la cámara.
- El único cambio de selección añade estaciones omitidas en la cuadrícula de 12 m usando celdas de 4 m, si hay huecos dentro de los límites existentes de fotos y de 72 SD. Se reutiliza la prueba geométrica de nueve rayos y una franja de al menos 8 m. Siguen vigentes la distancia mínima de 4 m entre estaciones, la tolerancia del 12 % y la mayoría estricta.
- El recuento de pares cámara–arista omite en la tabla muros demasiado cortos, bajos, traseros o con franja insuficiente. Los contadores del CLI están en `stats.hospital_funnel`. Las filas por inmueble siguen en `stats.hospital_evidence`. Las claves de conteo ausentes equivalen a cero si se ejecutó el análisis.
- En París todas las franjas candidatas estaban obstruidas. En Lyon solo hubo una señal por muro. Estrasburgo mantiene nueve módulos en Chirurgie B. Dos muros con acuerdo en el análisis amplio no pasan la selección del CLI. El selector respeta el presupuesto aunque se pierdan vistas.

## Verificación

Godot 4.7.2 cargó los cuatro GLB y la versión anterior de Nantes. En Nantes se pasó de 383374 a 381878 triángulos, con 624 superficies en ambos casos. Persisten seis avisos de calle y cinco de acera tapada. No se midieron tiempos GPU ni se repitió el ensayo LOD en esta iteración.

Para repetir desde la raíz con el entorno Python del proyecto, usar el mismo directorio de caché. El catálogo público puede cambiar.

```bash
python examples/hospitals/blind.py /tmp/phprobe --render
blender -b -P examples/hospitals/view_campus.py -- /tmp/phprobe --blind nantes
git worktree add --detach /tmp/hbaseline 1b3110d
cp -r /tmp/phprobe/nantes /tmp/nantes-before
mkdir -p /tmp/nold
mv /tmp/nantes-before /tmp/nold/nantes
PYTHONPATH=/tmp/hbaseline:/tmp/hbaseline/examples/hospitals python -c 'from blind import *; AREAS["nantes"]=(47.2107,-1.5528); assess(Path("/tmp/nold"),"nantes",True,True)'
blender -b -P examples/hospitals/view_campus.py -- /tmp/nold --blind nantes
godot --headless --script "$PWD/examples/hospitals/check.gd" -- /tmp/nold/nantes/auto.glb /tmp/phprobe/*/auto.glb
```

[© colaboradores de OpenStreetMap, ODbL](https://www.openstreetmap.org/copyright) · [Referencia y licencia Etalab 2.0](CREDITS.md)
