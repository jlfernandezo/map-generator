# Revisión de GLB en Godot 4.5.1

Desde la raíz de MapGen, con Python 3.10+, instala el proyecto en un entorno
virtual y apunta GODOT al ejecutable oficial 4.5.1 estable. Cada destino debe
ser nuevo. Conserva la referencia de una revisión conocida antes de editar.

```sh
python -m pip install -e '.[dev]'
export GODOT=/ruta/a/godot
python examples/qa/run.py check output/qa/headless
# Con pantalla y Vulkan (también sirve una pantalla virtual)
python examples/qa/run.py render output/qa/base
# Después del cambio
python examples/qa/run.py check output/qa/check1 --baseline output/qa/headless
python examples/qa/run.py render output/qa/rev1 --baseline output/qa/base
```

Cada ejecución llama al punto de entrada de `mapgen generate` con terreno plano,
caché nueva, texturas procedurales y sin red ni fotos. Solo se sustituye la
respuesta OSM por tres vías sintéticas (ferrocarril, calle y perímetro de un
edificio). El origen sirve para proyectar coordenadas. La escena no representa
esa ubicación. Se guardan el GLB, la salida de la CLI, el guion en `plan.json`,
las medidas de Godot en `state.json` y los hallazgos en `review.json`. Un código
distinto de cero requiere investigar. Si falta el informe, revisa los errores
de ejecución. Una referencia con alertas se rechaza.

- **check** carga el GLB mediante GLTFDocument sin pantalla. Recorre triángulos
  en coordenadas globales. Veinte segmentos longitudinales muestrean el gálibo
  entre ±1,5 m y alturas de 0,9 a 4,4 m sobre el plano. Tres rayos verticales
  exigen calzada y ambos rieles entre 0 y 12 cm en el paso a nivel. La base de
  cada malla de edificios debe llegar a 10 cm del plano o más abajo. Se comprueba
  la presencia de texturas de albedo por superficie. Se omiten los auxiliares
  de oclusión de MapGen. Las líneas de visión detectan intersecciones incluso
  con superficies transparentes. Pueden pasar obstáculos entre sondas, partes
  flotantes en una malla combinada o una textura equivocada.
- **render** añade Forward+, resolución 480 × 270, FOV vertical de 60°, sol y
  ambiente fijos, semilla 1 y paso de 1/60 s. Reproduce poses discretas de una
  escena estática. Una frontal y tres vistas a 2,7 m de altura, a 36 km/h en
  dirección −Z en los segundos 0, 2 y 4. Se descartan cuatro cuadros por pose y
  se toma la mediana de cinco para llamadas de dibujo y tiempo CPU de preparación
  del render (RenderingServer). Mide solo esa fase. No extrapolar FPS de
  llvmpipe a hardware real ni confundir estas muestras con el coste del juego.

Los límites iniciales de esta escena son 20 000 triángulos, 50 llamadas y
3 ms de preparación. Frente a una referencia se permite +10 % en triángulos y
+20 % más 2 llamadas o 0,5 ms, siempre dentro de los topes. Se exige el mismo
modo, guion, versión y dispositivo. Conserva también el controlador y las
dependencias. Se marca cada vista si el error absoluto medio RGB supera 3/255
o si más del 3 % de píxeles varía en más de 20 niveles en algún canal.
Los PNG *-diff amplifican el error ×4. Revisa las parejas tras cada cambio,
incluidos los pases. Archiva una referencia nueva solo tras aprobar el cambio.

## Prueba de control

```sh
pytest -q examples/qa/test_regressions.py
QA_RENDER=1 pytest -q examples/qa/test_regressions.py
```

La segunda orden incluye ambas modalidades. En una copia temporal se mueve
el edificio sobre la vía, se eleva la calzada y se quita el albedo de fachada.
Se exige salida 1 y alertas específicas. Se comprueba además la reacción a
métricas simuladas de 100 llamadas y 10 ms, y se regenera desde cero.

| Cabina a 2 s, limpia | Misma cámara, copia alterada |
|---|---|
| ![Vía libre](base.png) | ![Edificio obstruyendo la vía](mutation.png) |

Capturas propias del caso procedural, sin medios externos. Ejecución en Linux,
Godot 4.5.1 Forward+ Vulkan, llvmpipe LLVM 19.1.7. El caso limpio dio 13 936
triángulos, 26–28 llamadas, 0,006–0,012 ms de preparación y 0 píxeles cambiados
al regenerar. En la copia alterada la base pasó de −0,5 a 1,5 m y la calzada
de 0,05 a 1,05 m. Las cuatro vistas dispararon alerta. En la pareja mostrada
el error medio fue 25,04 y el 44,16 % de píxeles superó el umbral. Estas
capturas documentan la prueba. Genera la referencia en tu máquina.

## Llevar un tramo de SMS2 o Merval a revisión

1. Exporta un tramo estático con origen común en metros, +Y arriba, −Z norte.
   Usa geometría y medios con procedencia y derechos comerciales documentados.
   Copia el plan de referencia y adapta sus patrones de malla y superficies a
   los nombres de `state.json`. Un segmento `from` → `to` debe quedar libre,
   salvo si declara `height: [mínimo, máximo]`, que exige un impacto en ese
   rango Y. Ajusta los límites de base por malla a la cota local.
2. Para el replay del conductor guarda la semilla, sentido, hora, coordenadas
   y velocidad de la ruta a intervalos fijos. Integra distancia con
   `s += kmh / 3.6 * dt` entre 0 y 60 km/h, incluyendo paradas y aproximación
   a cruces. Interpola sobre el eje de vía levantado, suma la altura de ojos
   sobre el riel y apunta a un punto adelantado. Exporta cada muestra en
   `views` con id único, eye, target, seconds y kmh. Las poses mandan, los
   tiempos y velocidades documentan el muestreo. Añade sondas cortas de
   gálibo y visión que sigan las curvas y pendientes. Ajusta el presupuesto
   por tramo en la máquina objetivo.
3. Ejecuta ambas modalidades con `--glb tramo.glb --plan ruta.json` y destinos
   separados. Repite con el mismo guion y `--baseline` tras cada cambio.
   Para validar física, señalización, streaming o tráfico hay que reproducir
   los estados dentro del juego y medir allí los tiempos de cuadro.
4. Compara manualmente la vista frontal y de usuario con fotos reales
   autorizadas del mismo tren o edificio, tomadas desde ángulos equivalentes.
   Registra fuente, licencia, fecha, variante, proporciones, puertas, ventanas,
   señalética, materiales y decisión del revisor. La similitud entre renders
   no certifica identidad ni seguridad ferroviaria.

## Prueba con datos reales

[Reproducir y revisar Valparaíso y Santiago](sites/README.md). Incluye replay
con tráfico, agua animada, comparaciones entre revisiones, falsos positivos y
resultados de control sobre los PR #45 y #46.

Para comparar varias propuestas aisladas con un árbol de integración local,
consulta la [matriz de compatibilidad, capturas y comandos](sites/integration/README.md).
