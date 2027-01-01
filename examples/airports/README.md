# Aeropuertos civiles en Godot 4.5.1

[Revisión actual con siete modelos, controles de puestos y comparación Santiago–Tallin](FLEET.md).

[Revisión posterior con aviones, fotos y mediciones actualizadas de pistas](AIRCRAFT.md). Las medidas y capturas de esta página corresponden a la primera revisión.

Comparación con `c0a1646`, generada con `mapgen generate --visual high` y cargada mediante GLTFDocument. Cada par usa el mismo recorte OSM, cámara y luz. El fondo gris es el sustituto sin conexión. Se aisló la capa aeroportuaria sin ortofotos, relieve ni contexto urbano para medir el coste e identificar qué dibuja el generador.

| Lugar | Antes | Después |
|---|---|---|
| Santiago, Chile · SCEL | ![Espigón antes](SCEL-before.jpg) | ![Espigón y mangas](SCEL-after.jpg) |
| Shoreham, Reino Unido · EGKA | ![Pistas antes](EGKA-before.jpg) | ![Pistas de césped y asfalto](EGKA-after.jpg) |

| Muestra | Triángulos GLB antes → después | Draw calls antes → después | MB antes → después | Triángulos con relieve, cerca → lejos |
|---|---:|---:|---:|---:|
| SCEL | 265729 → 240124 | 61 → 55 | 8,60 → 10,21 | 329402 → 116496 |
| EGKA | 22681 → 22182 | 17 → 16 | 1,64 → 1,02 | 24602 → 15687 |

Draw calls del fotograma completo a 1440 × 900 con sombras, Compatibility, Mesa llvmpipe. No mide FPS en GPU. La última columna suma las 36 y 4 teselas respectivas de otra ejecución con relieve Terrarium, paso de 20 m y teselas de 1000 m. A distancia se mantienen pavimentos y volúmenes. Se omiten pintura, montantes, juntas, mangas y letreros. Como presupuesto de regresión para estas vistas, mantener los triángulos y llamadas por debajo de la base en plano. El test limita a 250 triángulos por manga en promedio en los extractos, incluidos letreros.

SCEL conserva 65 aristas de corredores y dibuja 65 mangas, 10 huellas de terminal, 23 hangares y dos torres etiquetadas. EGKA conserva una terminal, seis hangares y una torre sin inventar mangas. Se pasa de pintar 3 y 6 pistas a 2 y 1 respectivamente. Los tramos desplazados conservan superficie sin otra cabecera. EGKA tiene además tres ejes de césped. Se excluyen edificios y vehículos de la franja visual de pista. La franja es heurística y no representa una zona de seguridad certificada.

## Precisión y límites

Medidas de los ejes de OSM proyectados antes del recorte, sumando los tramos de umbral desplazado. Rumbo geográfico módulo 180°, desde el primer al último vértice del tramo central. Referencia independiente de [OurAirports, runways.csv](https://ourairports.com/data/) en dominio público, pies × 0,3048. La columna de diferencia es modelo menos referencia.

| Pista | Largo modelo / referencia (m) | Diferencia (m) | Ancho modelo / referencia (m) | Rumbo modelo / referencia |
|---|---:|---:|---:|---:|
| SCEL 17L/35R | 3759,8 / 3749,95 | +9,85 | 45 estimado / 54,86 | 177,42° / 178° |
| SCEL 17R/35L | 3814,0 / 3749,95 | +64,05 | 45 estimado / 45,11 | 177,44° / 177° |
| EGKA 02/20 | 1021,0 / 1036,32 | −15,32 | 18 / 17,98 | 21,56° / 22° |
| EGKA 13/31 | 512,6 / 408,13 | +104,47 | 18 / 17,98 | 124,91° / 125° |
| EGKA 06/24 | 541,2 / 798,88 | −257,68 | 25 / 24,99 | 63,03° / 64° |
| EGKA 02G/20G | 603,0 / sin registro | — | 23 / sin registro | 21,55° / sin registro |

Las fuentes discrepan especialmente en césped. El generador conserva los extremos cartografiados para mantener las conexiones. OurAirports sirve exclusivamente de contraste. Si faltan anchos se estiman según la longitud de pista o categoría de calle. Las alturas ausentes usan el estimador del proyecto. Vidrio, perfiles, paneles, puertas y soportes son inferencias visuales. Sin huella o eje no se crea el edificio o la manga. Las marcas son ilustrativas. No usar para navegación.

## Repetir

Los dos extractos JSON comprimidos contienen los elementos con etiqueta aeroway o de control aéreo procedentes de Overpass. Datos y geometría de las capturas © [colaboradores de OpenStreetMap](https://www.openstreetmap.org/copyright), extractos bajo ODbL 1.0. Los recortes están aislados de la caché del usuario. La opción de relieve descarga [Mapzen Terrain Tiles](https://registry.opendata.aws/terrain-tiles/).

Desde cada checkout, con dependencias instaladas y la ruta absoluta del script de esta rama, ejecutar lo siguiente. Usar directorios distintos para cada versión. El script de Godot sirve para los GLB planos y requiere una pantalla y un proyecto vacío.

```sh
PYTHONPATH=. python examples/airports/review.py /tmp/planes
PYTHONPATH=. python examples/airports/review.py /tmp/relieve --terrain
godot --path /tmp/proyecto --rendering-method gl_compatibility --resolution 1440x900 -s "$PWD/examples/airport_review.gd" -- /tmp/planes/SCEL.glb /tmp/planes/EGKA.glb
```

Además se probó el flujo en línea en Santiago con `python -m mapgen generate -33.3970 -70.7975 -r 160 -o /tmp/online.glb --no-photos --no-ml-buildings --no-download-textures --visual high --no-landmarks`. Se generaron nueve mangas con relieve de 4 m, 26 descargas y cero fallos de red.
