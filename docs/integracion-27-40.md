# Revisión local de los PR 27 a 40

Base explícita `origin/main` en `43e3549ce85a0d9a5262d2857d8ada340deada44`. Se aplicó cada punta por separado sobre esa base en un árbol de trabajo independiente. La columna de pruebas cuenta las pruebas específicas de cada combinación incluidas las reglas compartidas. Se repiten casos entre filas. También se comprobó compilación y entrada por `python -m mapgen --version`. La suite completa corresponde al candidato conjunto.

| PR | Punta | Pruebas aprobadas | Decisión | Evidencia y límites |
|---|---|---:|---|---|
| 27 Hospitales | e7dca21 | 24 | Dentro | El filtro del CHU de Nantes descarta el patrón contradictorio de 47 módulos. Solo Estrasburgo aplica un ritmo multivista a un muro en los 4 sitios. |
| 28 Casas | f5c2b15 | 22 | Fuera | Nantes, 19 filas. El error absoluto medio global baja de 54,245 a 48,883 mientras la cobertura cae de 12 a 6. En las 5 fachadas aceptadas en ambos casos aumenta de 49,778 a 53,134. |
| 29 Centros comerciales | aabbf9c | 24 | Dentro | Euralille excluye los cuerpos mixtos 245114961 y 292179887. Quedan cero observaciones. París tiene 21 y Burdeos 86. Se acepta la abstención y queda pendiente validar la apariencia de Lille. |
| 30 Tráfico | 2525d03 | 28 | Dentro | Seguimiento, prioridades y buses. Se mide con el mismo GLB en ambos controladores. Persisten solapamientos. |
| 31 Hitos y estadios | 0d29825 | 30 | Fuera | La auditoría de panoramas registra una rampa con cota errónea en Montpellier y una cubierta negra sin control en Saint-Martin. Falta aislar la causa contra la base. Se retiene el PR entero por precaución. |
| 32 Vivienda colectiva | 33ac011 | 33 | Dentro | 801 filas, 525 alturas externas, 7 OSM, 269 ausentes. 793 fachadas de respaldo y solo 8 parciales. La reducción de error de altura publicada de 10,34 a 2,00 m cubre 27 de 80 casos. |
| 33 Electricidad | d6c2630 | 14 | Dentro | Solo representación visual. Para omitir vanos y acometidas supuestos usar `overhead_lines.observed_only=true`. Los controles sin anotación de Valparaíso y Tokio quedaron sin vanos. |
| 34 Calles | b373c38 | 11 | Dentro | Transiciones de ancho, materiales y pintura. Persisten tres avisos de vereda tapada en Caluire. |
| 35 Bencineras | e0c9e15 | 29 | Dentro | Cinco controles ciegos sin nodos de surtidor dan cero predicciones. Con nodos se conservan 42, de ellos 34 bajo cubierta y 8 independientes. La cantidad inferida de fotos queda sin demostrar. |
| 36 Templos | 99b4f6f | 32 | Dentro | Siete vanos en 3 de 5 casos de desarrollo. En 18 planos de 7 inmuebles adicionales se abstiene. |
| 37 Equipamiento público | 444a68f | 29 | Dentro | MAE RGB en la misma extensión reservada de cada fachada. Germain 50,70 → 34,72, Saint-Sauveur 11,95 → 10,42 y Cavenne 65,97 → 53,23. Cobertura de fachada 64,3 %, 75,2 % y 69,1 %. |
| 38 Tiendas | 6968b57 | 19 | Dentro | 408 candidatos, 58 con acceso y 3 con cámaras elegibles. En Caluire se usa la entrada OSM del edificio 106631409. La fachada del ensayo sin fotos es aproximada. |
| 39 Oficinas | 926f3a0 | 25 | Dentro | Lyon, edificio 62339403. Solo 5 de 30 controles comparables y error de 1,27 ciclos según el informe. |
| 40 Flota | 22300a1 | 31 | Dentro | Modelos, detalle y selección de flota. La guía de buses locales no sustituye los modelos de los juegos. |

### Procedencia de las medidas

Revisión de evidencias ya registradas en cada punta, sin volver a descargar ni publicar fotos. Se recalcularon los dos subconjuntos de [Nantes](https://github.com/jlfernandezo/map-generator/blob/f5c2b154e78f319d2561f115bbcc48141cb5f218/docs/casas/auditoria/README.md), los recuentos de [vivienda](residential/survey.csv), [tiendas](../examples/supermarkets/sites/screen.csv) y [centros comerciales](mall-district/lille-evidence.json). Se consultaron los controles por inmueble de [hospitales](../examples/hospitals/campus/FUNNEL.md), [templos](../examples/temples/views/abstentions.json), [equipamiento](public_facades/mosaic), [oficinas](../examples/offices/sites/FR.report.json), [postes](red-electrica/calles/README.md) e [hitos](https://github.com/jlfernandezo/map-generator/blob/0d29825bddd2c61b1340fb9fd3be8771e95cd774/docs/landmark-forms/panoramas/README.md). Las cifras de fachadas describen cobertura y error local. No permiten deducir fidelidad de todo el volumen ni generalización a otros países.

### Resolución de conflictos

En 27, 32, 36, 37 y 39 coincidían ramas de selección en `scene.py`. Se preservó la prioridad de los perfiles existentes sobre el acabado de respaldo. En 30 se conservaron los peatones y los cruces de la base junto con el cálculo nuevo de distancia y el origen de carril. Al combinar los PR se unificaron la consulta OSM, la clave anterior para caché sin conexión, los observadores de superficies y la proyección panorámica en el código existente. Se comparte la URL SD y el cálculo de píxeles, con muestreo específico para cada aplicación. La rama independiente de fotografía queda intacta.

### Corredor fijo y controles independientes

Caluire-et-Cuire, Francia, 280 × 280 m. [Extracto](../examples/supermarkets/sites/caluire.json.gz) de © colaboradores de [OpenStreetMap](https://www.openstreetmap.org/copyright), ODbL. SHA-256 del gzip `597167112090ebb35ca12a8e5eefb03c5ec040309c1f7ae94c421ebcb6c51cc0`. Se cargó el mismo JSON descomprimido en las claves de consulta de ambas versiones, en cachés aisladas. Regla adicional `{"shop_signs":{"logos":false}}`. Semilla de generación predeterminada 1.

```sh
python -m mapgen generate 45.792202 4.8615166 -r 140 -o site.glb --cache-dir cache \
  --offline --no-photos --no-ml-buildings --no-download-textures --flat \
  --texture-size 256 --resolution 2 --visual high --instancing --rules settings.json \
  --traffic --parked-cars --pedestrians --date 2026-06-15
python -m mapgen check site.glb
```

1. **Generación directa**. 49 edificios, 107 vías, 882 m ferroviarios, 8 puentes y 26 vehículos en circulación. Cero errores en los GLB. Los tres avisos por veredas tapadas (9, 9 y 8 m²) aparecen en ambos. El filtro de estacionamientos deja 10 de 14. La mezcla de flota cambia, por lo que esta generación se evalúa por separado. Hay tres vanos de calle inferidos y cero conductores cartografiados en la muestra. Ninguna validación de ingeniería eléctrica.
2. **Superficies**. Se proyectaron los centroides de calzada y demarcación sobre los triángulos del terreno. Ninguno de los 4.623 iniciales ni de los 4.775 finales queda bajo el terreno. Cota mínima relativa de 5 cm para calzada y 7 cm para pintura. Se conservaron las alturas de 238 de 238 muestras de calzada dentro de la proyección de los tableros, con tolerancia de 1 cm. Hay que incluir adoquines y losas en la comparación. Los triángulos de riel y tablero son idénticos, con 275 centroides de riel dentro de la proyección de puentes. En la [calzada 34255608](https://www.openstreetmap.org/way/34255608), 223 muestras cada 10 cm a nivel de suelo, 79 bajo el puente y separación vertical mínima de 4,61 m al tablero en ambas escenas. Las intersecciones generales incluyen rampas y superficies del mismo paso. Este control local no certifica gálibos de la red. El ensayo sintético ferroviario exige 8 m sobre un riel a 0,30 m y elimina el vano imposible a 11 m.
3. **Capturas**. Solo en el arnés externo se reprodujeron las filas de tráfico de la base, su selección de autos estacionados y las plazas originales. Se usaron los importadores de instancias de cada versión en Godot 4.7.2, OpenGL de software llvmpipe, 960 × 540, mismo sol y luz ambiente, sin MSAA, instante inicial. Cámara aérea en (-96, 104, 78) hacia (0, 2, 0), FOV 57°. Cámara de calle en (-32,34 m, 1,8 m, 24,71 m) hacia (-16,7 m, 3,6 m, 11,2 m), FOV 52°. Es una comparación de los generadores sin fotografías. No se midió fidelidad visual contra la realidad de esa tienda.
4. **Tráfico**. Se ejecutó el mismo GLB y grafo de la base con cada controlador, 1.200 pasos de 50 ms por semilla, variando solo velocidades iniciales. Se comparan muestras de solapamiento de cajas orientadas, no choques físicos. Se conservaron tres enlaces por vehículo. Los scripts de Godot de flujo, giros, cruces, corredor, acceso, comportamiento e incorporación informaron cero fallos.

| Control fijo | Base | Candidato |
|---|---:|---:|
| Triángulos almacenados en GLB, sin multiplicar instancias | 240.752 | 242.910 |
| Llamadas de dibujo desde el aire | 383 | 383 |
| Primitivas por cuadro desde el aire | 229.216 | 233.941 |
| Llamadas de dibujo desde la calle | 176 | 174 |
| Primitivas por cuadro desde la calle | 193.755 | 197.550 |
| Semilla 0, muestras superpuestas / pares distintos | 793 / 13 | 580 / 14 |
| Semilla 17, muestras superpuestas / pares distintos | 779 / 13 | 513 / 11 |
| Semilla 73, muestras superpuestas / pares distintos | 791 / 13 | 588 / 14 |

Se comprobó la igualdad de listas de tráfico, plazas, modelos e instancias estacionadas. El coste geométrico almacenado aumentó un 0,90 %. Los contadores de cuadro incluyen instancias visibles. El tráfico activo medio varió de 26 a 24,0–24,2 vehículos. Los solapamientos suman 2.363 → 1.681, con 1.581 → 1.137 que involucran autos estacionados. El número de pares distintos subió en dos semillas. En la generación directa del candidato, sin fijar los vehículos y con cuatro plazas menos, se registraron 264 muestras en la semilla 0. Ese dato no se usa para atribuir al controlador todo el cambio.

Se generaron además cinco entornos de bencineras mediante la entrada de línea de comandos con los extractos de `examples/forecourts/context`. UK conservó los seis nodos cartografiados. SCL, LON, RIO y ENI se abstuvieron sin nodos. Se ejecutó por separado el ensayo con y sin puntos en los cinco extractos de `holdout`.

### Tiempo y pruebas

Tras terminar la suite local, con el ensayo externo de Valparaíso aún en curso, se volvió a medir el controlador en Godot sin ventana. Medianas por paso en microsegundos para las semillas 0, 17 y 73, respectivamente, 496 → 656, 502 → 655 y 478 → 698. Percentiles 95 de 723 → 978, 674 → 962 y 609 → 921. La mediana de las tres medianas aumentó 0,160 ms (32 %). Se acepta para revisión por la reducción de solapamientos y porque en este ensayo el P95 queda bajo 1 ms por paso simulado de 50 ms. El resultado depende de la carga y el hardware. Con CPU compartida y afinidad fija un P95 llegó a 4,19 ms. No se verificaron FPS en GPU dedicada, SMS2 ni Merval.

La ejecución local con `python -m pytest -n 4 -q -rs --tb=short` terminó en 18 min 4 s con 1.057 aprobadas, 21 de red omitidas y 5 advertencias. Pasaron aparte las cuatro pruebas de `tests/test_integrated_observations.py` añadidas durante la ejecución. Se comprobaron la costura y orientación de panoramas, la convención de muestreo entre módulos, el primer cuerpo visible y la clave de consulta de la base. Compilación de `mapgen`, `tests` y `examples` correcta.

Con `MAPGEN_WORLD=1` pasaron el control del comparador y Santiago Plaza de Armas. Su GLB de 149 edificios y 108 vías cargó en Godot con 388 nodos MeshInstance3D y dio cero errores y cuatro avisos por veredas tapadas en `mapgen check`. El primer ensayo en línea alcanzó el límite de 240 s durante Valparaíso mixto.

Valparaíso mixto pasó por separado en 229,85 s con la caché descargada. Godot 4.7.2 cargó el GLB. Quedan 18 ubicaciones de red sin ejecutar. El control de estadísticas de Valparaíso por sí solo no detectó los problemas geométricos. Por ello se generó también la base con las plantillas de consulta del candidato para leer los mismos datos en caché, sin conexión. En ambos casos hubo 621 edificios, 164 vías y 86 vehículos en circulación. Los estacionados pasaron de 142 a 139 y los triángulos reportados por el generador de 1.443.087 a 1.467.459.

**Valparaíso sigue con errores.** Al comprobar los GLB con `mapgen check`, las 15 líneas de error coincidieron exactamente, incluidas coordenadas y magnitudes. Diez obstrucciones de calzada por edificios, una señal flotante y cuatro vehículos en edificios. Hubo 79 avisos en cada modelo. Son incidencias reproducidas en la base con los mismos datos. La integración no las corrige. El candidato se conserva para revisión, sin afirmar que la escena sea apta para circulación.
