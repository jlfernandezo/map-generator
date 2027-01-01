# Sólidos georreferenciados por edificio

[Control externo en Múnich, escala e integración con casas y volúmenes](transfer.md)

[Control de desnivel y migración de manifiestos](relief.md)

[Auditoría de volumen y corte opcional de base con terreno independiente](volume.md)
Activación opcional con `pip install -e '.[citymodel]'`. El programa lee un manifiesto local de confianza. Verifica los derechos, la versión y las unidades antes de usarlo. El campo de licencia es una declaración del proveedor del manifiesto. La URL sirve de crédito y el generador no descarga nada de ella.

```json
{
  "file": "delft.city.json",
  "source": "3DBAG © 3D geoinformation research group and 3DGI",
  "url": "https://api.3dbag.nl/collections/pand/items?bbox=84257,447421,84357,447521&limit=100",
  "license": "CC-BY-4.0"
}
```

```sh
python -m mapgen generate 52.0111 4.3575 -r 85 --city-model delft-source.json -o plaza.glb
```

La ruta del archivo se resuelve desde el manifiesto. Licencias admitidas: `CC-BY-4.0`, `CC0-1.0`, `DL-DE-ZERO-2.0` y `LicenseRef-swisstopo-OGD` (etiqueta local para los términos enlazados abajo). Conservar el crédito y los enlaces de licencia al distribuir derivados. El bloque `city_model` del JSON de salida muestra procedencia, CRS, rechazos y resultados por sólido válido. `spatial_only` indica coincidencia espacial, sin garantía de identidad ni de precisión topográfica.

## Alcance

- CityJSON con metadatos de CRS y transform opcional, incluidas colecciones de la API de 3DBAG. Building con cero o una BuildingPart, Solid 2.x de una envolvente con semántica de suelo, muro y cubierta. CityGML con Envelope, gml:id, lod2MultiSurface y polígonos embebidos con LinearRing y posList XYZ. Cuando hay un lod2Solid con polígonos embebidos, se usa esa envolvente por separado. Se clasifican las caras por sus normales exteriores, con umbral de 0,01 en la componente vertical para paredes. Los voladizos pueden afectar la huella de esta clasificación. Sin resolución de enlaces externos, partes múltiples ni interiores volumétricos.
- Coordenadas proyectadas en metros, orden este, norte, cota. Se transforma XY con pyproj. La cota debe estar en metros incluso cuando el CRS solo declare XY. Se resta el mínimo del suelo original, que puede ser negativo, y se apoya el sólido en el mínimo del terreno del perímetro. Sin transformación de datum vertical. Se conservan las coordenadas de la fuente sin estirar a la huella OSM.
- Caras planas dentro de 5 cm, triangulación en plano dominante, aristas emparejadas en sentidos opuestos, volumen firmado positivo hasta 1,25 veces área por altura, suelo de al menos 4 m² y altura entre 2 y 600 m. Son filtros conservadores, sin comprobación exhaustiva de autointersecciones 3D. Máximo de 2 000 triángulos por sólido y 100 000 importados por escena.
- Se exige IoU ≥ 0,80, distancia entre centroides ≤ 2 m y ningún rival válido con IoU > 0,15 en ambos sentidos. Se descartan recortes, tipologías protegidas, desnivel perimetral > 0,5 m y conflictos con altura explícita superiores al mayor de 2 m y 20 %. Los demás edificios siguen usando las alturas y geometría habituales. El ensayo fotográfico sigue desactivado.
- Se conservan los triángulos de la fuente. Los muros aproximadamente verticales reutilizan el material de fachada, las ventanas y la escala por piso del generador. Se omiten en medianeras detectadas, con `window=no` o al desactivar detalles. `facade=procedural`, `facade_triangles` y `windows_measured=false` identifican la aproximación. Las ventanas pueden cortarse en esquinas y hastiales. La cubierta usa un tono convencional. En estos edificios se excluye la caja de oclusión rectangular que podría tapar el espacio sobre los aleros. Esto puede aumentar el trabajo de dibujo en Godot.

## Prueba con datos públicos

Se usaron escenas de radio 85 m sobre main c0a1646, con terreno plano, sin fotos, sin detección y con las mismas vías etiquetadas de OSM por pareja. Se omiten relaciones OSM y las fuentes tienen distinta extensión. Los porcentajes de escena no estiman cobertura nacional.

| Lugar | Sólidos usados / edificios | IoU mediana | Triángulos importados | Triángulos totales antes → después | GLB en bytes | Segundos |
|---|---:|---:|---:|---:|---:|---:|
| Delft, Países Bajos | 44 / 156 | 0,99355 | 5 270 | 66 068 → 61 296 | 8 742 952 → 8 736 724 | 43,87 → 52,30 |
| Augsburgo, Alemania | 1 / 30 | 0,8984 | 60 | 73 574 → 73 263 | 10 136 036 → 10 015 504 | 44,95 → 25,93 |
| Zúrich, Suiza | 16 / 32 | 0,9434 | 1 796 | 48 935 → 44 949 | 7 678 908 → 7 748 520 | 38,75 → 43,52 |

Una ejecución local por variante con otras pruebas en paralelo, sin descarga ni render. La carga variable impide atribuir las diferencias de tiempo al adaptador. No son FPS. En Delft (EPSG:7415) hubo 58 candidatos y 44 referencias BAG concordantes tras el emparejamiento. OSM puede proceder del mismo catastro. En Augsburgo (UTM32 EPSG:25832, DHHN2016) se excluyeron 4 692 objetos fuera o cortados por el borde y cuatro de los cinco interiores por solape bajo. El único aceptado tiene un desplazamiento de centroide de 0,762 m, sin identificador común para verificar identidad.

### Control externo de Zúrich

En la muestra suiza (EPSG:2056, cotas LN02) las superficies temáticas por separado daban cero sólidos utilizables. Leyendo el lod2Solid de 2019 se obtuvieron 18 sólidos válidos de 119 objetos. Se descartaron 89 por límites, ocho multipartitos, uno incompleto y tres por problemas de suelo. De esos 18, uno tenía poco solape y otro quedó protegido o recortado. Los controles externos se consultaron después de generar la escena y no participan en la selección.

- **Identidad**. En 16 de 16 casos, la coordenada oficial del registro federal suizo (GWR) para el EGID de la fuente cayó dentro de una sola huella OSM y fue la elegida. Cero vecinos detectados. El identificador está compartido con el modelo. La comprobación espacial aporta evidencia adicional, sin asegurar independencia de todo el linaje catastral.
- **Cubierta**. Se comparó la cota de cada plano original con los retornos LiDAR de edificios (clase 6) de 2024, excluyendo los 35 cm del borde. Sobre 38 671 comparaciones, el error absoluto medio vertical fue 0,36 m ponderado por punto y 0,35 m dando igual peso a cada inmueble. Es una comparación del modelo georreferenciado en coordenadas originales, previa al anclaje al terreno del juego.
- **Altura**. Se tomó como referencia el percentil 99 del techo menos el percentil 10 de puntos de suelo (clase 2) dentro de la planta ampliada en 5 m, con al menos 30 observaciones por tipo. El MAE en los mismos 16 edificios bajó de 7,19 a 2,18 m. Mejoraron 11 y empeoraron cinco. Los 16 sólidos resultaron más altos que la referencia. El mínimo de la base del sólido puede estar enterrado. La pendiente, la elección de percentiles y los cinco años entre campañas también afectan la comparación. No se aplicó una corrección de altura.
- **Volumen**. El volumen firmado de la envolvente difirió del campo GWR Gvol en 458,93 m³ de media absoluta (37,3 % de media porcentual absoluta) sobre los 16 edificios. El registro declara SIA 416 (962) en 13 casos y norma desconocida (969) en tres. No se valida precisión volumétrica ni se estiman volúmenes de referencia multiplicando altura por planta.

La misma cámara ortográfica se fija en el centroide aceptado más cercano al origen. Se ocultan las mallas auxiliares de colisión y oclusión en ambos renders. En Zúrich la vía 288152476 pasó de 5,724 a 22,478 m frente a 20,761 m de referencia. La imagen muestra la decisión visual del generador y no constituye una medición.

| Antes | Después |
|---|---|
| ![Delft inicial](delftbefore.jpg) | ![Delft LoD2](delftafter.jpg) |
| ![Augsburgo inicial](augsburgbefore.jpg) | ![Augsburgo LoD2](augsburgafter.jpg) |
| ![Zúrich inicial](zurichbefore.jpg) | ![Zúrich LoD2](zurichafter.jpg) |

### Créditos y reproducción

Geometría reproyectada, triangulada, recoloreada y situada en terreno plano. [3DBAG](https://docs.3dbag.nl/en/copyright/) © 3D geoinformation research group and 3DGI y [Bayerische Vermessungsverwaltung](https://geodaten.bayern.de/opengeodata/OpenDataDetail.html?pn=lod2), ambos bajo [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Véanse los [metadatos bávaros](https://geodaten.bayern.de/opengeodata/json/opengeodata_datensaetze.json) y las [limitaciones de generalización](https://geodaten.bayern.de/odd/m/3/pdf/hinweise_daten_lod2_download.pdf). Datos de mapa © colaboradores de [OpenStreetMap, ODbL](https://www.openstreetmap.org/copyright).

Federal Office of Topography swisstopo, [swissBUILDINGS3D 3.0](https://www.swisstopo.admin.ch/en/landscape-model-swissbuildings3d-3-0-beta) y [swissSURFACE3D](https://www.swisstopo.admin.ch/en/height-model-swisssurface3d). Se usan descargas completas oficiales bajo [términos OGD con atribución obligatoria](https://www.swisstopo.admin.ch/en/terms-of-use-free-geodata-and-geoservices). STAC etiqueta la licencia como proprietary. Los términos específicos del proveedor permiten modificación y distribución con crédito. Control registral del [BFS, Registro Federal de Edificios y Viviendas](https://www.housing-stat.ch/), capa ch.bfs.gebaeude_wohnungs_register de geo.admin.ch.

Ejecutar desde la raíz con una carpeta de trabajo propia. La primera vez se descargan los datos públicos, incluido un GML de unos 83 MB y un ZIP suizo de 251 MB. La validación descarga además unos 155 MB de LiDAR y consulta el registro. Las fuentes cambian con el tiempo. Para repetir, conservar los archivos locales. El programa de prueba comprueba el recuento de triángulos y las posiciones finitas sin alturas negativas en las primitivas importadas del GLB.

```sh
python -m pytest -q tests/test_citymodel.py
work=$(mktemp -d)
python examples/citymodel/replay.py "$work"
pip install laspy lazrs
python examples/citymodel/validate.py "$work" > "$work/controls.json"
for site in delft augsburg zurich; do
  blender -b -t 3 -P examples/citymodel/render.py -- "$work/${site}before.glb" "$work/${site}after.glb"
done
mkdir "$work/check"
cp examples/citymodel/check.gd "$work/check/"
printf 'config_version=5\n[application]\nconfig/name="LoD2"\n' > "$work/check/project.godot"
godot --headless --path "$work/check" --script check.gd -- "$work"/*.glb
```

Godot 4.5.1 estable (f62fdbde1) cargó los seis GLB con GLTFDocument en modo headless. Se verificaron UV, textura de color y mapa de normales en las superficies de fachada LoD2, cinco en Delft, una en Augsburgo y siete en Zúrich. Los 61 sólidos recibieron al menos un triángulo de fachada procedural. No se ejecutó SMS2/Merval. En Augsburgo con fotos desactivadas, la copia limpia de main, la rama sin modelo y la rama con la fuente de Delft fuera de zona produjeron el mismo SHA-256 `7615298532d42eef9bc11010dfcdda31ad315e6e0db54d9936eba54ecfe1606f`.

SHA-256 de las fuentes LoD2 utilizadas

```text
0b3cfcf42ba8a7f390fbac6626cb7d15c93bb7e84581387268a3d450208e2b72  delft.city.json
02177802ad05996ab8bc637e4a3ceae356e7a8d0206985a75e97bdea890d14c3  augsburg.gml
ea9784ef0da5c96d57606dd6378e3bb9ad89787850b2057fc19c079e796bb359  zurich.zip
4e63984de2bd70632b6ddebd3a06de581b7edcb361d3ca14e0956746e5af546e  ch5.laz
```
