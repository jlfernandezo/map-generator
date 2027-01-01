# Cotas, cubiertas y relieve de hitos

Se compara la [revisión anterior](https://github.com/jlfernandezo/map-generator/tree/0d29825bddd2c61b1340fb9fd3be8771e95cd774/docs/landmark-forms) con la corrección. Los dos renders de cada par comparten posición, focal, luz y resolución de 1100 × 680. Las fotos son referencias del mismo inmueble, con fecha y óptica propias. Las francesas se rectificaron sobre el plano del frente. Las vistas aéreas muestran el contexto y permiten inspeccionar cubiertas.

## Montpellier · Porte du Peyrou

![Dos vistas de immergis, máscara y textura](../panoramas/mtp-way-8656870.png)

| Anterior | Corregido |
|---|---|
| ![Rampa](../panoramas/mtp-street-after.jpg) | ![Paso y tablero](mtp-street.jpg) |
| ![Puente elevado](../panoramas/mtp-aerial-after.jpg) | ![Tablero corregido](mtp-aerial.jpg) |
| ![Inspección plana](mtp-relief-before.jpg) | ![Inspección de relieve](mtp-relief.jpg) |

El [puente de Rue Foch](https://www.openstreetmap.org/way/83835240) recibía 5,5 m de gálibo por dos trazados de tranvía en túnel ([primero](https://www.openstreetmap.org/way/369020593), [segundo](https://www.openstreetmap.org/way/369020594)). La regla compartida en `streets.build_streets` excluye vías férreas explícitamente subterráneas del cálculo del gálibo. Conserva la altura libre cuando la vía cruza en superficie y la interpolación de los estribos sobre terreno irregular. La cota máxima de los vértices de calzada de la zona de inspección pasa de 5,542 a 0,066 m sobre el origen local. Es una medida del modelo, no una nivelación del puente.

La [oficina de turismo](https://www.montpellier-tourisme.fr/sejourner/loisirs-et-activites/patrimoine-et-musees/tout-le-patrimoine-musees-monuments/arc-de-triomphe-montpellier-fr-3835078/) confirma los medallones y el escudo. La cobertura frontal útil es 53,6 %. Incluso de cerca el relieve es tenue, el detalle se ve borroso y el encuadre recoge solo la parte superior del medallón. El escudo continúa incompleto. [PSS](https://www.pss-archi.eu/immeubles/FR-34172-4628.html) da 15 m de altura. Se mantienen los 17,5 m de las partes de OSM porque falta una medición que resuelva la diferencia. [Imágenes de immergis de 2024 y control](../panoramas/mtp-report.json).

## París · Porte Saint-Martin

![Dos vistas de leo_mdp, máscara y textura](../panoramas/mart-relation-3178897.png)

| Anterior | Corregido |
|---|---|
| ![Cubierta negra](../panoramas/mart-aerial-after.jpg) | ![Cubierta sin doble superficie](mart-aerial.jpg) |
| ![Paso anterior](../panoramas/mart-street-after.jpg) | ![Paso actualizado](mart-street.jpg) |

El [inventario turístico de París](https://parisjetaime.com/culture/porte-saint-martin-p1799) indica 18 m y la [descripción arquitectónica](https://www.basiliquesaintmartin.fr/project/477/) confirma tres vanos. Las [dos](https://www.openstreetmap.org/way/236262715) [piezas](https://www.openstreetmap.org/relation/3178901) superiores llegaban a la misma cota. El motor recorta las caras horizontales coincidentes por propietario y altura, conservando agujeros, paredes y extensión exterior. Se eliminan 60,85 m² duplicados y se mantienen 76,01 m² únicos. Todas las caras de la coronación miran hacia arriba. Se desconoce el tono real de la cubierta. El alzado tiene 31,3 % de cobertura útil y confianza baja por fallo de registro de la tercera toma. [Fotos de leo_mdp, 2025](../panoramas/mart-report.json).

## Berlín · Puerta de Brandeburgo

![Referencia desde Pariser Platz](../districts/ber-street-real.jpg)

| Anterior | Actual |
|---|---|
| ![Antes](../districts/ber-street-after.jpg) | ![Después](ber-street.jpg) |
| ![Aérea anterior](../districts/ber-aerial-after.jpg) | ![Aérea actual](ber-aerial.jpg) |

La [Berlin Brandenburg Film Commission](https://www.bbfc-cloud.de/en/public/locations/brandenburger-tor) indica 26 m de altura y cinco pasos. El cuerpo central y el grupo superior de OSM alcanzan en conjunto los 26 m desde su base. La profundidad publicada del cuerpo central es 11 m, frente a 12,86 m de la caja envolvente de la huella. Los cuatro marcos escalonados de piedra siguen los límites de paneles ya calibrados, con saliente estimado. La diferencia a distancia es pequeña. La calibración de estos paneles es asistida. La escultura y el fondo urbano siguen siendo aproximaciones. Foto frontal de [Cezary p](https://commons.wikimedia.org/wiki/File:Berlin-Brandenburg_Gate_overview.jpg). Miniatura, paneles y renders que los incorporan bajo [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/).

## Ñuñoa · Estadio Nacional

![Fachada sur real](../districts/cl-street-real.jpg)

| Anterior | Actual |
|---|---|
| ![Acceso anterior](../districts/cl-street-after.jpg) | ![Ventanas con jambas y dinteles](cl-street.jpg) |
| ![Anillo anterior](../districts/cl-aerial-after.jpg) | ![Anillo actual](cl-aerial.jpg) |

Cuatro bandas del acceso medidas sobre la foto calibrada definen los huecos visibles. La profundidad de jambas y dinteles es estimada. Los nervios de la marquesina usan el centro de cada tramo recortado por el sector cartografiado. El [catálogo Chile Patrimonios](https://www.chilepatrimonio.gob.cl/index.php/ficha?doi=03FTP-1890) confirma la marquesina sobre Pacífico. El [estudio estructural](https://www.abbings.com/descargas/estadio_nacional.pdf#page=8) muestra niveles intermedios y voladizo en Oriente. No confirma los 32 m de OSM, la profundidad del alero ni el número de nervios del modelo. Vista de [Aeveraal, 2023](https://commons.wikimedia.org/wiki/File:20231101_Coliseo_Estadio_Nacional_2.jpg) bajo [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Solo se usaron medidas numéricas en el GLB.

## Terreno y alcance

| Origen del recorte | Terrarium utilizado (m) | Consulta externa (m) | Diferencia (m) |
|---|---:|---:|---:|
| Montpellier | 52,79 | 55 | −2,21 |
| París | 48,71 | 45 | +3,71 |
| Berlín | 39,62 | 40 | −0,38 |
| Ñuñoa | 568,86 | 563 | +5,86 |

Se contrastaron [Terrarium](https://registry.opendata.aws/terrain-tiles/) y [Open-Meteo Elevation en los mismos cuatro orígenes](https://api.open-meteo.com/v1/elevation?latitude=43.61104,48.8689,52.5162749,-33.4644748&longitude=3.87278,2.35555,13.37770245,-70.6106323). Las diferencias de resolución y superficie limitan la comprobación. No se trasladaron esas diferencias a los edificios. La comparación no acredita cotas centimétricas ni la pendiente real de acceso.

El relieve francés representa densidad de bordes presentes en ambas tomas dentro de la máscara validada. Se usa como aproximación de volumen con un máximo de 11,5 cm de vuelo y 4608 triángulos adicionales por monumento. No se recupera profundidad métrica de las imágenes. No hay desplazamiento fuera del soporte compartido, con correlación inferior a 0,65, en detalle bajo ni en atlas anteriores sin soporte. En esas condiciones se conserva el panel plano. Se reutilizan las vistas de #37 y los datos de OSM. No se importa ni replica el lector de modelos urbanos de #41.

Cartografía de [© colaboradores de OpenStreetMap, ODbL](https://www.openstreetmap.org/copyright). Panoramax bajo [Licence Ouverte 2.0](https://www.etalab.gouv.fr/licence-ouverte-open-licence/), con recortes, rectificación, máscara y compensación de exposición. Las atribuciones completas están en los informes de cada prueba.

## Auditoría y reproducción

| GLB completo | Triángulos antes → después | Materiales | Primitivas |
|---|---:|---:|---:|
| Montpellier | 122038 → 124929 | 73 → 72 | 199 → 197 |
| París | 148832 → 150312 | 75 → 75 | 237 → 237 |
| Berlín | 659378 → 659666 | 86 → 86 | 1231 → 1231 |
| Ñuñoa | 621484 → 621676 | 74 → 74 | 932 → 932 |

[Mediciones de GLB anteriores y actuales](audit.json). El lector del proyecto comprueba índices, valores finitos, área nula, normales opuestas y solape de las caras horizontales más altas de cada material analizado. El máximo de un material es local a la escena y puede incluir equipos de iluminación. No equivale a la altura del edificio. La inspección no certifica que toda la escena sea un sólido cerrado. Godot 4.7.2 sin ventana instanció los cuatro archivos actuales. No se midieron FPS ni llamadas de dibujo en SMS2/Merval.

Se usaron las descargas de las [panorámicas](../panoramas/README.md) y de los [distritos asistidos](../districts/README.md). Los pares históricos de Berlín y Ñuñoa son los publicados en esa segunda galería. Para repetir la exportación con las mismas opciones y versiones actuales de los datos, desde la raíz de la rama se ejecuta lo siguiente.

```bash
python -m pip install -e '.[dev,recognition]'
# El árbol de trabajo /tmp/provider37 se prepara como indica la guía de panorámicas.
PYTHONPATH=. python examples/landmark_panoramas.py /tmp/pano /tmp/cache-pano --public-views-root /tmp/provider37
PYTHONPATH=. python examples/landmark_districts.py /tmp/otros /tmp/cache-otros ber cl
for f in /tmp/pano/after/{mtp,mart}.glb /tmp/otros/{ber,cl}.glb; do
  blender -b --factory-startup --python-exit-code 1 --python examples/render_landmark_districts.py -- "$f"
done
blender -b --factory-startup --python-exit-code 1 --python examples/render_landmark_districts.py -- /tmp/pano/after/mtp.glb relief-only
PYTHONPATH=. python examples/audit_landmark_surfaces.py --road-box -52 8 -33 15 /tmp/pano/after/mtp.glb
PYTHONPATH=. python examples/audit_landmark_surfaces.py /tmp/pano/after/mart.glb /tmp/otros/{ber,cl}.glb
python -m pytest -q tests/test_{landmark_surfaces,landmark_views,landmark_context,landmark_forms,iconic,marcas,typology,extras,lejania,architecture}.py tests/test_mapgen.py -k 'not test_mapgen or test_bridge_spans or test_footbridge or test_rail_bridge or test_tram_on_a_road_bridge or test_landmark_category or test_barriers_follow'
```

Las capturas anteriores de Francia emplean las reglas de la revisión previa con el atlas ya aplicado. El directorio `before` del ejemplo de panorámicas reproduce en cambio el control sin registro fotográfico. Conservar la caché evita cambios por nuevas imágenes o ediciones OSM.
