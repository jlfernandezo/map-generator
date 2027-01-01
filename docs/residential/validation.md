# Validación automática sin reglas por edificio

[Motor](../../mapgen/residential_context.py) · [Prueba con datos ocultos](../../examples/residential_benchmark.py) · [Contraste fotográfico](../../examples/residential_photo_check.py) · [Prueba del CLI](../../examples/residential_unseen.py)

La entrada habitual `mapgen generate` no necesita un catálogo de edificios. El módulo utiliza las huellas y etiquetas de vivienda colectiva, edificios vecinos de altura conocida, nodos de acceso, ejes de los caminos y las fotos georreferenciadas que el motor común puede asociar mediante intersección de rayos. Los nombres y coordenadas de las zonas están únicamente en los ejemplos. El ID de OSM sirve para trazabilidad y para retirar el objeto de su propia prueba.

- **Altura**. Si faltan metros y existen niveles, se consultan viviendas colectivas completas, a menos de 500 m, con área entre ¼ y 4 veces la de la planta. Se excluyen solapamientos, partes, pisos incompatibles y razones altura/pisos inverosímiles. Se toman hasta 12 vecinos. Con menos de tres o desviación absoluta mediana superior a 0,28 m se mantiene la aproximación general. En los demás casos se combina la mediana local con el paso vertical base según tamaño y dispersión de la muestra.
- **Fachada**. Se busca un módulo en las salientes ortogonales repetidas del contorno, sin deducir balcones solo por su existencia. La integración de fotos reutiliza la lectura de color, ritmo vertical y proporción de ventanas de `mapgen.photos`. El número de vistas corresponde a imágenes distintas con muestras del edificio, no garantiza que todas miren al mismo frente. Las variantes sin evidencia visual son aproximaciones.
- **Accesos**. Se priorizan nodos OSM de entrada. Cuando faltan se acepta un sendero que termine a menos de cinco metros mirando a la fachada, con ancho suficiente para proyectar una puerta. Las galerías comerciales documentadas permiten también una conexión al paso paralelo. Las ubicaciones extrapoladas son de confianza baja. Los pasos que invaden otros edificios, vías de autos o estacionamientos no reciben la conexión de pavimento.
- **Informe**. El JSON de la escena incluye `stats.residential_evidence` para bloques completos elegibles. `reported` indica dato proporcionado en las etiquetas, incluidas correcciones locales si se suministraron. `medium` y `low` son categorías heurísticas, no probabilidades calibradas. `unknown` indica acceso sin resolver. Una medida de altura no eleva la confianza de una fachada. Las reglas por objeto y el muestreo de fotos recortadas de [las comparaciones](sites.md) son opcionales.

## Referencias reservadas

El ensayo recorre 3.005 polígonos de vivienda de tres o más niveles en diez zonas. En cada uno de los 80 casos con altura y niveles, se retira la altura del objeto y se excluyen del grupo de comparación todos los polígonos del mismo identificador. La referencia es la etiqueta de OSM, que puede provenir de una estimación. No constituye levantamiento topográfico. Los otros 2.925 polígonos no tienen altura contrastable en esta prueba.

| Zona | Alturas ocultas | Con ajuste local | Error absoluto medio anterior → nuevo (m) | Candidatos a acceso a ≤5 m / propuestos / edificios con puerta |
|---|---:|---:|---:|---:|
| Tokio | 27 | 12 | 7,818 → 6,685 | 1 / 2 / 3 |
| Nueva York | 32 | 15 | 11,200 → 10,677 | 0 / 0 / 2 |
| París | 9 | 5 | 4,267 → 3,940 | 0 / 3 / 39 |
| Toronto | 1 | 0 | 22,000 → 22,000 | 2 / 4 / 9 |
| Londres | 4 | 4 | 9,150 → 6,413 | 2 / 7 / 14 |
| Helsinki | 0 | 0 | — | 62 / 90 / 118 |
| Oslo | 2 | 0 | 4,800 → 4,800 | 5 / 6 / 9 |
| Lyon | 0 | 0 | — | 0 / 1 / 4 |
| Viena | 0 | 0 | — | 2 / 5 / 14 |
| Zúrich | 5 | 1 | 4,640 → 4,254 | 2 / 16 / 49 |
| **Total** | **80** | **37** | **8,74 → 7,95** | **76 / 134 / 261** |

Para comprobar el acceso se ocultan todos los nodos de puerta y se conserva la red de senderos. La métrica evalúa el candidato más próximo a cualquiera de las puertas registradas antes del filtrado de obstáculos del render. Una primera prueba en las siete primeras zonas dio 64 aciertos entre 187 candidatos. Motivó el filtro de orientación y distancia. Las tres últimas zonas se reservaron para comprobarlo una vez fijada la regla. De 67 edificios con entrada, el motor propuso 22 y acertó a cinco metros en solo 4. El rendimiento global depende mucho de Helsinki. **No se debe usar una puerta inferida para navegación exacta**. Solo seis plantas presentaron suficiente repetición para deducir un módulo de fachada y falta una medida independiente de ese ancho.

En París y Lyon se contrastaron dos grupos disjuntos de imágenes públicas de [Panoramax](https://panoramax.fr/), 60 imágenes por zona tras el espaciado de cámaras. En París hubo tres edificios con color disponible en ambos grupos y en Lyon 27. La mediana del error absoluto medio por canal RGB entre grupos fue 11,2 y 37,5 sobre 255 respectivamente. Así se mide repetibilidad del color estimado, no fidelidad de forma, identidad visual o calibración fotométrica. Las vistas pueden pertenecer a una misma secuencia y cambiar de fachada o iluminación. No se distribuyen fotos.

## Repetición

```bash
export PYTHONPATH=.
python examples/residential_benchmark.py /tmp/resval
python examples/residential_photo_check.py /tmp/resval paris lyon
python examples/residential_unseen.py /tmp/resval paris tokyo nyc
```

El XML de [OpenStreetMap](https://www.openstreetmap.org/copyright) se guarda por zona. Los datos, disponibilidad de red y resultados fotográficos pueden variar. El último script selecciona la vivienda colectiva de tres o más pisos más cercana al centro de cada recorte, prepara la respuesta OSM local para el transporte y ejecuta el CLI sin archivo de reglas. No requiere etiquetar edificios a mano.

## Tres escenas sin fichas, generadas con el CLI

Ninguno de estos tres recortes lleva reglas por vivienda. Se usó la captura de OSM de la API de mapa y el buscador de fotos de Panoramax. La cámara oblicua se calcula a partir de la mediana de las alturas. Cada imagen abarca varios usos, incluidos vecinos fuera del módulo. La validación es sobre datos disponibles y consistencia, no sobre el parecido de cada píxel con el lugar.

| Recorte | Bloques informados | Altura etiquetada | Fotos usadas en toda la escena | Viviendas con señal fotográfica | Triángulos / materiales / primitivas |
|---|---:|---:|---:|---:|---:|
| [París](https://www.openstreetmap.org/#map=18/48.844996/2.370683) | 21 | 1 | 23 | 18 | 313.904 / 80 / 336 |
| [Tokio](https://www.openstreetmap.org/#map=18/35.642522/139.801872) | 9 | 8 | 14 | 0 | 91.561 / 66 / 177 |
| [Nueva York](https://www.openstreetmap.org/#map=18/40.773405/-73.965986) | 16 | 16 | 0 | 0 | 203.805 / 61 / 266 |

En París se detectó ritmo vertical en seis viviendas. En Tokio hubo fotos para otros objetos y seis avisos de altura incompatible con niveles fuera de los nueve bloques informados. En Nueva York se asociaron dos puertas. Los tres recortes pequeños carecían de suficientes donantes para cambiar la altura estimada de los bloques sin metros. La forma urbana procede de OSM, pero las fachadas sin señal fotográfica siguen siendo genéricas. La ausencia de árboles mapeados en la escena de Tokio también es visible. Los tres GLB se cargaron mediante `GLTFDocument` en Godot headless. Para renderizar, ejecutar `blender -b -t 4 -P examples/residential_views.py -- /tmp/resval auto paris tokyo nyc`.

| París | Tokio | Nueva York |
|---|---|---|
| ![París, simulación sin fichas](auto-paris.jpg) | ![Tokio, simulación sin fichas](auto-tokyo.jpg) | ![Nueva York, simulación sin fichas](auto-nyc.jpg) |
