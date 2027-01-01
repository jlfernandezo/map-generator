> [Diagnóstico posterior y prueba fuera de muestra en Nantes](FUNNEL.md). Las cifras siguientes corresponden a la revisión `1b3110d`.

# Hospitales y clínicas · evaluación por inmueble

**La recuperación automática sigue siendo parcial.** La generación habitual usa la huella de cada edificio, sus partes, cotas, cubiertas independientes y los datos disponibles de calle. Los ejemplos con fotos rectificadas requieren trabajo adicional. Ninguna métrica aquí mide fidelidad global.

## Sin reglas por inmueble

[Ensayo reproducible](../blind.py) con tres áreas nuevas. Se buscaron todos los edificios hospitalarios de cada recorte y fotografías públicas de [Panoramax](https://panoramax.fr/). No se proporcionaron identificadores de edificios, dimensiones, etiquetas añadidas ni fotos escogidas a mano. [Mediciones y fotogramas de validación](validation.json).

| Área | Edificios iniciales | Fotos disponibles | Muros con señal / aceptados | Edificios en CLI | Con proporción de huecos muestreada | Muros con separación aplicada |
|---|---:|---:|---:|---:|---:|---:|
| París | 2 | 72 | 0 / 0 | 1 | 0 | 0 |
| Lyon | 40 | 90 | 4 / 0 | 37 | 18 | 0 |
| Estrasburgo | 19 | 90 | 11 / 3 | 18 | 10 | 1 |

La búsqueda inicial incluye los márgenes. El generador recorta un cuadrado de 412 m, simplifica las huellas y selecciona sus propias cámaras. Por ello pueden cambiar los índices de arista y descartarse observaciones. Se usó suelo plano para aislar esta prueba. Hay 16 avisos de calidad en París, uno en Lyon y siete en Estrasburgo, principalmente objetos flotantes o solapes de calles y aceras.

1. La etapa de fotos compartida conserva panoramas equirectangulares cerca de hospitales. Una miniatura en perspectiva no sirve para proyectar 360°. Se descartan muros oblicuos, cortos u ocultos por otra huella mediante nueve rayos.
2. Se proyecta la luminancia a una retícula de 20 cm sobre cada plano de fachada. La autocorrelación estima el módulo repetido y la fracción oscura. Árboles, sombras, persianas y errores de orientación pueden confundir el resultado.
3. Se exige acuerdo mayoritario entre estaciones distintas, separadas al menos 4 m, con tolerancia del 12 %. Solo se modifica la arista correspondiente. Cuando falta acuerdo se conserva el muestreo básico de calle o la aproximación del generador. Consultar `stats.hospital_evidence` en el JSON. La confianza expresa repetibilidad y procedencia, no una probabilidad calibrada.

En [Chirurgie B](https://www.openstreetmap.org/way/40243112) se obtuvieron nueve módulos sobre 23,45 m de muro, separación estimada de 2,7 m y fracción oscura de 0,38. En cuatro pruebas se excluyó un fotograma del ajuste y se comparó la separación con la obtenida del reservado. Las cuatro diferencias fueron de 0,2 m. Es una sola pared y cámaras potencialmente correlacionadas. Falta contrastar medidas físicas con un levantamiento independiente.

![Estrasburgo, generación automática desde calle y aire](strasbourg-auto-pair.jpg)

La cámara de calle se situó después del análisis en la posición del [fotograma de referencia](https://api.panoramax.xyz/api/collections/ad28e1ff-aa53-4295-9440-05e4804e6db6/items/542507bb-4590-4a68-8397-6ca73ae7adc1), mirando al paño. En plantas cóncavas, la pendiente a cuatro aguas se aproxima con la distancia al borde y la relación entre área y perímetro. El piso de cubierta etiquetado se añade al volumen cuando falta una cota total. El estilo de ventanas, la altura y los vecinos conservan aproximaciones. No se redistribuyen los panoramas.

## Con referencias anotadas

Cada par muestra a la izquierda el motor de `9c616d5` y a la derecha la revisión actual, con idénticas cámaras de calle y aérea, luz y resolución de 900 × 600 por vista. Las fotos son referencias reales desde ángulos cercanos o complementarios, sin calibración exacta. El comparador usa extractos OSM, relieve Terrarium, mobiliario, peatones y estacionamiento del generador. Los autos y personas son sintéticos. Las alturas de vecinos, el pavimento, la vegetación, la cubierta y los límites del recorte presentan simplificaciones.

[Anotaciones de ejemplo](survey.json) → [rectificación](../../../mapgen/hospital_survey.py) → reglas existentes. Se verifican el objeto OSM, el punto de control, la orientación y la longitud de un único muro antes de usar el atlas. Las esquinas de foto y la composición de elementos se indican manualmente. Se calculan la transformación, el muestreo y las dimensiones relativas. Las licencias y atribuciones deben acompañar al modelo. Sin correspondencia válida no se aplica la fotografía.

### Hospital Clínico Universidad de Chile · Santiago

[Huella](https://www.openstreetmap.org/relation/10137438) · [otro ángulo](santiago-angle.jpg) · [vista elevada](santiago-air.jpg) · [Universidad de Chile](https://medicina.uchile.cl/dam/jcr%3Ac5997a7a-e5d4-4c6b-967e-88912ae93f00/presentacin-hcuch.pdf#page=2)

<img src="santiago.jpg" width="470" alt="Foto del acceso de Santiago">

![Santiago, calle](santiago-street-pair.jpg)
![Santiago, aire](santiago-air-pair.jpg)

Cuerpos acristalados, ojos de buey y marquesina ondulada. Se estimaron 19,3 m por la foto, en discrepancia con tres niveles etiquetados. La plaza conserva la posición de elementos cartografiados, pero faltan el retrato escultórico y el arbolado exacto.

### Evelina London Children’s Hospital · Londres

[Huella](https://www.openstreetmap.org/way/116629214) · [esquina](london-corner.jpg) · [vista distante](london-distant.jpg) · [arquitectura](https://www.architectsforhealth.com/2002/11/evelina-childrens-hospital/) · [vista aérea municipal](https://www.lambeth.gov.uk/sites/default/files/2024-03/lambeth-sadpd-psv-sa2-st-thomas-hospital-se1.pdf#page=13)

<img src="london.jpg" width="270" alt="Foto del cilindro y la fachada de Londres">

![Londres, calle](london-street-pair.jpg)
![Londres, aire](london-air-pair.jpg)

El frente de vidrio, el cilindro de terracota y la bóveda siguen el levantamiento visual. La toma virtual es más frontal. Los siete pisos no dan una cota exacta y la extensión posterior del atrio queda estimada.

### Charité Bettenhochhaus · Berlín

[Huella](https://www.openstreetmap.org/way/26211974) · [núcleo](https://www.openstreetmap.org/way/950109396) · [vista distante](berlin-distant.jpg) · [vista aérea institucional](https://dieneue-charite.de/media/pages/erleben/mediathek/d0a6419179-1689668813/charite_ccm_broschure_web.pdf#page=34)

<img src="berlin.jpg" width="470" alt="Foto de la torre de Berlín">

![Berlín, calle](berlin-street-pair.jpg)
![Berlín, aire](berlin-air-pair.jpg)

El cuerpo de 75 m se conserva bajo el núcleo parcial de 84 m según OSM. Se recuperan franjas de balcones e inscripción. La cámara cercana exagera la perspectiva respecto de la foto y los soportes de cubierta están estimados.

En todos los casos solo se asocian accesos principales públicos inequívocos. No se deducen urgencias, circuitos de ambulancias ni interiores. No usar estos modelos para navegación.

## Coste del recinto completo

| Recinto | Triángulos antes → después | Superficies Godot | Materiales activos | LOD, suma de cuatro teselas, triángulos / superficies |
|---|---:|---:|---:|---:|
| Santiago | 325823 → 328319 | 769 → 770 | 71 → 72 | 132808 / 99 |
| Londres | 435643 → 437137 | 463 → 465 | 64 → 66 | 41438 / 70 |
| Berlín | 191939 → 195973 | 355 → 352 | 77 → 78 | 59521 / 123 |

Godot 4.7.2 cargó seis escenas comparativas, tres automáticas y doce GLB de LOD generados con `--tiles 512`. Ninguna tesela lejana usa el material del atlas fotográfico. Las superficies solo aproximan el coste de envío. Faltan llamadas de dibujo reales, tiempos GPU y pruebas en SMS2 y Merval. Persisten un aviso de calle tapada en Santiago y Berlín y una etiqueta imposible en Berlín.

## Repetir desde la raíz

Con dependencias del proyecto instaladas y acceso a fuentes públicas en la primera ejecución. Los datos en línea cambian. Conservar el directorio de caché para repetir el mismo recorte.

```bash
python examples/hospitals/blind.py /tmp/phprobe --render
python examples/hospitals/blind.py /tmp/phprobe --cached --render
blender -b -P examples/hospitals/view_campus.py -- /tmp/phprobe --blind
git worktree add --detach /tmp/hprev 9c616d5
PYTHONPATH=/tmp/hprev python examples/hospitals/campus.py /tmp/campus/base2
PYTHONPATH=. python examples/hospitals/campus.py /tmp/campus/final
for version in base2 final; do
  blender -b -P examples/hospitals/view_campus.py -- /tmp/campus/$version
done
godot --headless --script "$PWD/examples/hospitals/check.gd" -- /tmp/campus/{base2,final}/*/model.glb /tmp/phprobe/*/auto.glb
python -m pytest -q tests/test_hospitals.py tests/test_hospital_campus.py
```

[Créditos y licencias](CREDITS.md) · [© colaboradores de OpenStreetMap, ODbL](https://www.openstreetmap.org/copyright). En las comparativas se rectificaron y recortaron las fotos para su aplicación a la malla. Las adaptaciones de Santiago y Berlín se distribuyen bajo CC BY-SA 4.0 y las de Londres bajo CC BY-SA 2.0, con aportes CC BY 2.0.
