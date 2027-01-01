# Altura y posición de cada cuerpo

Ensayo histórico de b441762. Ver [revisión de siluetas y abstención por conflicto de fuentes](silhouettes.md) para la validación posterior y el contrato vigente de #41.

[Lecturas, áreas, cotas, errores por banda y volúmenes](bands.json) · [Ensayo anterior](roofs.md)

## One Rockefeller Plaza

Las mismas 82 celdas reservadas del cuerpo etiquetado con 29 m tienen un error medio absoluto de **4,10 m** frente a **26,31 m** en 315cc35 y 33,13 m sin ajuste. La cota de terraza de 36,01 m se conserva. Los retornos de 116 y 129 m son contiguos a la torre. Tres tramos se desplazan hacia el basamento entre 1,76 y 2,00 m. Otra división interna de los pisos altos se desplaza 1,48 m. Se mantiene la huella exterior. La posición ajustada es una estimación que puede absorber errores de registro del escaneo.

![Mismas muestras de validación en planta, con el límite OSM y el ajustado](plaza_boundary.svg)

Recorte sur en planta. Fondo beige para zócalo y azul para torre. Puntos reservados del [LiDAR de USGS](https://s3-us-west-2.amazonaws.com/usgs-lidar-public/NY_NewYorkCity/ept.json) en marrón bajo 55 m, azul oscuro sobre 100 m y amarillo en el intervalo intermedio. La evaluación conserva incluso las celdas mixtas y las agrupa según la banda OSM original. En las 779 celdas el MAE pasa de 5,19 a 2,45 m y la IoU de columnas de 0,953 a 0,978 respecto al ajuste anterior. El sólido pasa de 167791 a 173026 m³. El error de la terraza de 25 m sigue en 6,46 m.

![Mismas cámaras, izquierda 315cc35 y derecha ajuste por parte](plaza.bands.jpg)

## Reglas y procedencia

* El contrato de [muestras locales de azotea](roofs.md) sigue siendo opcional. Cada lectura se obtiene de la superficie expuesta de una parte, descontando los cuerpos superiores. Dos partes con igual altura nominal pueden tener cotas distintas. La malla mantiene los ejes UV comunes y los materiales de las piezas.
* Se informa el ID y la cota previa en `part_heights`. Se distingue el cálculo por niveles, la estimación declarada, la fuente medida declarada y los metros sin procedencia conocida. Se consideran `source:height` y `height:source`. Un contorno con altura medida queda protegido. Las partes medidas conservan su altura. Los levantamientos deben tener procedencia distinta de OSM, que debe comprobar quien los facilita. La etiqueta de fuente por sí sola no demuestra independencia.
* Con alturas deducidas exclusivamente de niveles y sin máximo explícito se pueden conservar partes inciertas mientras se ajustan otras. Son necesarias dos lecturas aceptables. El límite de cambio por cuerpo es el mayor entre 2 m y 25 %, con margen hasta 6 m para un nivel inferido. Cuando falta respaldo de la cima se declara `mixed_estimate`. Un plano inferior indicado por nivel puede seguir a su apoyo si ambas partes están medidas por el levantamiento, la inferior cubre la superior y las cotas originales coinciden. Un `min_height` explícito queda fijo.
* Solo se desplaza una arista recta compartida de al menos 6 m entre cuerpos apoyados en el suelo, con al menos 8 m de salto. Se necesitan cinco lecturas de la cota alta extendidas por el 45 % de la longitud, tres de la baja y una transición acotada entre ambas. La franja debe tener al menos 70 % de respaldo alto. El límite es 2,5 m y se conserva al menos el 60 % de la planta inferior. Se resta de una pieza lo añadido a la otra. Se excluyen cruces con terceras piezas. Los índices de `boundary_estimates` corresponden al orden de `part_heights`.

## Control por edificio

Se reservaron cinco edificios completos para ejecutar las reglas finales sin ajustarlas a sus resultados. En Seattle la primera pasada disponible por PointSourceId determina el datum local con retornos de suelo a 6 m de la planta y aporta las muestras de cubierta. Otras pasadas validan los techos. En Manhattan hay una pasada dominante y se reservan bloques alternos de 6 × 6 m. Las referencias de un levantamiento pueden compartir errores sistemáticos. El contraste separa edificios, pero no constituye un ensayo ciego de ciudades.

| Edificio reservado | MAE en m, OSM → ajuste | IoU de columnas | Resultado |
|---|---:|---:|---|
| [M Street, Seattle](https://www.openstreetmap.org/way/236754266) | 4,56 → 4,56 | 0,902 → 0,902 | Conserva OSM |
| [800 Columbia, Seattle](https://www.openstreetmap.org/way/1034704532) | 55,28 → 55,28 | 0,209 → 0,209 | Conflicto sin resolver |
| [Interchem](https://www.openstreetmap.org/way/42496352) | 7,29 → 6,86 | 0,946 → 0,949 | Parcial |
| [Salesforce Tower](https://www.openstreetmap.org/way/86216914) | 9,73 → 9,73 | 0,948 → 0,948 | Conserva OSM |
| [World Apparel Center](https://www.openstreetmap.org/way/159837290) | 5,32 → 2,41 | 0,956 → 0,980 | Dos cuerpos bajos de 55 m pasan a 46,87 y 46,84 m |

Promedio por edificio de 16,44 a 15,77 m y de 0,792 a 0,798. Mejoran dos de cinco. En 800 Columbia el levantamiento difiere en 86 m de la banda de 103,63 m. Habría que verificar la fecha y la identidad del volumen antes de cambiarlo. La IoU de columnas suma los mínimos de altura sobre los máximos por celda observada. No mide las cavidades bajo cuerpos suspendidos.

![World Apparel Center desde dos ángulos](apparel.bands.jpg)
![Interchem desde dos ángulos](interchem.bands.jpg)

## Desarrollo y diagnóstico

[Seattle USGS King County](https://s3-us-west-2.amazonaws.com/usgs-lidar-public/WA_KingCo_1_2021/ept.json) permite separar pasadas también en los ejemplos de desarrollo. John Alden baja de 2,41 a 1,40 m de MAE. En Park Place el plano de apoyo del remate pasa de 67,2 a 81,37 m y la cota alta de 70,4 a 86,67 m. El cuerpo inferior de un nivel sigue en 3,2 m estimados y su error es 11,6 m. El MAE global baja de 14,53 a 2,14 m. Arctic Building, Dexter Horton y Cyrene conservan OSM con errores de 9,11, 7,99 y 3,50 m.

![Park Place con remate y zócalo independientes](park.bands.jpg)
![John Alden](alden.bands.jpg)

En Berlín se conserva el [contraste de perfil municipal](berlin_bands.svg). La IoU de volumen sube de 0,951 a 0,956, con 142491 m³ frente a 146938 m³ municipales. El MAE baja de 0,88 a 0,60 m. El ajuste y la validación usan celdas distintas de la misma fuente.

![Kollhoff-Tower](berlin.bands.jpg)

## Ejecución

Godot 4.5.1 Forward+ sobre Vulkan llvmpipe, dos cámaras ortográficas fijas por escena, 680 × 680. A la izquierda, 315cc35 para Berlín y One Rockefeller Plaza, OSM sin muestras para el resto. A la derecha, ajuste activo. Los dibujos incluyen el suelo y el edificio completo. No se midió rendimiento en hardware dedicado, SMS2 ni Merval.

| Caso | Triángulos | Superficies | Llamadas antes y después |
|---|---:|---:|---:|
| One Rockefeller Plaza | 3429 → 3584 | 6 | 8 |
| Berlín | 5705 → 5963 | 8 | 10 |
| Park Place | 3511 → 3511 | 5 | 7 |
| John Alden | 3464 → 3492 | 5 | 7 |
| World Apparel Center | 3959 → 3981 | 5 | 7 |
| Interchem | 4127 → 4163 | 5 | 7 |
| Lyon | 4878 → 4878 | 13 | 16 |

El GLB de Lyon coincide byte a byte con 315cc35. En un worktree temporal de #41 (454b2f0), al colocar la rama de sólidos importados antes de la de bandas, [el ensayo de la CLI](check_lod2.py) mantiene una única construcción y cotas de 0, 3 y 6 m. La prueba es sintética. El código del importador no se incorpora al PR.

### Repetición

Extractos de vías © [colaboradores de OpenStreetMap](https://www.openstreetmap.org/copyright), ODbL 1.0. Descargar /tmp/berlinref y preparar el proyecto Godot como en el [ensayo inicial](README.md). Instalar laspy, lazrs, pyproj y curl para los descargadores. Ejecutar desde la raíz con Bash.

```bash
export PYTHONPATH=.
cases=(alden arctic dexter cyrene park mstreet columbia interchem salesforce apparel)
files=()
for key in plaza "${cases[@]}"; do
  python examples/massing/download_lidar.py "/tmp/$key.npy" "$key"
  if [ "$key" != plaza ]; then files+=("/tmp/$key.npy"); fi
done
python examples/massing/validate_roofs.py /tmp/berlinref /tmp/plaza.npy /tmp/band "${files[@]}"
python - <<'PY'
from pathlib import Path
from examples.massing.export import export
for key in ('plaza','berlin','alden','park','interchem','apparel','swiss'):
    opts=['--rules',f'/tmp/band/{key}.rules.json'] if key!='swiss' else []
    export(key, Path('/tmp/newband'),opts)
PY
godot --path /tmp/gproject --rendering-method forward_plus --audio-driver Dummy --resolution 680x680 --script "$PWD/examples/massing/check.gd" -- /tmp/newband/*.glb
```
