# Cuándo sustituir una hipótesis residencial

La regresión de Nantes se corrige en los mismos cinco frentes, con MAE 49,78 → 53,13 → **42,44**. En ese grupo la regla final mantiene cuatro hipótesis de partida y cambia una. En los 19 frentes hay 13 con hipótesis fotográfica, pero solo dos actualizaciones. La cobertura de hipótesis conservadas no equivale a precisión de asociación.

| Versión | Hipótesis evaluada |
|---|---|
| v0 · 7c60439 | Estimación original, incluida su corrección amplia de brillo |
| v1 · f5c2b15 | Sustitución directa por la estimación más estricta, con pérdida de cobertura |
| v2 · 324013a | Conservar v0 salvo evidencia adicional de varias secuencias |

La capa residencial aprovecha la misma rejilla proyectada, imágenes, comprobación de obstrucciones y caché para ambos candidatos. Exige el consenso estricto de v1, al menos tres posiciones separadas, dos secuencias identificadas y alguna toma de apoyo adicional respecto de v0. Reprocesar las mismas imágenes o quitar imágenes no habilita un cambio. Se conserva la disposición de huecos de partida. La revisión no deduce ventanas, puertas, material ni porches adicionales de manchas oscuras. Se respetan el color explícito y el acabado de ladrillo. No se implementó otro motor de pose o fotometría.

En el JSON, `facade_match.decision` distingue `updated`, `prior_retained` y `fallback`. `colour_applied` indica si el tinte se aplicó realmente. Los campos `prior_support`, `candidate_support`, `candidate_sequences`, `candidate_score` y `reason` permiten auditar la decisión. Se conserva como estimación incluso cuando se actualiza. Una secuencia distinta no garantiza calibración ni independencia estadística.

## Evaluación emparejada

Las tres columnas de cada grupo siguen el orden v0 / v1 / v2. Se incluyen todos los frentes de los recortes, incluso abstenciones y casos sin tomas de control. Los CSV incluyen el identificador OSM y enlaces a las cámaras de Panoramax mediante las fichas de origen. Las filas sin error carecen de control útil. Cada casa pesa lo mismo, independientemente del número de vistas. Se mide el error absoluto medio por canal sRGB de 0 a 255 en el panel exportado, con el proyector de control fijo de v0. La medición puede incluir vértices compartidos o píxeles saturados.

| Recorte | Frentes con control / total | Muestras | Con hipótesis fotográfica | MAE de todos los evaluables | Cambios v2 frente a v0 |
|---|---:|---:|---:|---:|---:|
| [Nantes, Francia](north.csv) | 19/19 | 128 | 12 / 6 / 13 | 54,24 / 48,88 / 48,67 | 2 |
| [Lovaina, Bélgica](leuven.csv) | 9/21 | 17 | 8 / 5 / 8 | 31,64 / 50,71 / 31,64 | 0 |
| [Tours, Francia](tourso.csv) | 8/8 | 33 | 0 / 0 / 0 | 41,28 / 41,28 / 41,28 | 0 |
| [Lyon, Francia](lyon.csv) | 5/7 | 11 | 2 / 1 / 2 | 92,20 / 89,73 / 92,20 | 0 |

En Lovaina los cinco comunes dan 33,75 / 44,42 / 33,75. En Lyon el único común da 54,78 / 42,44 / 54,78. Allí v2 empeora respecto de v1 y la cámara de entrada elegida apunta a la calzada. En Tours faltan apoyos coincidentes. En Nantes los doce originales dan 57,07 / 53,78 / 53,43.

Las ubicaciones se seleccionaron por disponibilidad de huellas y cámaras antes de evaluar los píxeles. Se reservó una colección completa en cada escena y se verificó la igualdad de cámaras de entrada, origen, frentes e identificadores entre las versiones. Nantes era diagnóstico. En la iteración intermedia `1e3d304`, Lovaina dio 32,02 al modificar una casa usando las mismas tomas. Se añadió el requisito de evidencia adicional tras revisar ese caso. Por esto Lovaina también cuenta como desarrollo. Lyon se procesó después de fijar esa decisión, sin ajustes posteriores. No se demostró mejora independiente fuera del conjunto de desarrollo.

## Asociación visual

[Evaluación manual](revision.csv) de todos los frentes con control y algún soporte en al menos una versión. Para evitar elegir la imagen más favorable se compara la toma de apoyo más perpendicular de cada versión con la toma reservada más perpendicular. Se centró la vista según el rumbo al punto medio del paño, marcando los dos extremos proyectados. C indica que ambas vistas parecen corresponder al mismo frente, D indica desacuerdo e I es inconcluyente. El guion indica ausencia de apoyo. Son juicios visuales de un revisor, sin poses topográficas de referencia ni confirmación catastral.

| Versión | Coinciden | Discrepan | Inconcluyentes | Total revisado |
|---|---:|---:|---:|---:|
| v0 | 7 | 9 | 5 | 21 |
| v1 | 4 | 7 | 1 | 12 |
| v2 | 8 | 9 | 5 | 22 |

En el conjunto fijo de once frentes con apoyo y control en las tres versiones hubo tres coincidencias, siete desacuerdos y una indeterminada en cada versión. Las dos actualizaciones de v2 parecieron coincidir, pero varios pares heredados apuntan a vecinos. La reducción del MAE no valida la asociación. Para decidirla con más fiabilidad hacen falta poses refinadas y máscaras de superficie del motor común, en particular en hileras de casas estrechas.

## Comparación visual del GLB

[Casa 85532587](https://www.openstreetmap.org/way/85532587) en Nantes, [control real](https://api.panoramax.xyz/api/collections/0d92d648-4a3c-43f1-8cd4-720e4997ddf6/items/cd7b8d78-0205-45c5-b285-b4f4ddc540bf). Cámara a 2,2 m, rumbo 289,85°. El frente se aclara, pero conserva la distribución estimada y no recupera las cocheras reales.

| Nantes v0 | Nantes v2 |
|---|---|
| ![Original](nantes-0.jpg) | ![Actualización](nantes-2.jpg) |

[Casa 98524882](https://www.openstreetmap.org/way/98524882) de Lovaina, rumbo 213,76°. La reponderación de las mismas cámaras no basta para cambiar el color. El control tiene un poste delante. Persiste la falta de detalle del ladrillo y el alineamiento es incierto.

| Lovaina v1 | Lovaina v2 |
|---|---|
| ![Hipótesis estricta](lovaina-1.jpg) | ![Hipótesis conservada](lovaina-2.jpg) |

Los renders tienen el mismo encuadre dentro de cada pareja. No se redistribuyen fotografías. Fuentes © colaboradores de OpenStreetMap (ODbL), Panoramax según ficha de cada cámara, World Imagery y Mapzen Terrain Tiles.

## Reproducción

Seguir el [protocolo de descarga y generación](../vistas/README.md) con un directorio exclusivo por escena y la misma caché para las tres revisiones. Los centros y archivos siguen el orden de la tabla. Se usaron `47.231 -1.569 north`, `50.8677 4.699 leuven`, `47.38 .679 tourso`, `45.750808 4.881159 lyon`. Radio 70 m. Guardar las salidas de la CLI en tres subdirectorios del directorio con la caché. Las fuentes vivas pueden cambiar. Con `old` apuntando al checkout de 7c60439, ejecutar desde la rama final.

```bash
PYTHONPATH="$old" python examples/casas_retention.py "$root"/{before,old,final}/leuven.json > leuven.csv
python -m pytest -q tests/test_casas*.py
```

Para renderizar usar `examples/casas_barrio_render.py` con nombres `control.glb` para el segundo encuadre de Nantes y `leuven.glb` para Lovaina. Se probaron los cuatro GLB en Godot 4.7.2 sin interfaz. Nantes conserva 128 390 triángulos y Lovaina 129 753 frente a v0. La selección de regresión dio 69 aprobadas y una omitida. No se repitieron las pruebas completas, las teselas LOD ni la medición de rendimiento en SMS2/Merval en este ciclo.
