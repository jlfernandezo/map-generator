# ¿La cámara apunta a esta vivienda?

**La propuesta queda solo como diagnóstico.** Recupera una coincidencia en los once casos históricos. En los cinco recortes nuevos pierde dos aciertos y dos discrepancias. Los ocho GLB de la CLI son idénticos byte a byte a los de `5729a09`. El color, los vanos y cualquier hipótesis anterior siguen siendo estimaciones. Nada de esta revisión acredita una medición fotográfica.

![Huella y posición de las cámaras para tres decisiones](camaras.png)

Las líneas unen la cámara declarada con la pared objetivo. No miden hacia dónde apuntaba realmente el sensor. En [85530470](https://www.openstreetmap.org/way/85530470) cambia la toma y vuelve a verse la misma casa que en el control. En [98524887](https://www.openstreetmap.org/way/98524887) se sigue confundiendo un vecino. En [84692779](https://www.openstreetmap.org/way/84692779) se pierde un acierto. Las fichas de las panorámicas se enlazan en los CSV por inmueble. Los renders previos de estos sectores históricos se conservan en [auditoría](../auditoria/README.md) y [retención](../retencion/README.md).

## Resultados

Se contaron los frentes completos que generó la CLI. El control es otra secuencia de Panoramax reservada antes de generar. Cada par se calificó por coincidencia de paño, comparando ejes, portales, ventanas, medianeras, tejados y edificios contiguos. C indica coincidencia aparente, D una asociación falsa aparente e I una identidad indeterminada. El signo `-` indica que falta una de las dos tomas. La columna de cobertura cuenta las propuestas aunque falte el control, mientras que las ternas C/D/I solo incluyen pares revisables.

| Recorte y datos por inmueble | Frentes | Con control | Cobertura anterior → propuesta | C/D/I anterior → propuesta |
|---|---:|---:|---:|---|
| [Nantes histórico](north.csv) | 5 | 5 | 5 → 5 | 3/2/0 → 4/1/0 |
| [Lovaina histórico](leuven.csv) | 5 | 5 | 5 → 1 | 0/4/1 → 0/1/0 |
| [Lyon histórico](lyon.csv) | 1 | 1 | 1 → 0 | 0/1/0 → 0/0/0 |
| **Once previos** | **11** | **11** | **11 → 6** | **3/7/1 → 4/2/0** |
| [Lovaina oeste](lv1.csv) | 59 | 22 | 16 → 14 | 1/3/2 → 1/3/1 |
| [Lovaina este](lv7.csv) | 64 | 20 | 9 → 8 | 1/7/1 → 1/6/1 |
| [Saint-Nazaire](sn1.csv) | 1 | 1 | 0 → 0 | 0/0/0 → 0/0/0 |
| [Nantes oeste](nw.csv) | 9 | 9 | 4 → 2 | 2/1/1 → 2/0/0 |
| [Nantes norte](nt.csv) | 8 | 8 | 5 → 3 | 4/1/0 → 2/1/0 |
| **Nuevos, Bélgica y Francia** | **141** | **60** | **34 → 27** | **8/12/4 → 6/10/2** |

- En los once previos se corrige una asociación, se pierden cuatro asociaciones falsas y una indeterminada. Quedan cinco sin asignación y dos falsos positivos.
- La cobertura nueva baja de 24,1 % a 19,1 %. De las 27 propuestas, nueve carecen de control. Entre las 18 comparables, los mismos inmuebles pasan de 5/10/3 a 6/10/2. Se resuelve una discrepancia y un caso incierto pasa a discrepancia. Las seis abstenciones adicionales dejan fuera tres aciertos, dos errores y un caso incierto.
- La fracción de falsos positivos entre los pares clasificables pasa de 12/20 a 10/16. No hay base para afirmar una mejora general. La comparación de dos fotos permite comprobar consistencia aparente, pero dos cámaras podrían coincidir en la misma casa equivocada. No existe una referencia topográfica de identidad.

## Qué se probó

Las reglas se fijaron en `5e5063c`. Se reutiliza la proyección existente. Se compara el rumbo con la trayectoria temporal local antes de reducir la densidad de cámaras. La trayectoria solo sirve para detectar riesgo, ya que se desconoce el montaje. Se comprueba distancia a la vía elegida por la huella, dirección transversal, margen hasta el vecino, oclusión por otras huellas y cobertura central. Se lanza una visual adicional al portal cuando existe una única entrada cartografiada. Una dirección de calle contradictoria impide proponer la asociación si ambos nombres existen. Se agrupan tomas dentro de 365 días, sin interpolar saltos de posición. El margen GPS de 1,5 m y los umbrales son supuestos de sensibilidad. No se estima una pose corregida.

La salida `houses[].facade_match.association` contiene `diagnostic_only=true`, `verified=false`, estado plausible o desconocido, calle, puerta cartografiada, toma propuesta, apoyos, margen y motivos de exclusión. El campo `estimate` del CSV es la decisión del motor de color conservado, independiente de esta propuesta. Los recortes de ensayo excluyen nombres y direcciones, por lo que la comprobación de nombres no se ejercitó con esos datos. Solo diez de las 141 casas nuevas tenían entrada cartografiada utilizable.

Los once inmuebles se fijaron por la [intersección anterior](../retencion/revision.csv). Ya se habían visto sus imágenes. La relectura se hizo sin mostrar versiones, identificadores ni decisiones, pero no es un ensayo ciego independiente. Se eligieron las nuevas zonas por cobertura potencial de cámaras y huellas, sin consultar los píxeles. No comparten identificadores de foto con las tres zonas históricas. Los cinco recortes se incluyeron completos. Se mezclaron y permutaron los lados de los pares, eliminando duplicados dentro de una casa. Un único revisor calificó 30 pares y luego 10 antes de consultar las respectivas claves. El control y la toma de partida son los del procedimiento previo. Tras ver el resultado, se aisló el diagnóstico del renderizado y se comprobó que los 40 pares seguían siendo idénticos.

## Reproducción

Usar la [preparación de caché y CLI](../vistas/README.md), radio 70, directorio por sitio y el mismo nombre para el GLB y el directorio. Centros en grados decimales.

| Sitio | Latitud | Longitud |
|---|---:|---:|
| north | 47.231 | -1.569 |
| leuven | 50.8677 | 4.699 |
| lyon | 45.750808 | 4.881159 |
| lv1 | 50.870898 | 4.699153 |
| lv7 | 50.87 | 4.70627 |
| sn1 | 47.278 | -2.215 |
| nw | 47.230192 | -1.578 |
| nt | 47.237 | -1.569 |

Generar con `5729a09` en la subcarpeta `final` para los históricos y `original` para los nuevos. Generar con esta revisión en `identity`. Para conservar el proyector de control original, apuntar `old` a un checkout de `7c60439` con dependencias instaladas.

```bash
PYTHONPATH="$old" python examples/casas_identidad.py /tmp/pares1 /tmp/{lv1,lv7,sn1} --historical /tmp/{north,leuven,lyon}
PYTHONPATH="$old" python examples/casas_identidad.py /tmp/pares2 /tmp/{nw,nt}
```

Clasificar los JPEG locales antes de abrir `key.csv`. Las marcas delimitan el ancho angular esperado. Los números de tarjeta se reinician en la segunda tanda. No publicar recortes. Referencias en Panoramax con autoría y licencia en cada ficha. Huellas y calles © colaboradores de OpenStreetMap, ODbL. Las colecciones y la caché en línea pueden cambiar.

Se importaron los ocho GLB con Godot 4.5.1 estable y `examples/casas_check.gd` sin interfaz. La selección de regresión dio 71 aprobadas y una omitida. No se repitió la suite completa ni se midieron FPS en SMS2/Merval.

**Siguiente prueba propuesta.** Usar puntos de entrada catastrales abiertos con clave de edificio y una pose externa con incertidumbre horizontal y angular, ambos con fecha y procedencia. Contrastar el orden de tres portales sucesivos sobre la misma acera y exigir que sus intervalos proyectados no se solapen. Validar en hileras estrechas con números de portal independientes y máscaras de vehículos. Esto requiere un contrato de pose y oclusiones en el motor común antes de habilitar reemplazos.
