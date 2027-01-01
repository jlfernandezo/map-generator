# Sólidos georreferenciados por edificio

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

La ruta del archivo se resuelve desde el manifiesto. Licencias admitidas: `CC-BY-4.0`, `CC0-1.0`, `DL-DE-ZERO-2.0`. Conservar el crédito y los enlaces de licencia al distribuir derivados. El bloque `city_model` del JSON de salida muestra procedencia, CRS, rechazos y resultados por sólido válido. `spatial_only` indica coincidencia espacial, sin garantía de identidad ni de precisión topográfica.

## Alcance

- CityJSON con metadatos de CRS y transform opcional, incluidas colecciones de la API de 3DBAG. Building con cero o una BuildingPart, Solid 2.x de una envolvente con semántica de suelo, muro y cubierta. CityGML con Envelope, gml:id, lod2MultiSurface y polígonos embebidos con LinearRing y posList XYZ. Sin resolución de enlaces externos, partes múltiples ni interiores volumétricos.
- Coordenadas proyectadas en metros, orden este, norte, cota. Se transforma XY con pyproj. La cota debe estar en metros incluso cuando el CRS solo declare XY. Se resta el mínimo del suelo original, que puede ser negativo, y se apoya el sólido en el mínimo del terreno del perímetro. Sin transformación de datum vertical. Se conservan las coordenadas de la fuente sin estirar a la huella OSM.
- Caras planas dentro de 5 cm, triangulación en plano dominante, aristas emparejadas en sentidos opuestos, volumen firmado positivo hasta 1,25 veces área por altura, suelo de al menos 4 m² y altura entre 2 y 600 m. Son filtros conservadores, sin comprobación exhaustiva de autointersecciones 3D. Máximo de 2 000 triángulos por sólido y 100 000 importados por escena.
- Se exige IoU ≥ 0,80, distancia entre centroides ≤ 2 m y ningún rival válido con IoU > 0,15 en ambos sentidos. Se descartan recortes, tipologías protegidas, desnivel perimetral > 0,5 m y conflictos con altura explícita superiores al mayor de 2 m y 20 %. Los demás edificios siguen usando las alturas y geometría habituales. El ensayo fotográfico sigue desactivado.
- El adaptador sustituye la envolvente completa. Mantiene la paleta de muros del generador y usa un tono convencional de cubierta. No agrega ventanas, letreros ni surtidores deducidos sobre esos sólidos. La comparación evalúa geometría, y la pérdida de detalle de fachada es visible.

## Prueba con datos públicos

Se usaron escenas de radio 85 m con terreno plano, sin fotos, sin modelos de detección y con las mismas vías etiquetadas de OSM por pareja. La muestra omite relaciones OSM y las fuentes tienen distinta extensión. Los porcentajes de escena no estiman cobertura nacional.

| Lugar | Sólidos usados / edificios | IoU mediana | Triángulos importados | Triángulos totales antes → después | GLB en bytes | Segundos |
|---|---:|---:|---:|---:|---:|---:|
| Delft, Países Bajos | 44 / 156 | 0,99355 | 5 270 | 65 920 → 61 764 | 8 724 456 → 8 716 992 | 19,53 → 18,62 |
| Augsburgo, Alemania | 1 / 30 | 0,8984 | 60 | 73 716 → 73 415 | 10 069 712 → 9 694 476 | 16,89 → 19,42 |

Una ejecución local por variante, sin descarga ni render. No son FPS. En Delft (EPSG:7415), de 58 candidatos se excluyeron tres por calidad, uno multipartito, cinco por solape bajo, tres protegidos o recortados y dos ambiguos. Los 44 aceptados coinciden con ref:bag al comprobarlo después. OSM puede proceder del mismo catastro, así que falta una medición independiente. En Augsburgo (UTM32 EPSG:25832, DHHN2016) se excluyeron 4 692 objetos fuera o cortados por el borde y cuatro de los cinco interiores por solape bajo. El único aceptado tiene un desplazamiento de centroide de 0,762 m, sin identificador común para verificar identidad. Se desconoce el error absoluto de alturas.

La cámara ortográfica se fija sobre el centroide aceptado más cercano al origen y se reutiliza en ambas imágenes. En Delft, vía 254136396, la altura pasó de 19,688 a 14,779 m y el volumen importado es 1 253,09 m³. En Augsburgo, vía 91215683, pasó de 14,36 a 24,07 m con 5 981,48 m³.

| Antes | Después |
|---|---|
| ![Delft inicial](delftbefore.jpg) | ![Delft LoD2](delftafter.jpg) |
| ![Augsburgo inicial](augsburgbefore.jpg) | ![Augsburgo LoD2](augsburgafter.jpg) |

### Créditos y reproducción

Geometría reproyectada, triangulada, recoloreada y situada en terreno plano. [3DBAG](https://docs.3dbag.nl/en/copyright/) © 3D geoinformation research group and 3DGI y [Bayerische Vermessungsverwaltung](https://geodaten.bayern.de/opengeodata/OpenDataDetail.html?pn=lod2), ambos bajo [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Véanse los [metadatos bávaros](https://geodaten.bayern.de/opengeodata/json/opengeodata_datensaetze.json) y las [limitaciones de generalización](https://geodaten.bayern.de/odd/m/3/pdf/hinweise_daten_lod2_download.pdf). Datos de mapa © colaboradores de [OpenStreetMap, ODbL](https://www.openstreetmap.org/copyright).

Ejecutar desde la raíz con una carpeta de trabajo propia. La primera vez se descargan los datos públicos, incluido un GML de unos 83 MB. Las fuentes cambian con el tiempo. Para repetir, conservar los archivos locales. El programa de prueba comprueba el recuento de triángulos y las posiciones finitas sin alturas negativas en las primitivas importadas del GLB.

```sh
python -m pytest -q tests/test_citymodel.py
work=$(mktemp -d)
python examples/citymodel/replay.py "$work"
for site in delft augsburg; do
  blender -b -t 3 -P examples/citymodel/render.py -- "$work/${site}before.glb" "$work/${site}after.glb"
done
mkdir "$work/check"
cp examples/citymodel/check.gd "$work/check/"
printf 'config_version=5\n[application]\nconfig/name="LoD2"\n' > "$work/check/project.godot"
godot --headless --path "$work/check" --script check.gd -- "$work"/*.glb
```

Godot 4.7.2 cargó ambas parejas, con 37 mallas en Delft y 59 en Augsburgo en cada variante. Al usar el manifiesto neerlandés en Augsburgo, el GLB coincidió byte por byte con la base. El control de entrada de fotos conservó su SHA-256 anterior.

SHA-256 de las fuentes LoD2 utilizadas

```text
0b3cfcf42ba8a7f390fbac6626cb7d15c93bb7e84581387268a3d450208e2b72  delft.city.json
02177802ad05996ab8bc637e4a3ceae356e7a8d0206985a75e97bdea890d14c3  augsburg.gml
```
