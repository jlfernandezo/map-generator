# Centros comerciales · prueba automática en tres complejos

Los tres recortes se generaron desde la CLI con fotos activas y sin `--rules`, catálogo de inmuebles, imágenes locales ni anotaciones. Las coordenadas y las cámaras pertenecen al [script de evaluación](../../examples/mall-district/automatic.sh) y al [render](../../examples/mall_district_render.py). La lógica que reconstruye la fachada no consulta esos ejemplos. El [estudio anterior](README.md) conserva los casos de Viña del Mar, Bloomington y Berlín con referencias manuales opcionales.

Se usa la misma caché, iluminación y cámara a 960 × 540 en ambos lados. La base de Burdeos y Lille es `41193f8`. En París se conserva la comparación con `5d042b4`, que corrigió la variable de niveles que impedía exportar esa zona. Las vistas peatonales se sitúan en las posiciones de panoramas excluidos por la selección espacial, a altura aproximada de calle y mirando al frente evaluado. Los enlaces abren las esferas originales en el servidor de origen. No se copiaron imágenes de referencia al repositorio ni se proyectaron como texturas. La vista aérea ilustra la relación con la huella y los vecinos.

## Mériadeck · Burdeos

[Panorama de control](https://panoramax-storage-public-fast.s3.gra.perf.cloud.ovh.net/derivates/8d/d7/2a/86/b26d-4c35-bae5-f5efa0cdd063/sd.jpg) · [Otra secuencia](https://panoramax-storage-public-fast.s3.gra.perf.cloud.ovh.net/derivates/38/16/27/b2/e0c2-47c2-a0c2-67d3eb94740e/sd.jpg) · [Centro comercial OSM](https://www.openstreetmap.org/way/30770910) · [Mediciones](bordeaux-evidence.json)

| Antes | Después |
|---|---|
| ![Bandas genéricas](bordeaux-street-before.jpg) | ![Paños ciegos y sombra inferior](bordeaux-street-after.jpg) |
| ![Entorno inicial](bordeaux-air-before.jpg) | ![Entorno y frente norte](bordeaux-air-after.jpg) |

**Resultado positivo parcial.** La pared de la derecha en la esfera coincide con el frente norte. Hay 86 franjas en 20 tramos, con 17 cámaras que contribuyen al color. En seis tramos consecutivos se detecta una base oscura y un cuerpo superior más claro. Se estima un borde de 4,0 a 4,94 m con acuerdo de 0,75 a 1 entre los votos útiles. En esos tramos las bandas horizontales se sustituyen por paños con juntas verticales y un vuelo sobre el zócalo. La profundidad y los perfiles son aproximados. El modelo conserva escaparates genéricos donde la foto sugiere un nivel de servicio y no recupera las tuberías ni las gráficas de los extremos. No hay mediciones para reconstruir la cubierta.

El [nodo de acceso](https://www.openstreetmap.org/node/1903871808) coincide con la [galería interior](https://www.openstreetmap.org/way/179940791) junto al extremo de la [pasarela](https://www.openstreetmap.org/way/24262887). Ambas vías tienen capa 1. Se registra una conexión elevada probable y se suprime la puerta añadida al nivel de calle. La capa indica orden vertical, sin dar una cota en metros. No se certifica que el tablero conecte físicamente ni se añade un pórtico de altura inventada.

## Euralille · control de uso mixto

[Panorama de contraste](https://panoramax-storage-public-fast.s3.gra.perf.cloud.ovh.net/derivates/87/fc/a6/75/b2a2-4bfb-8a96-619d012f8bed/sd.jpg) · [Ficha Panoramax](https://api.panoramax.xyz/api/collections/fffcdf20-16d7-44c7-af8d-14bb4b6de70e/items/87fca675-b2a2-4bfb-8a96-619d012f8bed) · [Planta OSM](https://www.openstreetmap.org/way/94965208) · [Mediciones y fuentes](lille-evidence.json)

| Antes | Después |
|---|---|
| ![Atribución anterior incorrecta](lille-street-before.jpg) | ![Cuerpo excluido del tratamiento comercial](lille-street-after.jpg) |
| ![Entorno inicial](lille-air-before.jpg) | ![Relación con la estación y el barrio](lille-air-after.jpg) |

**Se retira el resultado positivo anterior.** El [cuerpo de 13 plantas](https://www.openstreetmap.org/way/292179887) contiene los nodos [Hôtel Lille Europe](https://www.openstreetmap.org/node/1443459987) y [Résidence Orfea](https://www.openstreetmap.org/node/8930273672). El nombre de la envolvente comercial no prueba el uso del volumen. Las 186 franjas y el paso estimado de 2,7 m de la columna izquierda se habían atribuido al centro comercial. El filtro excluye este volumen y otra parte con alojamiento del análisis comercial. El motor general conserva el hotel. Quedan cero franjas comerciales confirmadas en el recorte.

## Italie Deux · esquina este

[Panorama de contraste](https://panoramax.openstreetmap.fr/derivates/d6/94/96/f0/c5ee-4461-b169-0cbf6773d3f7/sd.jpg) · [Ficha Panoramax](https://api.panoramax.xyz/api/collections/1dd86a07-9575-4b90-af53-37cfbdf23b63/items/d69496f0-c5ee-4461-b169-0cbf6773d3f7) · [Sector norte](https://www.openstreetmap.org/way/78470870) · [Sector sur](https://www.openstreetmap.org/way/78470246) · [Mediciones y fuentes](paris-evidence.json)

| Antes | Después |
|---|---|
| ![Esquina inicial](paris-street-before.jpg) | ![Color local con cobertura limitada](paris-street-after.jpg) |
| ![Entorno inicial](paris-air-before.jpg) | ![Plaza y volúmenes estimados](paris-air-after.jpg) |

**Cobertura insuficiente para reconstruir la geometría por foto.** Se ven 21 franjas en ocho tramos de ambos cuerpos con ocho cámaras útiles. Las copas y los reflejos dificultan la comparación. La fachada de la foto tiene ventanas verticales y un remate curvo acristalado. No se recuperan con confianza. Se mantiene la forma aproximada de OSM, con tintes parciales sólo a las alturas muestreadas. La entrada conserva la solución procedural. La altura y la curvatura son diferencias pendientes.

## Asociación y confianza

1. `photos.search_panoramax` pide el recurso SD para esferas porque la miniatura puede ser una vista frontal. El muestreo descarta supuestas esferas que no respetan el formato 2:1 dentro de tolerancia. Esto afecta también al color de otros edificios y aumenta los bytes por panorama. Se mantienen el límite de fotos y la caché comunes.
2. `photos.thin` selecciona vistas. `photos.sample_photo` resuelve el primer impacto con las huellas y devuelve los perfiles de 4 a 35 m de distancia al observador opcional. Se usa el índice del cuerpo real, no el nombre del comercio. Sólo se guardan impactos en centros detectados por el motor y sus partes. No se vuelve a descargar ni trazar la foto para cada edificio.
3. [mall_views.py](../../mapgen/mall_views.py) filtra el plano a 15 cm y el ángulo a 60° respecto de la normal. Agrupa en altura cada 1,2 m desde 4,6 m, excluye cielo, vegetación y oscuridad con el filtro compartido y pide seis muestras útiles y al menos un 60 % útil. Vota una mediana por cámara. Se exigen dos o más vistas, una separación de al menos 4 m según la diagonal de su envolvente y un 60 % de votos dentro de ±30 por canal respecto de la mediana. La confianza de color multiplica el acuerdo por el mínimo entre 1 y el número de votos coincidentes dividido por tres. Umbral de aceptación 0,5.
4. Para cambiar la geometría se exigen al menos tres tramos cubiertos y un 35 % del frente. `photos.facade_rhythm` mide el paso por cámara. El grupo dominante en ±0,2 m necesita al menos cuatro cámaras y un 40 % de los votos con ritmo. Una correlación mediana superior a 0,35 en dos alturas consecutivas con cuatro vistas o más distingue el inicio de la repetición. Las confianzas del informe describen acuerdo, no probabilidades calibradas. `stats.mall_observations` y `stats.mall_rhythms` contienen procedencia, coordenadas locales y estimaciones. Si no hay consenso las listas quedan vacías y se informa la generación estimada en `stats.building_details`.

5. El informe distingue el recinto (`osm_id`) del cuerpo (`body_id`). Un uso explícito incompatible o una actividad de alojamiento u oficina dentro de una parte secundaria de menos de la mitad del área del recinto la excluyen de las observaciones y entradas del centro. Es un veto conservador, también puede descartar locales de uso mixto. El informe marca `mall_rhythm_extrapolated` cuando el paso estimado se prolonga a tramos o alturas sin muestra.
6. El borde de sombra exige tres cámaras distintas, contraste local de 24 niveles, diferencia sostenida de 30 y continuidad entre tramos vecinos con borde a menos de 1 m de diferencia. Se usan ventanas parcialmente superpuestas, por lo que los tramos contiguos no son estadísticamente independientes. La detección no distingue por sí sola una sombra de una banda de pintura. Sin contorno de cubierta, acceso o evidencia de profundidad no se reivindica una reconstrucción del pórtico.

## Control con vistas excluidas

El [verificador](../../examples/mall_holdout.py) rechaza una foto usada o seleccionada. Vuelve a proyectar el panorama sobre las huellas exteriores y compara las medianas de las franjas coincidentes. No mide el error del render, ni valida el número de pisos. Los fotogramas proceden de secuencias que también aportaron otras vistas, por lo que la validación no es independiente en fecha, dispositivo ni iluminación.

En Burdeos se excluyeron dos panoramas de control de diferentes secuencias. En 48 y 37 franjas coincidentes el error medio por canal fue 15,2 y 12,7 sobre 255. En París sólo una de cinco vistas cubrió cinco franjas útiles y el error fue 42,2. Las otras cuatro no aportaron muestras comparables. Los identificadores están en `validation` en los JSON enlazados. Se descarta la medición comercial anterior de Lille.

| Recorte | Triángulos completos | Materiales | Primitivas | Superficies Godot de edificios y detalles |
|---|---:|---:|---:|---:|
| Burdeos | 271472 → 271402 | 86 → 86 | 479 → 479 | 34 → 34 |
| Lille | 242341 → 240435 | 92 → 92 | 478 → 478 | 38 → 38 |
| París | 668078 → 668220 | 89 → 89 | 722 → 722 | 42 → 42 |

Godot 4.7.2 headless cargó los modelos. En Burdeos `mapgen check` conserva cuatro advertencias de vereda tapada y el informe de generación registra cinco en ambas versiones. En Lille y París quedan dos avisos de calle tapada por recorte. **El corredor de Lille sigue bloqueado para validación ferroviaria** por el error `edificio_sobre_via` en (-42,47 m, 0,59 m, 138,13 m), también presente antes de estos cambios. No se modificaron las vías. El LOD por baldosas de Lille de la revisión previa no se ha vuelto a medir con la exclusión. No se midieron tiempos de cuadro en simulador.

## Reproducción

Con las dependencias de Map Generator instaladas desde la raíz, Panoramax sin token de Mapillary y la misma caché entre revisiones. Los resultados varían al actualizarse la cartografía o las secuencias disponibles.

```bash
base=$PWD
run=$base/examples/mall-district/automatic.sh
bash "$run" /tmp/actual /tmp/cache
git worktree add --detach /tmp/inicial 41193f8
(cd /tmp/inicial && bash "$run" /tmp/previo /tmp/cache --offline)
for d in /tmp/previo /tmp/actual; do
  blender -b -t 4 -P examples/mall_district_render.py -- "$d"
  godot --headless --script examples/mall_check.gd -- "$d"/*.glb
done
for n in bordeaux paris; do
  ids=$(python -c 'import json,sys; print(*(p["id"] for p in json.load(open(sys.argv[1]))["validation"]))' "docs/mall-district/$n-evidence.json")
  PYTHONPATH=. python examples/mall_holdout.py "/tmp/actual/$n.json" "/tmp/cache/$n" $ids
done
bash "$run" /tmp/baldosas /tmp/cache --offline --tiles 310
python -m mapgen check /tmp/baldosas/lille
```

Geometría © [colaboradores de OpenStreetMap](https://www.openstreetmap.org/copyright), ODbL. Elevación Mapzen Terrain Tiles. Panoramax y créditos de cada recorte en sus respectivos JSON.
