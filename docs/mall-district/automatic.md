# Centros comerciales · prueba automática sobre dos inmuebles nuevos

Ambos recortes se generaron desde la CLI con fotos activas y sin `--rules`, catálogo de inmuebles, imágenes locales ni anotaciones. Las coordenadas y las cámaras pertenecen al [script de evaluación](../../examples/mall-district/automatic.sh) y al [render](../../examples/mall_district_render.py). La lógica que reconstruye la fachada no consulta esos ejemplos. El [estudio anterior](README.md) conserva los casos de Viña del Mar, Bloomington y Berlín con referencias manuales opcionales.

Se usa la misma caché, iluminación y cámara a 960 × 540 en ambos lados. La base `5d042b4` incorpora únicamente la corrección de la variable de niveles que impedía exportar París. Las vistas peatonales se sitúan en las posiciones de panoramas excluidos por la selección espacial, a altura aproximada de calle y mirando al frente evaluado. Los enlaces abren las esferas originales en el servidor de origen. No se copiaron imágenes de referencia al repositorio ni se proyectaron como texturas. La vista aérea ilustra la relación con la huella y los vecinos.

## Euralille · frente noroeste

[Panorama de contraste](https://panoramax-storage-public-fast.s3.gra.perf.cloud.ovh.net/derivates/87/fc/a6/75/b2a2-4bfb-8a96-619d012f8bed/sd.jpg) · [Ficha Panoramax](https://api.panoramax.xyz/api/collections/fffcdf20-16d7-44c7-af8d-14bb4b6de70e/items/87fca675-b2a2-4bfb-8a96-619d012f8bed) · [Planta OSM](https://www.openstreetmap.org/way/94965208) · [Mediciones y fuentes](lille-evidence.json)

| Antes | Después |
|---|---|
| ![Retícula inicial](lille-street-before.jpg) | ![Franjas sobre el zócalo](lille-street-after.jpg) |
| ![Entorno inicial](lille-air-before.jpg) | ![Relación con la estación y el barrio](lille-air-after.jpg) |

La fachada se ve a la izquierda en la esfera, hacia el sureste. En 21 tramos se conservaron 186 franjas de color de 21 cámaras. El algoritmo distingue un zócalo alto de vidrio y una modulación horizontal superior. El primer nivel con repetición sostenida se estima en 13 m. El paso de 2,7 m tiene **acuerdo parcial** de 7 entre 16 cámaras con señal periódica. La fracción oscura de los perfiles de ese grupo es 0,25. El algoritmo estima a partir de ella la proporción de la ventana. La profundidad del retranqueo, el espaciado lateral y la extensión de la repetición a pisos fuera de cobertura son aproximaciones. No se recuperan las divisiones rojas, las variaciones entre alas ni todos los huecos de la base. Las tres entradas siguen siendo estimaciones sobre nodos OSM.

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

## Control con vistas excluidas

El [verificador](../../examples/mall_holdout.py) rechaza una foto usada o seleccionada. Vuelve a proyectar el panorama sobre las huellas exteriores y compara las medianas de las franjas coincidentes. No mide el error del render, ni valida el número de pisos. Los fotogramas proceden de secuencias que también aportaron otras vistas, por lo que la validación no es independiente en fecha, dispositivo ni iluminación.

En una primera revisión visual se consultaron cinco esferas por sitio. Tras fijar el algoritmo se reservaron otras cinco por sitio, ordenadas por cobertura geométrica esperada. Sus identificadores y resultados están en `validation` en los JSON anteriores. En Lille se pudieron comparar de 35 a 40 franjas por imagen, con error absoluto medio RGB de 9,0 a 14,2 sobre 255. En París sólo una de las cinco vistas cubrió cinco franjas útiles y el error fue 42,2. Las otras cuatro no aportaron muestras comparables.

| Recorte | Triángulos completos | Materiales | Primitivas | Superficies Godot de edificios y detalles |
|---|---:|---:|---:|---:|
| Lille | 240933 → 242341 | 91 → 92 | 477 → 478 | 37 → 38 |
| París | 668078 → 668220 | 89 → 89 | 722 → 722 | 42 → 42 |

Godot 4.7.2 headless cargó los cuatro GLB. El modo por baldosas de Lille dio cuatro baldosas y 222685 triángulos, 48924 en LOD. El control `mapgen check` detectó en Lille un edificio sobre la vía en (-42,47 m, 0,59 m, 138,13 m) tanto en la base como después, también en la baldosa suroeste. Ambos GLB completos conservaron dos advertencias de calle tapada por recorte. La circulación ferroviaria allí queda sin validar. No se midieron draw calls ni tiempos de cuadro en simulador.

## Reproducción

Con las dependencias de Map Generator instaladas desde la raíz, Panoramax sin token de Mapillary y la misma caché entre revisiones. Los resultados varían al actualizarse la cartografía o las secuencias disponibles.

```bash
base=$PWD
run=$base/examples/mall-district/automatic.sh
bash "$run" /tmp/actual /tmp/cache
git worktree add --detach /tmp/inicial 5d042b4
(cd /tmp/inicial && bash "$run" /tmp/previo /tmp/cache --offline)
for d in /tmp/previo /tmp/actual; do
  blender -b -t 4 -P examples/mall_district_render.py -- "$d"
  godot --headless --script examples/mall_check.gd -- "$d"/*.glb
done
for n in lille paris; do
  ids=$(python -c 'import json,sys; print(*(p["id"] for p in json.load(open(sys.argv[1]))["validation"]))' "docs/mall-district/$n-evidence.json")
  PYTHONPATH=. python examples/mall_holdout.py "/tmp/actual/$n.json" "/tmp/cache/$n" $ids
done
bash "$run" /tmp/baldosas /tmp/cache --offline --tiles 310
python -m mapgen check /tmp/baldosas/lille
```

Geometría © [colaboradores de OpenStreetMap](https://www.openstreetmap.org/copyright), ODbL. Elevación Mapzen Terrain Tiles. Panoramax y créditos de cada recorte en sus respectivos JSON.
