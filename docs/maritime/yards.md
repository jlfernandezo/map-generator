# Patios de contenedores a nivel del tren

[Contraste posterior con ortofotos PNOA y capturas en Barcelona y Valencia](ortho.md)

Comparación con `c1b1845`, misma cámara antes (izquierda) y después (derecha). Primera fila aérea y segunda desde un eje ferroviario del recorte, a unos 3,2 m del suelo. Capturas de Godot 4.5.1 Forward+ con sombras, Vulkan por software y 1200 × 800 píxeles.

## Valparaíso

![Patio de Valparaíso, antes y después](valparaiso-yard.jpg)

## Barcelona, terminal BEST

![Patio de la terminal BEST, antes y después](best-yard.jpg)

## Qué se midió

Se usaron polígonos y vías de [© colaboradores de OpenStreetMap, ODbL](https://www.openstreetmap.org/copyright) y relieve [Mapzen Terrain Tiles](https://registry.opendata.aws/terrain-tiles/). [Valparaíso](https://www.openstreetmap.org/relation/14349711) está identificado como man_made=container_terminal. [BEST](https://www.openstreetmap.org/way/385316853) tiene cargo=container e industrial=port. El control en [Marina Vela](https://www.openstreetmap.org/way/1552128916) dio cero cajas. Los tres casos se ejecutaron sin ortofoto, con geometría real de la API OSM adaptada a la caché tras el rechazo de Overpass. La pintura, las cantidades, alturas y posiciones son **estimaciones**, sin inventario de operadores. El ensayo de detección por imagen usa muestras de prueba.

| Medida dentro del recorte | Valparaíso | BEST |
|---|---:|---:|
| Terminal OSM, m² | 132 947,95 | 660 934,52 |
| Superficie útil antes de pasillos y selección por pendiente, m² | 69 883,88 | 576 830,70 |
| Unión de techos proyectados del GLB, m² | 7 446,67 | 41 228,30 |
| Ocupación sobre superficie útil | 10,66 % | 7,15 % |
| Huella fuera del terminal, m² | 0 | 0 |
| Mínimo al eje ferroviario / mar, m | 8,49 / 43,33 | 5,54 / 40,47 |
| Bahías ocupadas | 251 | 1 390 |
| Cajas de 20 / 40 pies | 392 / 478 | 2 418 / 2 382 |
| De las de 40, high cube | 163 | 835 |
| Triángulos de cajas | 8 700 | 48 000 |
| Triángulos del GLB completo | 729 887 → 743 803 | 256 216 → 313 438 |
| Draw calls por cuadro aéreo, incluidos pases de sombras | 1 587 → 1 608 | 298 → 323 |

Las dimensiones se obtienen en el plano local en metros. La ocupación usa la unión de las huellas de las pilas, contando una sola vez las alturas superpuestas. El control de calidad urbano mantuvo sus incidencias previas en Valparaíso (5 errores y 77 avisos) y ninguna en BEST.

## Reglas y límites

* La huella completa de una bahía debe caber en una única terminal y en el recorte. El borde interior reserva 5 m, el frente de agua 35 m y los obstáculos terrestres 2 m adicionales. Se excluyen muelles, rompeolas, edificios, vías y polígonos de otros usos portuarios. Se descartan desniveles superiores a 42 cm entre esquinas y centro.
* Si se obtiene una imagen se conservan las detecciones por color y agrupación del proyecto. Una imagen disponible sin detecciones deja el patio vacío. Sin imagen, la orientación sigue el rectángulo envolvente de área mínima. Los bloques son de seis por seis bahías con paso de 12,8 × 2,8 m, calles transversales de 14 m y carriles de 12 m para equipos. Las marcas amarillas siguen los bordes de los bloques estimados en alta y ultra. Los pórticos de patio requieren espacio para sus dos apoyos.
* Una bahía recibe un contenedor de 12,192 m o dos de 6,058 m por nivel. El ancho es 2,438 m. Se apilan de uno a cuatro niveles de 2,591 o 2,896 m. Se comparte un atlas PBR con acero corrugado, puertas, piezas de esquina, pintura limpia o desgastada y tintes por vértice. No se añaden marcas comerciales.
* En las reglas harbour, yard_density (0,73) controla la probabilidad de seleccionar un bloque, no el porcentaje final ocupado. max_containers (6 000) limita bahías y yard_triangles (48 000) limita la malla de cajas a diez triángulos por unidad. BEST alcanzó el límite. El orden dispersa los bloques por el recinto. El JSON stats.container_yard declara la fuente, inventory=false y si hubo recorte por presupuesto.
* Las cajas se agrupan en una superficie de PortEquipment. Los cierres de puertas próximos a las vías reutilizan un prototipo de 80 triángulos, hasta 48 instancias. El complemento de Godot aplica el alcance de 100 m. La importación GLB directa de estas capturas conserva los cierres. Con --instancing --tiles 512 se comprobó EXT_mesh_gpu_instancing en los cierres y la omisión de YardLocks y PortEquipment en las cuatro baldosas lejanas. Los muelles siguen fijos.

## Cómo repetir

Usar una carpeta por revisión y la misma caché de datos. Para obtener datos en vivo se omite --offline. La respuesta y las imágenes disponibles pueden variar. Para forzar el ensayo sin ortofoto se necesita una caché que solo contenga geometría y relieve.

```bash
for site in "valparaiso -33.029 -71.628 550" "best 41.3096 2.1457 500" "marina 41.3654 2.1874 300"; do
  read -r name lat lon radius <<< "$site"
  mapgen generate "$lat" "$lon" -r "$radius" --visual high --ground catalog \
    --no-download-textures --no-photos --no-ml-buildings --no-landmarks \
    --no-clouds --no-haze --cache-dir .mapgen-cache --offline -o "$name.glb"
  python examples/maritime/audit.py "$name.glb" .mapgen-cache --yard
  if test "$name" != marina; then
    godot --path examples/maritime --rendering-method forward_plus --script render.gd -- "$PWD/$name.glb" "$name" yard
  fi
done
```
