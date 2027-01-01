# Grafitis en el entorno ferroviario y urbano

**Histórico de [14990da](https://github.com/jlfernandezo/map-generator/commit/14990dace16b6b47ce4b66f7b879e9b593f30e7e).** Ver la [revisión actual con atlas, imágenes cercanas y movimiento](revision.md). Para reproducir esta primera comparación usa ese commit como árbol de revisión.

La comparación usa como base [main 2d6a405](https://github.com/jlfernandezo/map-generator/commit/2d6a4052871cf151a80162a9417ee45e031bf19d), que ya incluía grafitis en edificios y puentes. En Santiago faltaba por completo la pintura de los cierres que genera `trackside`. Ahora aparecen 73 intervenciones en sus 204 m de muro, contando ambas caras. El total de la escena baja porque se descartan fachadas con huecos. La prueba de Tokio se reservó para comprobar las mismas reglas sin ajustar parámetros locales.

| Cámara | Base | Cambio |
|---|---|---|
| Santiago, cabina de tren | ![Santiago base](cl-before-cab.jpg) | ![Santiago con pintura en el cierre](cl-review-cab.jpg) |
| Santiago, aérea | ![Santiago aérea base](cl-before-air.jpg) | ![Santiago aérea nueva](cl-review-air.jpg) |
| Londres, cabina de calle | ![Londres base](gb-before-cab.jpg) | ![Londres nueva](gb-review-cab.jpg) |
| Londres, aérea | ![Londres aérea base](gb-before-air.jpg) | ![Londres aérea nueva](gb-review-air.jpg) |
| Berlín, cabina de calle | ![Berlín base](de-before-cab.jpg) | ![Berlín nueva](de-review-cab.jpg) |
| Berlín, aérea | ![Berlín aérea base](de-before-air.jpg) | ![Berlín aérea nueva](de-review-air.jpg) |
| Tokio, cabina de calle | ![Tokio base](jp-before-cab.jpg) | ![Tokio nueva](jp-review-cab.jpg) |
| Tokio, aérea | ![Tokio aérea base](jp-before-air.jpg) | ![Tokio aérea nueva](jp-review-air.jpg) |

## Evidencia, límites y control

* Cada GLB representa 300 × 300 m, plano y sin fotos, ortofoto, descargas de texturas ni reconocimiento de monumentos. Solo Santiago usa una cámara sobre vías. Las otras tres vistas bajas son aproximaciones a la altura de un conductor en calle. Los encuadres ilustran superficies concretas, no una muestra aleatoria de prevalencia. La primera posición ensayada en Tokio ocultaba la pared tras otro edificio. Se movió la cámara en ambas versiones.
* `stats.graffiti_detail.mapped_art` cuenta geometrías de arte presentes en la entrada, incluidas las que quedan fuera del recorte. Las etiquetas [artwork_type=graffiti](https://wiki.openstreetmap.org/wiki/Tag:artwork_type=graffiti) y [mural](https://wiki.openstreetmap.org/wiki/Tag:artwork_type=mural) no identifican por sí solas la cara pintada. Reservamos 4 m y, dentro de 100 m, aumentamos el peso de piezas y multiplicamos la propensión por 1,25. Berlín trae 37 referencias, las otras entradas ninguna. El extracto reducido de Santiago tampoco trae el país. Las cachés antiguas pueden omitir estas referencias.
* `estimated`, `types` y `surfaces` contabilizan las pinturas generadas. Ninguna reproduce una obra observada. Las tasas son heurísticas según vías, puentes, uso industrial, urbanización y arte local mapeado. La paleta se siembra con ISO del país si está disponible. Es una variación artística y no una medición de estilos nacionales. El código no lee texto, marcas ni firmas para dibujar. No se usa fotografía como textura.
* Se comprueba el espacio frontal inmediato, el suelo bajo el dibujo, la exposición de medianeras y la orientación hacia vías cercanas. Solo se consideran caras verticales compatibles y paños sin huecos conocidos. La distancia a la vía es una aproximación a la visibilidad. No se trazan rayos desde cada cabina. Pueden faltar accesos, patrimonio o geometría de obstáculos en OSM. Las alturas de techos vecinos se estiman respecto a la referencia del edificio.
* Se conservan el PBR del soporte y el material compartido `Grime`, con rugosidad 0,92. Un atlas RGBA de 1024² contiene seis firmas, dos throw-ups, tres piezas angulares y las manchas. El desgaste y las capas antiguas se componen antes de exportar. Se evita crear normales de relieve para pintura fina. El desplazamiento de pintura es 34 mm y el de las manchas 30 mm. Cada calcomanía cuesta dos triángulos y comparte el tope de 8000. Se mantienen los grupos de 128 m y `mapgen_range=260` para consumidores que apliquen esos metadatos. El importador directo de esta prueba no aplica el corte.
* `--rules` acepta `{"grime":{"graffiti":0}}` para quitar la pintura, `{"grime":{"enabled":false}}` para quitar también las manchas y `{"grime":{"exclude_ids":[123,456]}}` para reservar objetos OSM por ID numérico, sin distinguir tipos. También sirve `{"tags":{"way/123":{"graffiti":"no"}}}`. Las exclusiones se propagan espacialmente en estructuras agrupadas, con un margen de 12 m en ejes de puentes. Un viaducto más ancho puede requerir exclusiones adicionales. La misma entrada, opciones y semilla de escena dan la misma distribución.

## Presupuesto

| Sitio | Grafitis base → cambio | Firmas / infladas / piezas | Triángulos totales base → cambio | Δ bytes GLB | Llamadas cabina / aérea base → cambio |
|---|---:|---:|---:|---:|---|
| CL | 207 → 170 | 75 / 37 / 58 | 232838 → 232436 | +451136 | 72 / 64 → 72 / 66 |
| GB | 1113 → 28 | 14 / 6 / 8 | 395080 → 390306 | +142520 | 162 / 117 → 162 / 117 |
| DE | 84 → 11 | 7 / 2 / 2 | 199961 → 198047 | +343908 | 281 / 102 → 281 / 102 |
| JP | 1006 → 46 | 35 / 5 / 6 | 236392 → 228380 | −84236 | 243 / 103 → 243 / 103 |

Godot 4.5.1 estable f62fdbde1, Forward+, Vulkan 1.4.305 llvmpipe LLVM 19.1.7, 800 × 450. Ocho cuadros tras cinco de calentamiento. Medias de ms/cuadro, cabina y aérea respectivamente, de base a cambio. CL 86,5 / 79,6 → 77,1 / 80,3. GB 78,5 / 55,4 → 67,5 / 98,8. DE 265,3 / 118,4 → 197,6 / 133,0. JP 303,3 / 126,0 → 264,9 / 123,5. Hay carga simultánea de CPU y compilación de shaders. Estas cifras no permiten inferir FPS de GPU ni una mejora de velocidad. El atlas con grano aumenta el tamaño en tres archivos. En Santiago aparecen dos grupos visibles adicionales desde arriba.

`audit.py` comprobó la orientación vertical y el orden de vértices de los 510 triángulos de pintura. Cero cruces de sus cajas 3D con las de triángulos exportados de calzada, acero de vía, señales y puertas de garaje identificados por material. Es una prueba acotada a estas mallas estáticas. No certifica ventanas dibujadas en texturas, todo el mobiliario, otras escenas ni ausencia de parpadeo en movimiento. Los hallazgos generales de `quality` fueron idénticos por lugar en ambas versiones, incluidos un edificio sobre vía en Santiago y diez en Londres, además de avisos de calles o veredas tapadas.

El atlas PNG pasa de 571743 a 1049328 bytes sin aumentar su resolución. La dilatación de las máscaras binarias se hizo separable por filas y columnas. En una ejecución fría por versión, `time.process_time()` alrededor de `grime.atlas()` midió 13,075 → 2,174 s de CPU con Pillow 13 y NumPy 2.6. El resultado se almacena en caché.

### Prueba de corredor y desactivación

También se ejecutó `mapgen corridor` sobre la [vía de Santiago 482594426](https://www.openstreetmap.org/way/482594426), recortada a X entre −149 y 149 e Y entre −90 y 100 m en la proyección local de Santiago. Con 198,17 m de recorrido, ancho lateral 35 m, tramo 400 m, origen −33.4632, −70.6793, relieve plano y fondos desactivados, se exportaron el índice, las texturas, un GLB detallado y su LOD. La malla detallada tiene dos grupos `Grime` y la lejana ninguno. En corredor los contadores son **previos al recorte** del cuadrado de trabajo. Se propusieron 97 grafitis de cierre y quedaron 119 triángulos de pintura tras recortar. Con `--rules` y `{"grime":{"graffiti":0}}` se comprobaron cero triángulos de pintura, con las mismas 139 manchas propuestas.

## Fuentes y reproducción

Geometría y datos © [colaboradores de OpenStreetMap](https://www.openstreetmap.org/copyright), [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). Para Chile se reutiliza [scl.json.gz y su procedencia](../qa/sites/README.md#datos-y-licencias). En el resto se leen nodos etiquetados y vías completas del API de OSM, sin relaciones y con el país indicado en el ensayo. Son extractos cambiantes. Los SHA-256 de las entradas originales permiten detectar deriva. No se publican historiales ni datos de editores.

| Código y origen | SHA-256 |
|---|---|
| [CL](https://api.openstreetmap.org/api/0.6/map.json?bbox=-70.682,-33.466,-70.677,-33.461), archivo comprimido del repositorio | `e0ad63b68eb509a9dedeff1bd9f50df8d86091245488abfda2b8b45c7d62ae05` |
| [GB](https://api.openstreetmap.org/api/0.6/map.json?bbox=-0.085,51.500,-0.077,51.505) | `2eaf8da1994daf9069f1f7d823d616c2a4e54efcb220401f15f585c562b5a843` |
| [DE](https://api.openstreetmap.org/api/0.6/map.json?bbox=13.441,52.502,13.449,52.507) | `ae5f2b12d9d270cadeadfa853f08943c262beed64c6062072f3fb818f4828263` |
| [JP](https://api.openstreetmap.org/api/0.6/map.json?bbox=139.769,35.695,139.777,35.700) | `c1e79207d3f6ec9edeb990aa13a8793e476a008badde662c3a6fa79fe3ad2c66` |

Guardar los tres JSON en `$data/gb`, `$data/de` y `$data/jp`. Desde la raíz del candidato, con la CLI instalada, `data` como ruta absoluta y `godot` apuntando a 4.5.1, ejecutar en Bash. Las cachés son de prueba y no deben mezclarse con las de producción.

```bash
set -eu
work=$(mktemp -d)
git worktree add --detach "$work/base" 2d6a4052871cf151a80162a9417ee45e031bf19d
mkdir "$work/project"
echo 'config_version=5' > "$work/project/project.godot"
for variant in before review; do
    tree="$PWD"
    if [ "$variant" = before ]; then tree="$work/base"; fi
    for code in cl gb de jp; do
        PYTHONPATH="$tree" python examples/graffiti/compare.py "$code" "$data" "$work/$variant"
        case "$code" in
            cl) set -- -107.4 2.86 -56 -112.82 1.16 -67 ;;
            gb) set -- -104.8 2.25 -57 -101.6 1.05 -66 ;;
            de) set -- 85 2.4 13 76 1.2 16 ;;
            jp) set -- -22 2.25 146.71 -22.3 1.12 140.2 ;;
        esac
        godot --path "$work/project" --rendering-method forward_plus --resolution 800x450 \
            --audio-driver Dummy -s "$PWD/examples/graffiti/review.gd" -- "$work/$variant/$code/map.glb" "$@"
    done
done
python examples/graffiti/audit.py "$work"/review/*/map.glb
```
