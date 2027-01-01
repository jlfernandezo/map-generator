# Caluire sin anotaciones de imagen

![Toma de control, escena anterior y reconstrucción automática](caluire.jpg)

[Biocoop Montée des Soldats, vía 106631409](https://www.openstreetmap.org/way/106631409). A la izquierda se reproyecta una panorámica de Grand Lyon en la cámara de comparación. En el centro aparece el modelo anterior 5cec782 sin fotos. A la derecha se usa el consenso de cinco cámaras. [Fuentes y licencias](CREDITS.md#prueba-multivista).

La fuente del nombre es OSM. La puerta usa el nodo [9216570328](https://www.openstreetmap.org/node/9216570328). La fotografía determina la geometría del panel, la posición y el ancho aparente del texto y los colores. La geometría del acceso, el techo, los materiales y los vecinos siguen siendo estimaciones. El rótulo usa la tipografía del atlas. No recupera los símbolos laterales. Tampoco reproduce la baranda ni los coches de la foto. La pendiente del DEM deja más zócalo a la derecha. La corrección del suelo también funciona sin fotos si hay una sola puerta principal cartografiada.

## De la cámara al muro

El preproceso local `mapgen.store_survey` usa el enfoque de selección por visibilidad del [PR 37](https://github.com/jlfernandezo/map-generator/pull/37), los mismos ejes y altura de cámara del módulo de fotos y el filtro comercial existente. Requiere un extracto OSM con vecinos y nodos de entrada y una colección STAC local con JPEG panorámicos identificados por UUID. No consulta un servicio automáticamente desde el generador normal. El inmueble se selecciona por geometría y accesos, sin consultar su nombre ni ID de ejemplo.

Se aceptan panoramas de 360° con productor, fecha, licencia abierta admitida, rumbo y precisión horizontal declarada de hasta 4 m. Se exige un acceso público en la cara observada. El selector descarta tomas dentro de edificios, comprueba once líneas de visión y exige que las cámaras estén separadas más de 1,5 m. Selecciona entre cuatro y seis y aparta la segunda en el orden geométrico. El detector busca un panel cromático con muros laterales diferenciados, mide la extensión de trazos claros en su interior y exige al menos tres vistas concordantes. No lee palabras por OCR. Las medidas se transforman en reglas de geometría, sin pegar fotos al GLB.

## Resultados y límites

| Medida sobre el muro de 22,65 m | Mediana de cinco vistas | Control |
|---|---:|---:|
| Borde izquierdo del panel | 4,625 m | 4,562 m |
| Borde derecho | 15,125 m | 15,188 m |
| Centro del rótulo | 9,844 m | 9,812 m |
| Ancho de los trazos | 4,592 m | 4,645 m |
| Cota superior | 6,812 m | 6,750 m |
| Cota inferior | 3,688 m | 3,625 m |

[Primer informe](control.json) y [segunda serie de seis cámaras sin solapamiento](repeat-control.json). En la segunda serie se aceptan tres de cinco medidas y se rechazan dos discordantes. La diferencia máxima frente al control de esa serie es de 0,312 m. Los datos se redondean a una rejilla de 16 píxeles por metro. Las cámaras declaran 2 m de precisión horizontal. La concordancia entre tomas de una misma secuencia solo mide repetibilidad. El primer grupo se inspeccionó durante el desarrollo del detector. La toma de control no participa en la mediana y sustituirla por negro conserva las mismas reglas. La segunda serie se descargó después de fijar los umbrales. Ambas proceden del mismo recorrido. Confianza media para el panel. No se comprobó precisión topográfica ni generalización positiva en otra cadena.

**Cobertura limitada.** [Cribado exploratorio](screen.csv) de 408 vías OSM con shop=supermarket y building en ventanas de Francia. 58 tenían algún nodo de entrada. Con una página de hasta 200 tomas por zona y los filtros geométricos, solo tres pasaron a análisis de imagen. Se aceptó una. Carrefour 84818012 y Auchan 70147858 no dieron consenso. El cribado preliminar se realizó sobre cada vía y sus nodos. Se repitió Caluire con los vecinos antes de generar el modelo. La tabla conserva el número de cámaras seleccionadas, con cero cuando el grupo no alcanzó el mínimo. La selección es de conveniencia. El porcentaje no estima la cobertura mundial. [Brixton](README.md#control-independiente-sin-observaciones-por-local) permanece como control negativo del muestreador de calle.

En Ñuñoa, cuando el nombre contiene una denominación más específica que la marca, el atlas escribe el texto completo de OSM. En este caso figura **Lider Express**. La forma ovalada y la tipografía histórica quedan sin verificar para el catálogo. No hay reglas por cadena.

## Reproducción

Instalar los extras recognition y dev del proyecto. Desde la raíz se necesitan Blender, Godot y acceso inicial al DEM. Para una zona nueva pasar su extracto, catálogo STAC y archivos UUID.jpg adyacentes. El JSON obtenido se entrega a `python -m mapgen generate` con `--rules`. Los parámetros de cámara de los ejemplos solo se usan al renderizar.

```sh
export PYTHONPATH=.
d=examples/supermarkets/sites
python -m mapgen.store_survey "$d/caluire.json.gz" "$d/panoramas/catalog.json" --report /tmp/control.json > /tmp/survey.json
diff "$d/survey.json" /tmp/survey.json
python -m mapgen.store_survey "$d/caluire.json.gz" "$d/panoramas/repeat.json" --report /tmp/repeat.json > /tmp/repeat-rules.json
STORE_RULES=/tmp/survey.json python "$d/generate_sites.py" /tmp/auto1 caluire
git worktree add --detach /tmp/survey-base 5cec7829a92c7971619fb17d43a2785729620aff
py=$(command -v python)
root=$PWD
(cd /tmp/survey-base && PYTHONPATH=/tmp/survey-base "$py" "$root/$d/generate_sites.py" /tmp/auto0 caluire --bare)
ONLY=caluire VIEW=ground SAMPLES=12 blender -b -t 4 -P "$d/render_sites.py" -- /tmp/auto0 /tmp/auto1
python "$d/compare_survey.py" /tmp/auto0 /tmp/auto1
godot --headless --script "$d/check_sites.gd" -- /tmp/auto0/caluire.glb /tmp/auto1/caluire.glb
python -m pytest -q tests/test_store_survey.py tests/test_store_sites.py tests/test_supermarkets.py tests/test_architecture.py tests/test_iconic.py tests/test_marcas.py tests/test_branch_photos.py
```

Godot 4.7.2 cargó ambas escenas con 477 superficies y 82 materiales. Los triángulos pasaron de 255381 a 255701. El validador registró los mismos tres avisos. Una segunda generación produjo un GLB idéntico byte a byte. Sin perfilado de GPU ni pruebas de conducción en SMS2 o Merval.
