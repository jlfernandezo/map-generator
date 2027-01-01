# Casas en cuatro recortes nuevos

**19 volúmenes nuevos en 193 edificios de escena.** De los 60 pares que admitió el motor geométrico, el filtro aceptó 19 y se abstuvo en 41. Sumando los dos [controles anteriores](../registro/README.md) se pasa de 7 a 26 casas por ampliación de la muestra. En los mismos dos recortes históricos se mantienen las 7. La integración sigue siendo optativa en una copia de #41 en `454b2f0`.

| Zona y auditoría por par | Edificios | Pares #41 | Aceptados | Cobertura de escena | Triángulos antes → después | Superficies Godot |
|---|---:|---:|---:|---:|---:|---:|
| [Zúrich este](ch-zurich.csv) | 50 | 25 | 12 | 24 % | 39 708 → 32 105 | 84 → 82 |
| [Delft oeste](nl-delft.csv) | 59 | 27 | 6 | 10,2 % | 94 469 → 93 424 | 122 → 127 |
| [Augsburgo](de-augsburg.csv) | 63 | 6 | 0 | 0 % | 131 857 → 131 857 | 154 → 154 |
| [Múnich](mu-munich.csv) | 21 | 2 | 1 | 4,8 % | 30 375 → 30 193 | 86 → 89 |
| [Zúrich centro](old-zurich.csv) | 32 | 16 | 3 | 9,4 % | 48 935 → 48 421 | 82 → 87 |
| [Delft centro](old-delft.csv) | 156 | 44 | 4 | 2,6 % | 66 068 → 65 658 | 81 → 84 |

## Qué se comprobó

[Reserva previa](reserva.md). Se retuvo Augsburgo con cero aciertos de cobertura y después se añadió Múnich antes de abrir sus datos. Los denominadores de escena incluyen otros usos y anexos. No hay censo independiente de todas las casas existentes que permita calcular sensibilidad residencial.

- En Zúrich este las 12 direcciones concordaron con calle y número OSM reservados. En Delft oeste coincidieron las 6 referencias BAG de OSM. La dirección de Múnich fue predictor y no se cuenta como control. En los recortes previos hay otras 6 concordancias y un caso sin número. Estas 24 concordancias de 26, cero discrepancias y dos sin control independiente del algoritmo son **comprobaciones de consistencia**. OSM y registros pueden tener origen común. No se demostró exactitud de identidad con un tercer levantamiento independiente.
- Entre los pares nuevos no se aceptó ninguno de los 6 usos no residenciales, 2 mixtos ni 13 desconocidos. En los previos siguen fuera los 13 no residenciales y los 36 mixtos. Estos ceros miden la aplicación de las reglas contra sus propios datos de entrada. La tasa poblacional de falsos positivos sigue sin estimar. No hubo casos mixtos con evidencia suficiente para medir una ganancia en esa categoría.
- En Zúrich este, frente al vuelo láser de 2024, el error absoluto medio de altura de las 12 viviendas pasó de **5,605 m a 1,883 m con LoD2 bruto y 0,824 m al recortar la base** con swissALTI3D 2020. Mejoraron las 12 frente al generador inicial. El error medio en planos de techo fue 0,416 m. Las áreas frente al campo reservado GWR pasaron de 2,275 a 1,907 m² de error medio. El área de registro puede compartir procedencia con la geometría. No se reservó un contorno catastral de origen independiente.
- En Delft oeste el error de altura frente a AHN pasó de 1,643 a 0,172 m en seis casas. El de área frente al polígono BAG pasó de 0,027 a 0,007 m². 3DBAG se basa en estas fuentes. **No son controles independientes.** En Múnich la huella del modelo tiene 100,22 m² frente a 124,36 m² de OSM, con IoU 0,8003, cerca del límite de #41. Sin altura ni huella de control independiente se conserva como caso de baja cobertura, sin afirmar mayor precisión.
- En Zúrich centro el error medio de las tres casas pasó de 3,949 m a 3,072 m y después a 0,475 m. En [78521310](https://www.openstreetmap.org/way/78521310) el láser marca 7,780 m. La altura pasó de 7,462 a 11,670 y luego a 8,884 m con terreno de 2019. **El problema se redujo, pero persiste**. El error de 1,104 m supera los 0,318 m iniciales. La corrección de terreno pertenece a #41. No se seleccionó el resultado por cercanía al láser.

## Vista de cabina

Blender, cámara de 24 mm a 1,7 m sobre un eje vial OSM, mismo punto y orientación en cada par. Son renders, sin fotos de referencia ni fotogrametría. Los archivos `*-view.json` conservan posiciones y objetivo. El suelo visible es plano. El terreno recorta el sólido antes de apoyarlo. Algunos setos aparecen negros, la cubierta usa el color genérico de #41 y la escena termina a 85 m del centro.

| CLI inicial | CLI con selección residencial y detalles |
|---|---|
| ![Zúrich este antes](ch-zurichbefore.jpg) | ![Zúrich este después](ch-zurichselected.jpg) |
| ![Delft oeste antes](nl-delftbefore.jpg) | ![Delft oeste después](nl-delftselected.jpg) |
| ![Múnich antes](mu-munichbefore.jpg) | ![Múnich después](mu-munichselected.jpg) |
| ![Augsburgo antes](de-augsburgbefore.jpg) | ![Augsburgo sin sustitución, GLB idéntico](de-augsburgselected.jpg) |
| ![Zúrich centro antes](old-zurichbefore.jpg) | ![Zúrich centro después](old-zurichselected.jpg) |

## Límites de selección y de detalle

El [selector](../../../mapgen/casas_registro.py) conserva la abstención de #41 para varios cuerpos sin resolución individual. Rechaza partes compartidas, unidades asociadas a varios edificios, bloques colectivos y más de dos unidades. La vía mixta exige uso residencial principal explícito, clase de una o dos viviendas, etiqueta OSM de casa, dirección y posición compatibles. El adaptador GWR exige categoría 1030 y clase 1110 o 1121 y el selector aplica el límite de unidades. No se añaden detalles residenciales a esos usos. En BAG se conserva la abstención para mezclas sin esa clasificación.

En AdV se cruza la referencia catastral externa con función residencial 31001_1000 y una dirección xAL única, cotejada con OSM. A falta de número de unidades también se exige etiqueta de casa individual o pareada. Un nodo de perímetro debe pertenecer a una sola vía de edificio. El hash de etiqueta sirve para detectar duplicados, sin carácter oficial. El identificador catastral y la relación de dirección se conservan en el archivo local. No se deriva una puerta a partir de un número de calle.

Los 19 nuevos tenían fachadas procedurales. Se calculó la separación vertical para los 19 a partir de pisos GWR o niveles OSM y geometría del techo. En los históricos fue posible para 2 de 7. No se midieron ventanas. Tampoco se encontró material de pared o techo explícito para las casas nuevas. Se mantiene el material estimado. De tres puntos de entrada GWR próximos al contorno en el centro de Zúrich se proyectaron dos sobre pared con soporte, sin medianera ni esquina ambigua. Cada puerta es un diseño estimado de ocho triángulos con el material existente. En los barrios nuevos ningún punto calificó. Las coordenadas internas de las unidades no se trasladan a un frente arbitrario.

## Reproducción

En una copia temporal de #41, con los extras citymodel, laspy, lazrs, manifold3d y Blender. El [puente](bridge.patch) solo se aplicó a una copia local del paquete. No se alteró la rama #41. El script agrupa pasos ejecutados por separado. Reutiliza el importador y el cálculo de terreno de #41.

```bash
src=/ruta/absoluta/checkout-pr28
git apply "$src/docs/casas/ampliacion/bridge.patch"
cp "$src"/mapgen/casas_{registro,accesos}.py mapgen/
export PYTHONPATH="$PWD:$PWD/examples/citymodel"
RENDER=1 python "$src/docs/casas/ampliacion/replay_houses.py" /tmp/muestra
```

El control previo de Delft utiliza los datos del [ensayo original](../registro/replay.sh). Los [hashes](sha256.txt) permiten detectar cambios en las publicaciones. Godot 4.5.1 headless cargó los 18 GLB de seis zonas (original, todos los sólidos y selección). Se verificaron los identificadores de salida y se ejecutaron 96 pruebas con una omitida en #28 y 16 pruebas de citymodel en #41. Las superficies no son una medición de llamadas de dibujo.

Fuentes adicionales a las [del ensayo anterior](../registro/README.md): Bayerische Vermessungsverwaltung, [LoD2 Bayern](https://geodaten.bayern.de/opengeodata/OpenDataDetail.html?pn=lod2), CC BY 4.0, y Federal Office of Topography swisstopo, [swissALTI3D](https://www.swisstopo.admin.ch/en/height-model-swissalti3d). Datos de [OpenStreetMap](https://www.openstreetmap.org/copyright) © colaboradores, ODbL. Geometría derivada de 3DBAG © 3D geoinformation research group and 3DGI, CC BY 4.0, y swissBUILDINGS3D 3.0. Las direcciones completas y fichas del registro se mantienen fuera del repositorio.
