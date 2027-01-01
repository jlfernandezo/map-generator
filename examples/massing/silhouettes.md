# Control de siluetas y vigencia de las fuentes

## 800 Columbia, Seattle

**Se conserva OSM.** El [contorno 1034704532](https://www.openstreetmap.org/way/1034704532) cubre 1336 m². Las cuatro piezas indican 4,57, 14,63, 91,44 y 103,63 m, con 22 niveles en la parte superior. Son etiquetas sin medición verificada.

* La fecha GPS de los retornos dentro de la huella del [levantamiento USGS King County](https://s3-us-west-2.amazonaws.com/usgs-lidar-public/WA_KingCo_1_2021/ept.json) corresponde al 14 de abril de 2021 UTC. Las pasadas 538 y 539 alcanzan máximos de 62,39 y 62,52 m sobre el suelo local estimado. Ni siquiera los máximos alcanzan las cotas superiores. Los retornos pueden incluir objetos ajenos al tejado.
* El [permiso municipal 6319280-PH](https://data.seattle.gov/resource/76t5-zqzr.json?permitnum=6319280-PH) para 271 viviendas en 800 Columbia St fue emitido el 5 de marzo de 2019 y consta completado el 30 de mayo de 2024. Las dos pasadas se produjeron en ese intervalo. El punto de dirección cae fuera de la huella. El [anuncio del promotor](https://danielsre.com/media/news/news/2019/2019-09-05-The-Registry-Daniels-Starts-Construction-of-31-Story-Tower.pdf) describe 31 pisos y espacio abierto en dos niveles. Es una propuesta y no permite asignar cotas a las piezas construidas.
* La [huella municipal de 2023](https://services.arcgis.com/ZOyb2t4B0UYuYNYH/arcgis/rest/services/Building_Outlines_2023/FeatureServer/0/query?geometry=-122.327135217,47.607011061&geometryType=esriGeometryPoint&inSR=4326&outSR=4326&outFields=*&f=geojson), OBJECTID 114320, cubre 2582 m² y su IoU con la planta de OSM es 0,502. No incluye elevaciones por terraza.

No hay una fuente posterior al cierre del permiso que permita separar los cuerpos con la misma planta y cotas contrastables. El MAE de 55,28 m mide el conflicto con la captura anterior, no la precisión del edificio terminado. El motor rechaza el ajuste con las reglas generales. No usa el nombre, coordenadas o fecha del proyecto para decidir. El GLB de la CLI y las dos capturas PNG de Godot son idénticos byte a byte con y sin las muestras.

![800 Columbia con OSM a la izquierda y levantamiento activado a la derecha](columbia.control.jpg)

## Proyección de los cinco controles

Se comparan las alturas de las mismas celdas de validación del [control inicial](bands.md). Para cada eje de 0 a 165° en pasos de 15°, se agrupan las proyecciones horizontales en franjas de un metro y se compara el perfil máximo de cada franja. La IoU divide la suma de mínimos por la suma de máximos. Solo se puntúan columnas observadas. Esta prueba no mide huecos, fachada ni equipamiento. [Valores por ángulo y banda](silhouettes.json).

En b441762 la reducción de 168 a 167,07 m de Interchem empeoraba las doce proyecciones. World Apparel Center empeoraba una. Ahora se conserva la altura métrica sin procedencia conocida si su diferencia con la lectura está dentro del margen relativo de consenso de cubierta (1,8 %). Las lecturas quedan separadas de las cotas utilizadas. La regla conserva los 153 m superiores de World Apparel Center y mantiene las terrazas a 46,87 y 46,84 m. Se usa esta cohorte como regresión tras detectar el problema. Ya no constituye una prueba ciega de la regla nueva.

| Edificio | IoU media OSM → actual | MAE de celdas OSM → actual, m | Triángulos OSM → actual | Llamadas |
|---|---:|---:|---:|---:|
| 800 Columbia | 0,3025 → 0,3025 | 55,28 → 55,28 | 3872 → 3872 | 7 |
| M Street | 0,9299 → 0,9299 | 4,56 → 4,56 | 4857 → 4857 | 7 |
| Salesforce Tower | 0,9608 → 0,9608 | 9,73 → 9,73 | 3863 → 3863 | 5 |
| Interchem | 0,9684 → 0,9686 | 7,29 → 7,26 | 4127 → 4163 | 7 |
| World Apparel Center | 0,9762 → 0,9859 | 5,32 → 2,71 | 3959 → 3981 | 7 |

Ninguna de las 60 proyecciones empeoró respecto a OSM. El MAE de celdas de los dos últimos casos es mayor que en b441762 (6,86 y 2,41 m). Las capturas se hicieron en Godot 4.5.1 Forward+ con Vulkan llvmpipe, dos cámaras fijas por GLB, 680 × 680. Incluyen terreno neutro. Se redujeron para el montaje.

![Interchem, OSM y ajuste](interchem.control.jpg)
![World Apparel Center, OSM y ajuste](apparel.control.jpg)

## Reproducción

Seguir los requisitos de [bandas](bands.md). El descargador conserva el campo GpsTime. Usar extracciones nuevas para este ensayo. Desde la raíz en Bash:

```bash
export PYTHONPATH=.
mkdir -p /tmp/control
for k in columbia mstreet salesforce interchem apparel; do
  python examples/massing/download_lidar.py /tmp/control/$k.npy "$k"
done
python examples/massing/check_silhouettes.py /tmp/control
python - <<'PY'
from pathlib import Path
from examples.massing.export import export
folder = Path("/tmp/control")
for key in ("columbia","mstreet","salesforce","interchem","apparel"):
    export(key,folder/"osm")
    export(key,folder/"survey",["--rules",str(folder/(key+".rules.json"))])
PY
cmp /tmp/control/{osm,survey}/columbia.glb
godot --path /tmp/gproject --rendering-method forward_plus --audio-driver Dummy --resolution 680x680 --script "$PWD/examples/massing/check.gd" -- /tmp/control/{osm,survey}/*.glb
```

## Integración temporal

En un worktree separado se aplicaron los cambios locales de #41 (98bfec9) y #28 (a9bc8c0). Se resolvieron conflictos en scene.py y photos.py preservando los candidatos residenciales, las rutas especializadas, el contrato fotográfico de #41 y la prioridad de los sólidos aceptados antes de las bandas. Pasaron 93 pruebas de casas, volúmenes e importación. Las ramas externas permanecen intactas.

El [ensayo sintético por CLI](check_lod2.py) se ejecuta en esa combinación. #41 protege los contornos con varias partes incluso después del agrupamiento. El edificio de 7 m pasa a 6,4 m con las muestras y sigue a 6,4 m al solicitar CityJSON, con `protected_or_clipped` y GLB idéntico. Al dejar un solo contorno elegible se importa el sólido con sus cotas 0, 3 y 6 m sin duplicarlo. Esta distinción sustituye la expectativa del ensayo sobre 454b2f0.
