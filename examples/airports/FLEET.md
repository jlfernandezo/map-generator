# Siete familias de aviones en Santiago y Tallin

Cada par mantiene la cámara a 1,7–1,8 m, la luz, el extracto y la semilla. El antes corresponde a `1ffd993`. La ocupación es **ilustrativa**. Ni los vuelos, ni la identidad de los operadores, ni la presencia de estos modelos en cada puesto se deducen de una foto.

| Vista | Antes | Después |
|---|---|---|
| Santiago · fuselaje ancho | ![](SCEL-wide-before.jpg) | ![](SCEL-wide-after.jpg) |
| Santiago · carga | ![](SCEL-cargo-before.jpg) | ![](SCEL-cargo-after.jpg) |
| Tallin · turbohélice | ![](EETN-prop-before.jpg) | ![](EETN-prop-after.jpg) |
| Tallin · reactor regional | ![](EETN-regional-before.jpg) | ![](EETN-regional-after.jpg) |

## Qué está contrastado

Se comparan los ejes de [OpenStreetMap © colaboradores, ODbL](https://www.openstreetmap.org/copyright) con [OurAirports, dominio público](https://ourairports.com/data/) y las dimensiones publicadas en las AIP. Las diferencias máximas de extremo son entre OSM y el catálogo antes de ajustar la longitud. No representan error topográfico.

| Pista | Largo × ancho generado y publicado (m) | Diferencia máxima (m) |
|---|---:|---:|
| SCEL 17L/35R | 3750 × 55 | 29,59 |
| SCEL 17R/35L | 3800 × 45 | 79,56 |
| EETN 08/26 | 3480 × 45 | 1,92 |

- **Santiago**. [DGAC, AD 2 SCEL, 26 nov 2026](https://aipchile.dgac.gob.cl/dasa/aip_chile_con_contenido/ais/3%20AD%20Parte%203/AD%202a%20Aeropuertos/8%20-AD%202%20SCEL.pdf), secciones 2.8, 2.12 y estacionamientos. En 17R se conserva la longitud explícita OSM, coincidente con DGAC, frente a 3750 m del catálogo. Se completaron 37 tramos de rodaje con nombre sin ancho explícito, 36 m en A y 23 m en las demás. En los 53 identificadores de puesto con nodo OSM y coordenada publicada se midió una distancia mediana de 11,13 m y máxima de 171,30 m usando el nodo homónimo más próximo. Se aceptaron 36 nodos y dos líneas con extremo a 20 m o menos. Para los 17 desacuerdos se ignoran categoría y función de la tabla. El umbral es una heurística de asociación, no una tolerancia oficial. Los puntos de referencia de ambas fuentes pueden representar partes distintas del puesto.
- **Tallin**. [EANS, ADC del 16 abr 2026](https://eaip.eans.ee/2026-04-16/graphics/eAIP/AIRAC-AMDT-03-2026/AD_2_EETN_ADC_en.pdf). Se completaron 24 tramos, entre ellos A de 23 m, D de 18 m y Y2 de 10 m. La [carta de estacionamientos del 25 dic 2025](https://eaip.eans.ee/2025-12-25/graphics/eAIP/AIRAC-AMDT-10-2025/AD_2_EETN_APDC_en.pdf) permite comprobar los identificadores de la plataforma K. El extracto contiene K1–3, K5–7, K9–11 y K13–15. No se añadieron los puestos ausentes, ni se verificaron coordenadas individuales de Tallin.
- Las tablas en [apron_data.json](../../mapgen/apron_data.json) contienen observaciones numéricas parciales con fuente y edición. No se distribuyen las cartas. Se aplican solo si se identifica inequívocamente el aeropuerto por pista. En otros lugares siguen operando las mismas reglas geométricas con datos OSM y el catálogo mundial. Sin ancho documentado se conserva la estimación por tipo. El trazado de rodaje sigue siendo OSM y no se ha medido su error lateral contra una polilínea oficial. Shoreham sirve solo de regresión de aviación general. No se validan sus pistas de césped. Ningún dato es para navegación.

## Modelos y estacionamiento

Mallas procedimentales propias bajo MIT, con material PBR, pintura sin marcas y dos niveles de detalle. Las fichas y fotos de fabricantes son referencias de proporciones. El contorno y los detalles internos son interpretaciones. Los tres modelos previos y las fotos de contexto se describen [aquí](AIRCRAFT.md).

| Referencia | Largo × envergadura × alto (m) | Geometría característica | Triángulos cerca / lejos |
|---|---|---|---:|
| [787-9](https://www.boeing.com/commercial/787) | 62,8 × 60,1 × 17 | Alas largas con puntas en flecha, góndolas grandes y bogies | 2946 / 1178 |
| [767-300F](https://www.boeing.com/Commercial/freighters) | 54,9 × 47,6 × 15,8 | Portón de carga y fuselaje sin ventanillas de pasajeros | 1750 / 1182 |
| [ERJ 145, fig. 2.2.1](https://www.embraercommercialaviation.com/download/51/apm/3588/apm_erj_145.pdf) | 29,87 × 20,04 × 6,75 | Motores traseros y cola en T | 2158 / 1038 |
| [ATR 72-600](https://www.atr-aircraft.com/wp-content/uploads/2020/07/Factsheets_-_ATR_72-600.pdf) | 27,17 × 27,05 × 7,65 | Ala alta y dos hélices de seis palas | 1674 / 818 |

Se sigue la tangente de los últimos 10 m de guía hacia el puesto. Si falta, se infiere el rumbo desde la calle o la manga. El morro se puede retrasar hasta 10 m ante una manga. No se simula su acoplamiento. Se limita la envergadura por categoría y etiquetas, y la longitud por profundidad. Se exige evidencia de carga para el carguero y de capacidad para el 787. La envolvente convexa de ambos LOD se amplía 0,65 m y se separa de las demás al menos 2 m o el 7,5 % de la mayor envergadura. Se excluyen franjas de pista, rodaje, edificios, mangas y obstáculos cartografiados. Se comprueba el centro en plataforma cuando hay polígonos, con excepción de avionetas sobre guías explícitas. Puede faltar cartografía. La orientación final y el punto de parada son estimaciones visuales.

## Coste y reproducción

Godot 4.5.1 Compatibility, llvmpipe, 1440 × 900, sombras incluidas. Las llamadas corresponden a la escena completa en el orden de las capturas. Los triángulos únicos se cuentan por accesor de índices GLB. El total exportado suma todas las copias y ambos LOD, que no se dibujan simultáneamente. Grupos de 150 m con cambio a 240 m (110 m para avioneta) y corte a 1600 m. Sin medición de GPU física.

| Escena plana | Aviones | Únicos | Total exportado | Llamadas | MB |
|---|---:|---:|---:|---:|---:|
| SCEL | 60 → 45 | 247844 → 258866 | 457950 → 397832 | 58 → 56, 58 → 53 | 10,70 → 11,28 |
| EETN | 34 → 29 | 159226 → 161956 | 268996 → 250322 | 46 → 48, 64 → 67 | 5,63 → 5,79 |

Las vistas aíslan la capa aeroportuaria sin ortofoto ni contexto urbano. En otra ejecución con teselas de elevación y muestreo cada 20 m quedaron 36 aviones en Santiago, 29 en Tallin y 10 avionetas en Shoreham. Para el antes se ejecuta el mismo script de revisión por ruta absoluta desde el checkout anterior con los mismos extractos.

```sh
PYTHONPATH=. python examples/airports/review.py /tmp/apron --instancing
PYTHONPATH=. python examples/airports/review.py /tmp/relief --terrain --instancing
godot --path docs/godot --rendering-method gl_compatibility --resolution 1440x900 -s "$PWD/examples/airports/fleet.gd" -- /tmp/apron/SCEL.glb /tmp/apron/EETN.glb
```
