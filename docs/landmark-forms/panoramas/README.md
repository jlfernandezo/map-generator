# Puertas monumentales a partir de panorámicas georreferenciadas

> La [revisión de superficies](../surfaces/README.md) corrige la rampa y la cubierta negra visibles en esta iteración histórica.
En estos tres ensayos nuevos, el usuario indica un área. El extractor encuentra las puertas y sus partes, selecciona fotos por ubicación y orientación y mide líneas de cornisa en dos tomas. Ninguna puerta tiene puntos de control, recortes o correspondencias anotados a mano. Se usa el código compartido de [#37, d0f7e25](https://github.com/jlfernandezo/map-generator/blob/d0f7e2528b55f8268533465f8cccafd6481c327a/mapgen/public_views.py) mediante una importación opcional.

En cada franja se muestran **dos fotografías reales rectificadas, los píxeles aceptados sobre negro y la textura compensada**. Las tablas muestran renders de Blender a partir de los GLB exportados por Map Generator con las mismas cámaras, datos OSM y terreno. La columna izquierda emplea reglas vacías y la derecha incorpora la medición. La vista de calle es frontal, a 1,68 m del terreno. No coincide exactamente con la posición de las panorámicas. La vista alta sirve para examinar el contexto.

## Montpellier · Porte du Peyrou

![Fotos de immergis y máscara de soporte](mtp-way-8656870.png)

| Sin medición | Con medición |
|---|---|
| ![Calle antes](mtp-street-before.jpg) | ![Calle después](mtp-street-after.jpg) |
| ![Aire antes](mtp-aerial-before.jpg) | ![Aire después](mtp-aerial-after.jpg) |

La [puerta](https://www.openstreetmap.org/way/8656870) de 17,5 m tiene una luz cartografiada de 4,44 m y dos cornisas que sobresalen de la planta. Se recuperan tres bandas de contraste y las formas de los medallones, con baja resolución y pérdida del escudo central. Detrás del paso se ve una rampa oscura con un error de cota. Los edificios del entorno tienen detalle aproximado. [Fuentes y medidas de immergis, 2024](mtp-report.json). [Control reservado](https://panoramax-storage-public-fast.s3.gra.perf.cloud.ovh.net/derivates/83/d2/7b/40/8f5e-4954-b578-b93063e66017/sd.jpg).

## París · Porte Saint-Denis

![Fotos de nassigny y máscara de soporte](den-relation-3170072.png)

| Sin medición | Con medición |
|---|---|
| ![Calle antes](den-street-before.jpg) | ![Calle después](den-street-after.jpg) |
| ![Aire antes](den-aerial-before.jpg) | ![Aire después](den-aerial-after.jpg) |

Los apoyos escalonados de la [puerta](https://www.openstreetmap.org/relation/3170072) definen 11,24 m de luz mínima y la cota de 15,35 m en el centro. Aparecen el friso, el relieve central y parte de los motivos verticales. La sobreexposición y el desajuste de perspectiva dejan manchas en las pilas. Los retranqueos producen sombras profundas junto al arco. [Fuentes y medidas de nassigny, 2026](den-report.json). [Control reservado](https://panoramax-storage-public-fast.s3.gra.perf.cloud.ovh.net/derivates/9c/6d/44/d7/37a9-40a7-b7e4-888ba28edb92/sd.jpg).

## París · Porte Saint-Martin

![Fotos de leo_mdp y máscara de soporte](mart-relation-3178897.png)

| Sin medición | Con medición |
|---|---|
| ![Calle antes](mart-street-before.jpg) | ![Calle después](mart-street-after.jpg) |
| ![Aire antes](mart-aerial-before.jpg) | ![Aire después](mart-aerial-after.jpg) |

La [puerta](https://www.openstreetmap.org/relation/3178897) tiene cuatro apoyos y tres vanos de distintas dimensiones. Dos vistas oscuras y parciales coinciden en una transición horizontal y zonas de relieve superior. La cubierta aparece negra en ambas vistas aéreas y no pudo contrastarse. La base queda fuera del encuadre útil y el [control reservado](https://panoramax-storage-public-fast.s3.gra.perf.cloud.ovh.net/derivates/1e/1d/05/6e/0cab-4548-9741-9b01ac28fba2/sd.jpg) no se pudo registrar. [Fuentes y medidas de leo_mdp, 2025](mart-report.json).

## Qué significa la confianza

| Ensayo | Frente cubierto | Correlación entre tomas | Control reservado | Confianza |
|---|---:|---:|---:|---|
| Montpellier | 53,6 % | 0,950 | 0,793 | Moderada |
| Saint-Denis | 33,0 % | 0,774 | 0,645 | Baja |
| Saint-Martin | 31,3 % | 0,656 | Sin registro | Baja |
| [Washington Square, Nueva York](ny-report.json) | Sin transferencia | Sin partes suficientes | Sin toma | Aproximación |

La cobertura es la fracción de píxeles del rectángulo de un alzado que supera la máscara. No mide superficie 3D, exactitud global ni el porcentaje de edificio reconstruido. El control es una tercera cámara espacialmente separada que se aparta antes de elegir la pareja. Puede pertenecer al mismo recorrido. La correlación compara la franja superior rectificada de la fuente con el control. No es una medida de similitud del GLB completo.

* La selección comprueba licencia, procedencia, azimut, campo de 360°, precisión horizontal declarada de hasta 4 m y once líneas de visión contra otras construcciones. Se reutilizan `select`, `read_view`, `rectify`, `agreement` y las licencias de #37.
* El detector busca el borde superior mediante segmentos de Hough y estima el sesgo restante por simetría. Esta hipótesis limita su aplicación a puertas aproximadamente simétricas. El perfil horizontal se contrasta en dos vistas distintas. Se exige correlación mínima de 0,62, una banda común y cobertura mínima del 17 %. La categoría moderada exige al menos 0,75 y control de 0,65.
* Las piezas de OSM determinan apoyos, paso libre y altura. El medio punto de cada bóveda, el vuelo de las molduras y los tonos de piedra en regiones faltantes son estimaciones. Los detalles de superficie se proyectan únicamente sobre triángulos orientados a la cámara. Las otras caras se conservan sin imagen. Los relieves permanecen planos.
* La máscara descarta el sector inferior, los huecos, tonos incompatibles y discrepancias locales. Puede conservar sombras u objetos inmóviles y perder escultura real. Los tres resultados positivos provienen de Francia. Los demás países sin cobertura admisible mantienen la ruta de OSM. Esta prueba no demuestra cobertura mundial.

## Reproducción

Desde el checkout de esta rama. El segundo árbol de trabajo permite usar el proveedor de #37 sin fusionarlo ni copiar sus módulos. En una instalación que ya tenga `mapgen.public_views` se omite `--public-views-root`.

```bash
python -m pip install -e '.[dev,recognition]'
git fetch origin d0f7e2528b55f8268533465f8cccafd6481c327a
git worktree add --detach /tmp/provider37 d0f7e2528b55f8268533465f8cccafd6481c327a
PYTHONPATH=. python examples/landmark_panoramas.py /tmp/portal /tmp/portal-cache --public-views-root /tmp/provider37
for f in /tmp/portal/{before,after}/*.glb; do
  blender -b --factory-startup --python-exit-code 1 --python examples/render_landmark_districts.py -- "$f"
done
python -m pytest -q tests/test_{landmark_views,landmark_context,landmark_forms,iconic,marcas,typology,extras,lejania,architecture}.py
```

Para otra zona, añadir `--window LAT LON ISO2`. Con `--measure-only` se genera únicamente el informe, las reglas y la franja de control. La ruta normal utiliza `python -m mapgen generate` con `--rules` y caché local de OSM y Terrarium. Los datos públicos pueden cambiar. El exportador no necesita el proveedor para cargar reglas ya calculadas. En esta revisión el reconocimiento requiere conexión inicial, geometría con partes, una identidad Wikidata y panorámicas admisibles.

## Atribución

Fotos de Panoramax bajo [Licence Ouverte 2.0](https://www.etalab.gouv.fr/licence-ouverte-open-licence/), con fecha, autor, UUID y enlace a cada imagen en los informes. Se recortaron y rectificaron las tomas, se enmascararon regiones y se compensó la exposición. Cartografía de [© colaboradores de OpenStreetMap, ODbL](https://www.openstreetmap.org/copyright). Elevación de [Terrarium](https://registry.opendata.aws/terrain-tiles/).

## Coste verificado en los GLB de 170 × 170 m

| Escena | Triángulos antes → después | Materiales | Primitivas | MB decimales |
|---|---:|---:|---:|---:|
| Montpellier | 121160 → 122038 | 71 → 73 | 197 → 199 | 12,78 → 12,85 |
| Saint-Denis | 101570 → 102666 | 73 → 74 | 163 → 164 | 11,53 → 11,62 |
| Saint-Martin | 145666 → 148832 | 74 → 75 | 236 → 237 | 14,90 → 15,05 |

Se cuentan triángulos declarados por el exportador, materiales y primitivas almacenados en cada escena completa. Godot 4.7.2 sin ventana abrió los seis archivos con GLTFDocument e instanció los nodos. Los pares utilizaron 122, 89 y 123 mallas respectivamente, sin cambio de recuento. El atlas se comparte entre piezas del mismo frente. No se midieron llamadas de dibujo ni FPS en SMS2/Merval.

Se comprobaron 107 pruebas de módulos con la orden anterior y dos de categorías de hitos y barreras en `tests/test_mapgen.py`. El ensayo de OSM utiliza el mismo extracto local para ambos exportes de cada par. La descarga inicial de las fotos sí se hizo desde Panoramax. Al repetir el extractor con la caché y el código final, los tres JSON de reglas coincidieron byte a byte con los utilizados por el CLI.
