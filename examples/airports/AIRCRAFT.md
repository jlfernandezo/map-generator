# Aviones estacionados y dimensiones de pista

[Revisión actual con siete modelos, controles de puestos y comparación Santiago–Tallin](FLEET.md).

Vista a 1,7–1,8 m del suelo. El punto de comparación es `49320eb`, la primera versión del PR. Las fotos documentan tipos de avión y contexto en el aeropuerto. No corresponden al mismo puesto, ángulo ni fecha de los renders. Los modelos son originales, sin copiar texturas, matrículas ni marcas de las fotos.

| Lugar | Referencia fotográfica | Antes | Después |
|---|---|---|---|
| Santiago · SCEL | ![Airbus en Santiago](SCEL-reference.jpg) | ![SCEL vacío](SCEL-ground-before.jpg) | ![Aviones en SCEL](SCEL-ground-after.jpg) |
| Shoreham · EGKA | ![Aviación general en Brighton](EGKA-reference.jpg) | ![EGKA vacío](EGKA-ground-before.jpg) | ![Aviones en EGKA](EGKA-ground-after.jpg) |

Fotos de Wikimedia Commons, miniaturas sin editar. [A320 en SCEL, Bryanpvz](https://commons.wikimedia.org/wiki/File:A320_Lan_Ecuador_HC-CLB_SCEL_24-08-2011.jpg) bajo [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/). [Brighton City Airport, Andy Li](https://commons.wikimedia.org/wiki/File:Aircraft_at_Brighton_City_Airport_2026-05-05.jpg) bajo [CC0](https://creativecommons.org/publicdomain/zero/1.0/). Escenas con datos © [colaboradores de OpenStreetMap](https://www.openstreetmap.org/copyright), ODbL.

## Qué se conoce

| Eje | Modelo en metros | Origen y comprobación | Diferencia máxima de extremos |
|---|---|---|---|
| SCEL 17L/35R | 3750 × 55 | OurAirports, coincide con DGAC | 29,59 m |
| SCEL 17R/35L | 3800 × 45 | Longitud OSM y ancho OurAirports, coinciden con DGAC. OurAirports publica 3750 m de largo | 79,56 m |
| EGKA 02/20 | 1036 × 18 | OurAirports y OSM coinciden al metro | 12,06 m |
| EGKA 13/31, 06/24, 02G/20G | 536 × 18, 548 × 25, 602 × 23 | Medidas declaradas en OSM. Dos longitudes incompatibles con OurAirports y un eje sin pareja | Sin verificar |

La diferencia mide la separación entre los extremos originales de OSM y los del catálogo, sin corregir por desplazamiento de umbrales más allá de incorporar los tramos explícitos. No equivale a un error topográfico certificado. La posición y orientación siguen a OSM. El generador mueve sólo los extremos exteriores a lo largo del eje y conserva los vértices interiores. La [DGAC de Chile](https://aipchile.dgac.gob.cl/aerodromo/show?designador=SCEL) se usó como contraste independiente, sin codificar aeropuertos concretos. El [plano de NATS de 2021](https://www.aurora.nats.co.uk/htmlAIP/Publications/2021-09-09-AIRAC/graphics/253093.pdf) sirve como referencia histórica de la disposición en Shoreham.

El índice mundial procede de [OurAirports](https://ourairports.com/data/), dominio público sin garantía de exactitud. Contiene los registros abiertos con ambos extremos identificados y georreferenciados, largo y ancho. Regenerar con `python examples/airports/catalog.py runways.csv`. SHA-256 del CSV utilizado `7784b0c2a70de324c79cc2d9f7a3a7f3702984c740d37f49e0ef2f38dbf2c6fb`. Se exige coincidencia única de designadores, dirección dentro de 4°, largo dentro del 5 % y extremos separados menos del 8 % del largo con tope de 100 m. Al discrepar más de 3 m las longitudes declaradas, se conserva la de OSM si es compatible con su geometría. El JSON registra la procedencia en `stats.runway_dimensions`. Uso exclusivamente visual.

## Qué se infiere

El estacionamiento es ilustrativo y reproducible por semilla e ID. Primero se consideran guías dibujadas, luego nodos de estacionamiento orientados por la calle de rodaje y finalmente mangas con extremo próximo a edificio. No se rellena una plataforma sin anclajes. Un filtro inicial del 62 % limita la ocupación. Cada envolvente deja holgura lateral y se contrasta con las demás, edificios, mangas, calles de rodaje, franja de pista y obstáculos del mapa. Se apoya el tren en tres puntos y se descartan pendientes superiores al 4,5 %. Las posiciones exportadas en `stats.illustrative_aircraft` incluyen el ID del anclaje. No se conoce la presencia de un avión concreto ni se simula el acoplamiento de la manga.

Los tres modelos con material PBR de esmalte tienen dimensiones exteriores de referencia. [Airbus A320neo y A321neo](https://www.airbus.com/sites/default/files/2025-11/Airbus-A320-Family-Facts-and-Figures-November-2025.pdf) de 37,57 y 44,51 m de largo con 35,80 m de envergadura y [Cessna Skyhawk](https://cessna.txtav.com/en/piston/cessna-skyhawk) de 8,30 × 11 m. Perfiles, detalles y esquemas de pintura son interpretaciones. El número de triángulos por modelo cercano/lejano es 2498/1154, 2738/1154 y 742/578, respectivamente.

## Medición en Godot 4.5.1

| Escena plana | Aviones | Triángulos únicos GLB antes → después | Draw calls de la vista antes → después | MB antes → después |
|---|---:|---:|---:|---:|
| SCEL | 60 | 240124 → 247844 | 41 → 58 | 10,21 → 10,70 |
| EGKA | 10 | 22182 → 23491 | 30 → 34 | 1,02 → 1,08 |

Triángulos únicos contados una vez por accesor de índices. Las estadísticas sin deduplicar suman instancias y ambos LOD, 457950 y 35371 triángulos. El complemento de Godot alterna los niveles por grupo a 240 m y 110 m respectivamente para reactores y avionetas. Sin instancing se exporta una sola versión horneada. En teselas con relieve real quedaron 48 y 10 aviones. La suma de triángulos completos/lejanos fue 503076/116604 y 37797/15682. Las teselas lejanas omiten los aviones. Las llamadas incluyen sombras y toda la escena en Compatibility con llvmpipe. No se midió hardware de juego.

Repetir desde la raíz con el complemento del proyecto. El fondo gris sin ortofoto y el relieve plano aíslan el cambio. Para el antes se usa el checkout de `49320eb` con el script de revisión sin `--instancing` y el mismo script de cámara de esta revisión.

```sh
PYTHONPATH=. python examples/airports/review.py /tmp/apron --instancing
PYTHONPATH=. python examples/airports/review.py /tmp/relief --terrain --instancing
godot --path docs/godot --rendering-method gl_compatibility --resolution 1440x900 -s "$PWD/examples/airports/ground.gd" -- /tmp/apron/SCEL.glb /tmp/apron/EGKA.glb
```
