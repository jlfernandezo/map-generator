# El edificio y su calle

Las láminas muestran la escena generada con el primer borrador del PR #37 (`ce05dd5`, izquierda) y la revisión con el mismo extracto OSM, reglas, cámara e iluminación (derecha). Arriba, perspectiva a 1,72 m. Abajo, vista ortográfica inclinada 47°. Cada toma mide 960 × 600 px. Los enlaces de cada caso abren las fotografías reales y la cartografía para cotejo. No se redistribuyen imágenes de terceros.

Se procesaron [cuatro extractos](../../../examples/public_facades/context) de [© colaboradores de OpenStreetMap, ODbL](https://www.openstreetmap.org/copyright). Son recortes simplificados de vías y nodos, sin relaciones completas. Incluyen calles, veredas y construcciones vecinas. El terreno es plano para aislar los cambios. La cámara y las proporciones se estimaron visualmente. Las comprobaciones de ancho y orientación son sobre la huella proyectada, sin levantamiento de campo ni calibración fotogramétrica absoluta.

## Santiago · Biblioteca de Santiago

[Vista frontal del museo](https://www.mnhn.gob.cl/inmuebles/biblioteca-de-santiago) · [Otra vista de la plaza](https://www.patrimoniocultural.gob.cl/noticias/la-biblioteca-de-santiago-celebra-16-anos-con-multiples-panoramas) · [Huella y entorno](https://www.openstreetmap.org/way/173295662)

Se identifica el frente interior de 59,96 m orientado a 264,53°. El análisis de la banda de ventanas da una fracción oscura de 45,9 %. Los dos remates, los ejes verticales, la marquesina y la plaza enlosada proceden de la lectura visual. La altura de 16,4 m y los cuatro niveles se introdujeron como estimaciones en las reglas locales. Cuatro jardineras aproximan la franja plantada. La explanada modelada cubre solo el sector de ingreso. Faltan la tipografía vertical, los desniveles exactos, los detalles de cubierta y parte del entorno al otro lado del recinto.

![Santiago, peatón y vista aérea](santiago.jpg)

## Helsinki · Biblioteca Rikhardinkatu

[Foto municipal utilizada](https://www.hel.fi/en/news/major-renovation-of-rikhardinkatu-library-progressing) · [Proyecto municipal y vista de esquina](https://www.hel.fi/en/urban-environment-and-traffic/urban-planning-and-construction/plans-and-building-projects/rikhardinkatu-library-major-renovation) · [Huella y entorno](https://www.openstreetmap.org/way/22463157)

La posición del ingreso y los tres niveles proceden de OSM. La cara de 44,81 m mira a 176,20°. La medición de la imagen pequeña de 256 px da 36,5 % de abertura aparente, con mayor incertidumbre por resolución. En la revisión visual se corrigió la continuidad lateral de los arcos y de la cornisa sobre un retorno de unos 17,8 m. Se introdujeron un zócalo, un último nivel claro y un frontón. Los 15 m, el relieve, los tonos y el ritmo lateral se estiman. No se reproduce la ornamentación fina ni el techo real completo.

![Helsinki, peatón y vista aérea](helsinki.jpg)

## Londres · St George’s Town Hall

[Foto de referencia de Cable Street](https://www.loopnet.co.uk/listing/236-cable-st-london/22147560/) · [Detalle e inventario de Historic England](https://historicengland.org.uk/listing/the-list/list-entry/1242346) · [Huella y entorno](https://www.openstreetmap.org/way/41981763)

El inventario documenta ocho módulos, el pórtico en el sexto desde la izquierda, una puerta lateral, columnas, reja y dos plantas. La vía aporta la piedra y las plantas. La cara de 26,54 m mira a 357,07°. La banda superior da 49,4 % de abertura aparente. Se estiman 11,6 m. Faltan los relieves, la diferencia entre ladrillo lateral y piedra frontal, el mural y los árboles delante del edificio. Se rechazaron posiciones de arbolado que chocaban con el margen reservado para calles.

![Londres, peatón y vista aérea](london.jpg)

## San Isidro · escuela, caso de control sin foto

[Edificio](https://www.openstreetmap.org/way/709685993) · [Recinto](https://www.openstreetmap.org/way/903613622)

La geometría de las alas y la parcela son cartográficas. La galería se activó para evaluar el modo estimado. No hay evidencia suficiente para confirmar su existencia, los acabados, la altura de 9,8 m o las ventanas. El programa selecciona tramos de patio despejados con un presupuesto de 42 m. No se deducen canchas o rejas por el mero uso escolar. El caso no acredita parecido fotográfico.

![San Isidro, peatón y vista aérea](san-isidro.jpg)

## Qué se automatiza

1. Se suministra una foto local de procedencia conocida y una ficha `evidence` con identificador de vía, centro en latitud y longitud, orientación, ancho aproximado y cuatro esquinas normalizadas de una hilera de vanos. La selección de la fuente, la banda y los rasgos singulares es humana. No hay descarga automática ni búsqueda por nombre.
2. `python -m mapgen.public_evidence ficha.json foto.jpg > reglas.json` comprueba la vía, el centro (5 m) y una cara única por rumbo y ancho. Rectifica la banda por homografía con Pillow y NumPy y separa zonas claras y oscuras por percentiles. Rechaza bajo contraste y menos de tres intervalos oscuros. El ancho relativo de vano se estima a partir de la proporción oscura, susceptible a sombras, columnas, árboles y reflejos. Las coordenadas solo sirven con el mismo encuadre de origen. El resultado se aplica mediante `--rules reglas.json`. Las fichas incluyen los valores obtenidos para reproducción sin fotos.
3. El generador utiliza la huella, los pisos y el frente. Las instrucciones de relieve solo se aplican si se valida el frente. Las alturas fotointerpretadas de los tres ejemplos figuran bajo `rules.tags`, separadas de los datos originales de `elements`. Las demás caras sin evidencia se completan proceduralmente. La puerta principal cartografiada tiene prioridad sobre el módulo manual. Las elevaciones de la rama base siguen teniendo prioridad.
4. El patio usa la parte cóncava de la huella dentro de la parcela escolar. Se recortan edificios, áreas de juego, obstáculos, vegetación cartografiada y calzadas. Las canchas, anexos, rejas y vegetación etiquetados se dejan a las capas existentes del motor. El mobiliario de acceso generado no constituye una ruta navegable ni una colisión. Se evita proyectar anexos no documentados.

## Reproducción y coste

Desde esta rama con las dependencias instaladas, usar la misma versión del script para las dos revisiones. El script prepara una caché temporal y ejecuta `python -m mapgen generate` en modo offline. Para disponer de la comparación aislada original, omitir `--context`.

```sh
git worktree add --detach /tmp/public-v1 ce05dd5ac2640f4207e4f769641b744aaacec7c1
script="$PWD/examples/public_facades/generate.py"
(cd /tmp/public-v1 && python "$script" /tmp/prev --context)
python "$script" /tmp/updated --context
blender -b -t 4 -P examples/public_facades/render_context.py -- /tmp/prev /tmp/updated
godot --headless -s "$PWD/examples/public_facades/check.gd" -- /tmp/prev/*.glb /tmp/updated/*.glb
python -m pytest -q tests/test_public_grounds.py tests/test_public_facades.py
```

Godot 4.7.2 importó los ocho GLB. Materiales y superficies se mantuvieron constantes por pareja. Los triángulos son de toda la escena y las superficies son una aproximación al número de envíos de dibujo por pasada.

| Lugar | Edificios | Árboles | Triángulos antes → después | Materiales | Superficies | MB antes → después |
|---|---:|---:|---:|---:|---:|---:|
| Santiago | 4 | 51 | 63 431 → 65 648 | 39 | 125 | 7,23 → 7,42 |
| Helsinki | 26 | 0 | 48 089 → 51 099 | 43 | 78 | 7,61 → 7,79 |
| Londres | 24 | 50 | 92 821 → 95 348 | 64 | 195 | 12,01 → 12,18 |
| San Isidro | 33 | 4 | 54 443 → 55 193 | 43 | 125 | 8,01 → 8,07 |

Las pruebas comprueban que la malla de detalle queda fuera de la versión lejana. Los avisos de calidad son idénticos en ambas generaciones. Se mantienen 12 posibles obstrucciones de calle en Helsinki, una en Londres y una de calle y otra de vereda en Santiago. No se midieron FPS, cambios de LOD durante un recorrido, rendimiento en SMS2/Merval ni la interfaz web.
