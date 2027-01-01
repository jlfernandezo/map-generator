# Supermercados en su entorno

[Nueva prueba multivista sin anotaciones, cobertura y comparación en Caluire](MULTIVIEW.md).
**Las tres primeras comparativas usan observaciones asistidas.** La prueba independiente de Brixton al final muestra qué se obtiene sin anotaciones. La altura de los cuatro locales es estimada. Las fotos no se pegan al modelo.

![Fotografías acreditadas y renders peatonales desde el mismo punto antes y después](ground.jpg)

![Huellas proyectadas y renders aéreos de las mismas escenas](air.jpg)

Antes corresponde a 408210f, la primera versión de este PR. Ambas ejecuciones reciben las mismas huellas, DEM, correcciones de color y catálogo de prueba. El código anterior ignora las nuevas observaciones de fachada. Cada par usa la misma cámara, sol y escala. Las fotos tienen encuadre aproximado, sin calibración de lente ni ajuste de perspectiva. La primera columna aérea es un plano OSM sobre terreno plano, orientado como la cámara. [Fuentes, autores y licencias](CREDITS.md). La vista satelital externa se consulta por separado.

| Inmueble | Qué respalda la referencia | Dónde difiere el modelo |
|---|---|---|
| [Express de Lider, Ñuñoa](https://www.openstreetmap.org/way/1078932563) · [imagen aérea](https://www.arcgis.com/apps/mapviewer/index.html?basemap=satellite&center=-70.574873,-33.453725&level=19) | Foto de 2019, marquesina, soportes redondos, montantes, franja azul, hueco desplazado. Frente de 38,86 m según OSM. | La posición publicada cae dentro de la huella, por lo que solo ayuda a identificar la sucursal. Puerta estimada de 2,25 m para escalar la imagen. Texto completo Lider Express de OSM, con cartel rectangular en lugar del óvalo histórico. Sin parcela confirmada. |
| [Lidl, Kreuzbergstraße 40](https://www.openstreetmap.org/way/43945102) · [imagen aérea](https://www.arcgis.com/apps/mapviewer/index.html?basemap=satellite&center=13.3748695,52.4898153&level=19) | Foto de 2024, hastial sobre tramo de 16,22 m, acristalamiento parcial y carros cubiertos. Cubierta transversal y paneles contrastados desde arriba. Estacionamiento [192640128](https://www.openstreetmap.org/way/192640128). | Pendiente, paneles, posición del refugio y puerta aproximados. El refugio queda en el borde del encuadre. La vegetación y los coches cambian. |
| [Sainsbury’s, Clapham](https://www.openstreetmap.org/way/23081461) · [imagen aérea](https://www.arcgis.com/apps/mapviewer/index.html?basemap=satellite&center=-0.1359266,51.462071&level=19) | Fotos de frente, opuesta y trasera de 2008 a 2012. Vidrio inclinado, linterna, alero, frente de 30,53 m. Dos accesos OSM y [garaje contiguo](https://www.openstreetmap.org/way/23081462). | La altura de linterna y el vuelo no están medidos. Vidrio y rótulo más opacos, medianeras y edificios vecinos simplificados. Las fotos históricas pueden preceder cambios del local. |

## Qué funciona en otra ubicación

1. En la generación habitual las huellas delimitan los edificios. El uso y el tamaño filtran la tipología. Las puertas deben pertenecer a los nodos de la vía. Si faltan se consideran estacionamiento, calle de la dirección a 35 m o menos, calle cercana y finalmente muro largo. El motor de marcas y letreros sigue siendo el del proyecto.
2. Con fotos activas, el muestreador existente de Panoramax o Mapillary envía perfiles verticales al primer edificio que corta cada rayo. Se descartan ángulos rasantes, vértices y muros incompatibles con las entradas. Se exige una franja de color de cuatro muestras consecutivas por encima de un zócalo contrastado y al menos tres columnas compatibles repartidas en dos metros. Se estima cara, altura inferior de franja, color y centro. La puerta sin nodo usa ese centro como aproximación. Dos caras candidatas implican abstención. El análisis depende de cobertura, rumbo, altura de cámara y edificios de al menos 6 m. Un anuncio también puede producir falsos positivos.
3. En las pruebas asistidas se usa un manifiesto local acreditado. El compilador exige una sola coincidencia de marca y distancia de hasta 65 m a la huella o dirección exacta. El azimut, referencias de escala, recortes, categorías visuales y presencia de equipos proceden de revisión humana. Se calculan automáticamente el tramo, las medianas RGB y proporciones métricas y se emiten reglas normales. Las coordenadas e identificadores de ejemplo no intervienen en las reglas del motor.
4. La acera, el cruce y los bolardos se recortan contra el suelo disponible. El uso comercial delimita el ámbito cuando existe, sin valor catastral. Los carros requieren evidencia y una plaza compatible con los pasillos y la pendiente. La recepción de mercancía exige un acceso de carga explícito. Ninguna de las tres comparativas identifica uno. La disposición de equipos, paneles, farolas, peatones y vehículos es estimada.
5. El JSON registra en `stats.supermarkets` la fuente de altura, accesos, parcela, estacionamiento, carros y carga. `facade.method` distingue `reviewed_photo`, `street_profiles` y `procedural_fallback`. La confianza cualitativa media requiere revisión o varias vistas con acceso OSM. Una sola vista automática o una aproximación tienen confianza baja. Las etiquetas no son probabilidades calibradas.

## Control independiente sin observaciones por local

| [Brixton, Acre Lane](https://www.openstreetmap.org/way/300815350) · David Anstiss, 2011, CC BY-SA 2.0 | GLB sin observaciones, confianza baja |
|---|---|
| ![Referencia](brixton.jpg) | ![Resultado automático](fallback.jpg) |

El ensayo de rayos usa las coordenadas publicadas de cámara y objeto, campo visual supuesto de 70° y todos los edificios del extracto. Identifica la sucursal correcta y obtiene once perfiles, pero no acepta una banda cromática consistente. El árbol oculta parte del rótulo. La escena CLI sin observaciones usa el nombre de la calle y orienta la puerta hacia Acre Lane (352,2°). Antes elegía el costado (82,2°). Se corrigió la selección de calle tras observar ese fallo, por lo que este ejemplo es una regresión, no una estimación de precisión global. La modulación, el árbol, la posición del acceso y el rótulo del otro negocio OSM difieren de la foto. La prueba positiva del muestreador de perfiles usa una imagen sintética controlada. El preproceso multivista dispone además de una validación real en Caluire.

## Coste y reproducción

Godot 4.7.2, escenas de 280 × 280 m completas. Las superficies aproximan llamadas potenciales por pasada. No se midieron GPU, FPS ni ejecución dentro de SMS2 o Merval.

| Escena | Triángulos antes → después | Superficies | Materiales |
|---|---:|---:|---:|
| Ñuñoa | 105413 → 106011 | 284 → 282 | 76 → 74 |
| Berlín | 537980 → 540379 | 584 → 582 | 82 → 82 |
| Londres | 144557 → 146429 | 427 → 430 | 76 → 79 |

En Berlín las cuatro teselas pasan de 540379 a 61187 triángulos en LOD lejano. Godot cargó las ocho mallas. Los detalles usan lotes comunes y se retiran a distancia. El validador urbano mantiene los recuentos anteriores en cada comparación. Berlín sin incidencias, Ñuñoa con un aviso de calle tapada, Londres con dos errores y nueve avisos de interferencias de calles, veredas y un vehículo. Brixton tiene tres avisos.

Desde la raíz, con dependencias del proyecto, Blender, Godot y DejaVu Sans. El script prepara una caché separada con OSM incluido, necesita conexión inicial para el DEM Terrarium y llama a `python -m mapgen generate` en modo offline. El control independiente no usa las observaciones de fachada y conserva el catálogo común de la prueba.

```sh
d=examples/supermarkets/sites
python -m mapgen.store_evidence "$d/sources.json" "$d"/*.json.gz > /tmp/observations.json
diff "$d/observations.json" /tmp/observations.json
git worktree add --detach /tmp/pr38 408210fb6c891542078e55c5bc68466a8a088350
py=$(command -v python)
root=$PWD
(cd /tmp/pr38 && PYTHONPATH=/tmp/pr38 "$py" "$root/$d/generate_sites.py" /tmp/oldsites nunoa kreuz clapham)
export PYTHONPATH=.
python "$d/generate_sites.py" /tmp/finalsites nunoa kreuz clapham
python "$d/generate_sites.py" /tmp/checksites brixton --bare
SAMPLES=10 blender -b -t 4 -P "$d/render_sites.py" -- /tmp/oldsites /tmp/finalsites /tmp/checksites
python "$d/compare_sites.py" /tmp/oldsites /tmp/finalsites
python -m mapgen generate 52.4898153 13.3748695 -r 140 --cache-dir /tmp/finalsites/cache --rules /tmp/finalsites/kreuz.rules.json --offline --no-photos --no-ml-buildings --no-download-textures --parked-cars --pedestrians --traffic --quiet --tiles 140 -o /tmp/finaltiles
godot --headless --script "$d/check_sites.gd" -- /tmp/oldsites/*.glb /tmp/finalsites/*.glb /tmp/finaltiles/*.glb
python -m pytest -q tests/test_store_sites.py tests/test_supermarkets.py tests/test_architecture.py tests/test_marcas.py tests/test_branch_photos.py tests/test_iconic.py
```
