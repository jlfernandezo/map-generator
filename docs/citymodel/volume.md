# Volumen del sólido y altura sobre el terreno

[Control de desnivel y migración de manifiestos](relief.md)

El valor original de **37,29 %** se mantiene como discrepancia entre el volumen íntegro y el registro federal suizo en los 16 edificios. Se encontró una causa geométrica concreta. La base artificial de swissBUILDINGS3D se estaba apoyando sobre el terreno como si correspondiera al nivel de calle. El corte opcional mejora las medidas agregadas, con excepciones importantes.

## Qué se está midiendo

- El [catálogo federal del GWR, pp. 72–74](https://www.gwr.admin.ch/files/881-2200.pdf#page=72) define GVOL como volumen real cubierto y cerrado por todos sus lados. Admite otros métodos cuando se desconoce. De los 16 originales, 13 indican SIA 416 (962) y tres indican norma desconocida (969). Los 16 declaran «otra fuente» (859). El campo no identifica el método concreto de cada medición.
- Según la [guía de aplicación de SIA 416](https://www.energieag.ch/userdata/files/Merkblatt_Volumenberechnung_nach_SIA_416.pdf), el volumen geométrico bruto incluye construcción y espacios cerrados como sótanos y bajo cubierta, aun sin calefacción. Quedan fuera los vuelos abiertos y las cimentaciones especiales. No es un volumen exclusivamente sobre rasante, ni una altura al alero multiplicada por la planta. No se puede verificar la profundidad de cada sótano con estos datos.
- [swisstopo, presentación técnica, pp. 9 y 22](https://www.swisstopo.admin.ch/dam/de/sd-web/soHQCQXhr5Kb/Kolloquium_swissBUILDINGS3D_20250425.pdf#page=9) documenta una base de modelado 3 m bajo terreno. No representa sótanos medidos. En los 16 casos, la distancia entre la base y el atributo GELAENDEPUNKT varía entre 3,14 y 6,93 m. No se restó una constante. El máximo de los vértices de cubierta mide la parte superior de la envolvente. En las comparaciones LiDAR se mantuvo el P99, que puede diferir del máximo o del alero.
- La malla suiza y el modelo de terreno usan LV95 (EPSG:2056) y alturas LN02 (EPSG:5728), metros. Se usó el datum vertical declarado por los productos. La transformación de Map Generator cambia XY, sin convertir Z. El cambio relativo máximo de volumen al volver a coordenadas nativas fue 0,063 % en Suiza, 0,152 % en Delft y 0,046 % en Augsburgo, redondeando hacia arriba.
- En las 67 envolventes completas aceptadas, el volumen firmado por tetraedros, la integral vertical de Z sobre las proyecciones orientadas de los triángulos y Manifold coincidieron a menos de 0,000001 m³. Se comprobaron aristas opuestas, una sola componente y aceptación por Manifold. Estas comprobaciones no certifican toda posible autointersección. En Delft, para los 44 emparejamientos en coordenadas nativas, el error porcentual absoluto medio frente a b3_volume_lod22 fue 0,0085 %. Es un control del importador con la propia fuente.

## Resultados sobre los mismos edificios

[Protocolo fijado antes de evaluar la reserva](protocol.md). Se usó el [terreno swissALTI3D de 2019](https://data.geo.admin.ch/ch.swisstopo.swissalti3d/swissalti3d_2019_2683-1247/swissalti3d_2019_2683-1247_0.5_2056_5728.tif) de 0,5 m para el corte. Se reservó swissSURFACE3D 2024 para la comprobación. Ambos productos provienen del Federal Office of Topography swisstopo, bajo [términos OGD](https://www.swisstopo.admin.ch/en/terms-of-use-free-geodata-and-geoservices). La reserva es otra zona de la misma tesela y campaña. No demuestra transferencia a otro país. Se mantuvieron 16/32 edificios en la zona original y 6/20 en la reserva. Los 22 EGID son distintos y el punto GWR de cada uno cayó en su única huella OSM correspondiente.

| Zona | Medida | Sólido íntegro | Corte opcional |
|---|---|---:|---:|
| Original, 16 | MAE altura LiDAR | 2,18 m | 1,25 m |
| Reserva, 6 | MAE altura LiDAR | 3,60 m | 2,84 m |
| Original | MAE volumen parcial LiDAR | 280,54 m³ | 42,89 m³ |
| Reserva | MAE volumen parcial LiDAR | 410,61 m³ | 192,67 m³ |
| Original | Diferencia absoluta media GVOL | 458,93 m³ | 237,30 m³ |
| Reserva | Diferencia absoluta media GVOL | 1 455,84 m³ | 1 186,92 m³ |
| Original | Media de diferencias absolutas divididas por GVOL | 37,29 % | 20,77 % |
| Reserva | Media de diferencias absolutas divididas por GVOL | 57,89 % | 35,27 % |

La comparación de columnas usa retornos de cubierta a más de 35 cm del borde. Se promedian alturas en celdas comunes de 1 m y se multiplican por el área de intersección de cada celda con el interior. Se cubrieron 1 655,79 de 1 660,34 m² y 1 143,90 de 1 144,90 m² respectivamente. Es una aproximación sobre una base horizontal, sin descontar huecos bajo voladizos. La altura de referencia usa P99 de techo menos P10 de suelo en planta ampliada 5 m. Las diferencias de GVOL conservan el denominador registral y todos los casos. El corte horizontal tampoco reproduce el volumen bruto SIA 416.

### Los cinco casos que habían empeorado

Error absoluto de altura en metros respecto del mismo LiDAR de 2024. Las vías se muestran solo para auditar el resultado.

| Vía OSM | Procedural | Íntegro | Corte |
|---|---:|---:|---:|
| 288353547 | 1,93 | 2,28 | 0,06 |
| 78521310 | 0,32 | 3,89 | 1,10 |
| 88860167 | 0,22 | 2,38 | 0,48 |
| 288152474 | 0,28 | 3,84 | 1,91 |
| 53305531 | 2,02 | 4,81 | 2,15 |

Los cinco mejoraron frente al sólido íntegro y solo el primero superó la estimación procedural. En total mejoraron 11 de 16 frente al íntegro y empeoraron cinco. En la reserva mejoraron cuatro, uno empeoró y otro quedó intacto. En la vía 314955482 el P95 de cubierta es 431,02 m y el P99 salta a 444,10 m, frente a un máximo modelado de 430,67 m. Se conserva el error de 13,54 m tras el corte. Se desconoce si se debe a otro objeto, un cambio temporal o geometría ausente. En la vía 167403911 la cota de corte no estaba dentro de los muros. Se conservó el sólido anterior, incluido en todas las medias.

## Uso y pruebas

El generador conserva la interfaz y el resultado anterior si no se solicita el corte. Con `pip install -e '.[cityterrain]'` y `--city-model`, añadir al manifiesto solo para sólidos con base artificial documentada. Sustituir el archivo y la URL por los del producto local.

```json
{
  "vertical_crs": "EPSG:5728",
  "terrain": {
    "file": "terrain.tif",
    "artificial_base": true,
    "base_reference": "https://www.swisstopo.admin.ch/dam/de/sd-web/soHQCQXhr5Kb/Kolloquium_swissBUILDINGS3D_20250425.pdf#page=9",
    "strict_relief": false,
    "source": "Federal Office of Topography swisstopo",
    "license": "LicenseRef-swisstopo-OGD",
    "url": "https://data.geo.admin.ch/ch.swisstopo.swissalti3d/swissalti3d_2019_2683-1247/swissalti3d_2019_2683-1247_0.5_2056_5728.tif",
    "vertical_crs": "EPSG:5728"
  }
}
```

Se admite un GeoTIFF flotante PixelIsArea orientado al norte, resolución de 0,05 a 2 m, misma licencia y CRS métricos compatibles. Si falta la etiqueta vertical se confía en la declaración del manifiesto. Se usa P10 en el anillo exterior de 5 m, al menos 30 píxeles y cobertura completa. Se corta el sólido y se cierra la base sin tocar la cubierta. Un fallo del terreno mantiene el LoD2 anterior. Se informan terrain_error o terrain_rejection y los valores originales source_height_m, source_volume_m3 y source_ground_m. El coste de cerrar el corte pasó de 1 796 a 2 268 triángulos importados en la zona original y de 600 a 760 en la reserva. Se conserva el presupuesto de la escena.

```sh
pip install -e '.[cityterrain]' laspy lazrs
work=$(mktemp -d)
python examples/citymodel/terrain_check.py "$work"
python examples/citymodel/audit_volume.py "$work/original" zurich
python examples/citymodel/audit_volume.py "$work/reserve" zurich
python examples/citymodel/replay.py "$work" delft augsburg
python examples/citymodel/audit_volume.py "$work" delft augsburg
python -m pytest -q tests/test_citymodel.py
```

Los archivos controls.json conservan el detalle por edificio. Véanse los [créditos y prueba de Godot](README.md). SHA-256 del GeoTIFF usado `fc54dec3bfc81f47b9d93bac511e18a04d04270832792829222a655ba06fa990`. Godot 4.5.1 abrió los pares originales y reservados, Delft y el caso con datum incompatible. Este último produjo un GLB idéntico al de Zúrich sin corte. Delft sin terreno también coincidió byte por byte con 6f8383d.
