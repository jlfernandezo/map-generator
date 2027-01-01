# Escuelas, bibliotecas y municipalidades

[Ver la revisión con contexto, medición de fotografías y comparativas peatonales y aéreas](context/README.md). Las imágenes siguientes corresponden a la primera iteración aislada.
Estas vistas muestran reconstrucciones parciales de edificios existentes. Se aisló cada huella sobre suelo plano. La fila de imágenes compara el commit `4f2475f6` (izquierda) con esta rama (derecha) usando la misma proyección ortográfica, escala, iluminación y resolución de 780 × 490 por vista. Los dos modelos reciben las mismas reglas. Las fotos se consultaron solo para interpretar rasgos externos, sin incorporarlas al repositorio ni al GLB.

## Casos y procedencia

[© colaboradores de OpenStreetMap, ODbL](https://www.openstreetmap.org/copyright). Los extractos JSON en [examples/public_facades](../../examples/public_facades) incluyen versión y geometría de cada vía, sin historiales ni nombres de personas. Se separan las etiquetas OSM de las interpretaciones en `rules.tags`. Las alturas indicadas son estimaciones del generador. Ninguna de estas cuatro vías aporta una altura medida. Las anchuras son distancias proyectadas de la huella. Los recuentos, proporciones y colores en las reglas son aproximaciones visuales, no mediciones de campo.

### Biblioteca de Santiago, Chile

[OSM 173295662 v9](https://www.openstreetmap.org/way/173295662/history/9) · [Foto del Museo Nacional de Historia Natural](https://www.mnhn.gob.cl/inmuebles/biblioteca-de-santiago) · [Descripción del hormigón y la fachada art déco](https://patrimonio.bienes.cl/patrimonio/biblioteca-de-santiago-ex-direccion-de-aprovisionamiento-del-estado/)

Planta en L, 14,4 m estimados. Se ajusta el ala de unos 60 m orientada al oeste con pilastras y huecos separados. Se aproxima la posición del acceso en la imagen. Faltan los remates elevados y la marquesina real. Los aleros de otras caras son hipotéticos.

![Santiago antes y después](santiago.jpg)

### Biblioteca Rikhardinkatu, Helsinki, Finlandia

[OSM 22463157 v18](https://www.openstreetmap.org/way/22463157/history/18) · [Foto municipal](https://www.hel.fi/en/urban-environment-and-traffic/urban-planning-and-construction/plans-and-building-projects/rikhardinkatu-library-major-renovation)

Tres pisos OSM, 10,2 m estimados. La entrada principal sigue el nodo cartografiado de Rikhardinkatu. Se distinguen el último piso de ventanas cortas, las pilastras y las cornisas. Se simplifican arcos, molduras y el frontón central.

![Helsinki antes y después](helsinki.jpg)

### St George’s Town Hall, Londres, Reino Unido

[OSM 41981763 v7](https://www.openstreetmap.org/way/41981763/history/7) · [Vista exterior de Cable Street](https://www.loopnet.co.uk/listing/236-cable-st-london/22147560/)

Dos niveles y piedra en OSM, 7 m estimados. Se sigue la clasificación municipal de la vía, aunque la ficha describe el antiguo ayuntamiento. La vista frontal sugiere una planta alta con ventanas mayores, pilastras y una entrada lateral. El material de fondo usa el acabado liso del motor. Faltan el despiece de piedra, relieves y capiteles.

![Londres antes y después](london.jpg)

### Escuela de San Isidro, Argentina

[OSM 709685993 v5](https://www.openstreetmap.org/way/709685993/history/5). Se compara exclusivamente contra la huella. Se conservan quiebres y alas alrededor del espacio abierto. No se aportaron calles, accesos ni fotos. Los 9,8 m, niveles, material, ventanas corridas y parasoles son estimados. El patio abierto de esta escuela difiere del anillo interior cubierto por la prueba unitaria.

![San Isidro antes y después](san-isidro.jpg)

## Uso

Con detalles de fachada activos, `mapgen generate` y el generador web usan la misma ruta en `scene.generate`. Solo se consideran edificios explícitos de tipo `school`, `library`, `townhall` o con estas amenidades y tipo genérico compatible. Se omiten partes, usos incompatibles, medianeras, comercios, iconos y casos con foto, perfil o elevación prioritaria. El volumen, los patios, los techos, la paleta local y las alturas siguen a cargo del motor base. El acabado liso conserva la textura de ladrillo cuando corresponde. Los demás detalles comparten vidrio y molduras de la escena.

Para aportar rasgos sin publicar fotos, usa `--rules` con el objeto `rules` del ejemplo correspondiente. Cada clave va bajo `tags` y el identificador `way/…`.

* `mapgen:front_azimuth` indica la normal exterior en grados desde el norte hacia el este. `mapgen:front_width` se expresa en metros. Se requiere una única cara exterior compatible a menos de unos 10° y con una diferencia máxima del 8 % de su longitud.
* `mapgen:front_bays` reparte los módulos visibles de izquierda a derecha mirando de frente. El paso admisible es de 2,4 a 10 m. `mapgen:entry_bay` empieza en 1. El valor 0 omite la indicación. `mapgen:pilasters=yes`, `mapgen:cornice=yes` y `mapgen:upper_windows=short|tall` ajustan el relieve y los huecos superiores.
* El punto único `entrance=main` sobre el borde exterior tiene prioridad. Sin punto se prueba el módulo indicado y después la calle próxima. Varias entradas principales ambiguas o la ausencia de evidencia no producen una puerta. Los contadores `public_entry_mapped`, `public_entry_reference` y `public_entry_estimated` distinguen su origen en `stats.building_details`. La consulta añade nodos principales y admite la caché anterior sin conexión.
* Sin patrón se usa la función, el acabado y la longitud de la cara. En climas cálidos se añaden aleros hacia el ecuador en caras sin referencia. La prueba de despeje es puntual. No se garantiza separación completa en callejones o entrantes estrechos.
* Se admiten hasta seis pisos de 2,35 a 6 m y 320 módulos por edificio. Fuera de esos límites se usa el muro base. El detalle pertenece a `Details_*`, fuera de colisión y de la malla lejana. `--no-facade-details` desactiva la ruta.

## Reproducir

Con las dependencias instaladas en el mismo entorno, desde la raíz de esta rama se puede usar un segundo checkout temporal. El script prepara una caché aislada, ejecuta la CLI sin red y guarda el GLB y sus metadatos.

```sh
git worktree add --detach /tmp/public-base 4f2475f6feef82054fc2ff6cf559b3e6af99fe47
script="$PWD/examples/public_facades/generate.py"
(cd /tmp/public-base && python "$script" /tmp/before)
python "$script" /tmp/after
godot --headless -s "$PWD/examples/public_facades/check.gd" -- /tmp/before/*.glb /tmp/after/*.glb
blender -b -t 4 -P examples/public_facades/render.py -- /tmp/before /tmp/after
python -m pytest -q tests/test_public_facades.py
```

## Coste de las escenas aisladas

Godot 4.7.2 en modo headless, importación mediante GLTFDocument. Los totales incluyen terreno y oclusores. Se cuentan materiales declarados del GLB, incluso sin uso, y superficies importadas como aproximación a envíos de dibujo por pasada. No se midieron llamadas reales de GPU ni FPS. Solo se renderizaron edificios, manchas y sombras de contacto sobre un plano neutro en Blender 4.3.2.

| Caso | Triángulos antes → después | Solo Details | Materiales | Superficies | MB |
|---|---:|---:|---:|---:|---:|
| Santiago | 5637 → 9933 | 0 → 4296 | 11 → 14 | 9 → 11 | 1,39 → 1,74 |
| Helsinki | 21249 → 22275 | 0 → 1026 | 13 → 16 | 11 → 13 | 1,89 → 2,02 |
| Londres | 16584 → 17028 | 0 → 444 | 13 → 16 | 10 → 12 | 1,76 → 1,84 |
| San Isidro | 15178 → 9112 | 8232 → 2166 | 14 → 14 | 12 → 12 | 1,75 → 1,32 |

Santiago tiene 287 módulos y 148 parasoles. Es el mayor incremento de detalle. En San Isidro las repisas planas y la eliminación de cajas en los laterales de cada aula reducen el coste. Las superficies se comparten por bloque. No se midió un itinerario completo en SMS2 o Merval.
