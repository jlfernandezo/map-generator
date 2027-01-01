# Tour Swiss Life, Lyon · ensayo de panorámicas

El preproceso `mapgen.office_survey` recibe un extracto OSM, un catálogo STAC de Panoramax y un punto interior del edificio. El punto selecciona el polígono. No se decide el diseño por nombre, país, identificador o coordenadas. La salida para el generador se vincula al identificador que devuelve esa búsqueda. [Reglas generadas](FR.rules.json) y [mediciones, incluidas las negativas](FR.report.json).

## Qué aporta cada fuente

* [OSM](https://www.openstreetmap.org/way/62339403) registra la huella con la hendidura central, 82 m, 21 niveles, vidrio gris y cubierta plana. No aporta secciones de altura de la torre. Se mantiene la extrusión y se conserva como edificio separado la pieza acristalada de un piso adosada al sur. El algoritmo no crea pisos ni alturas a partir de la frecuencia visual.
* [Panoramax, toma de ajuste](https://panoramax-storage-public-fast.s3.gra.perf.cloud.ovh.net/derivates/96/3e/20/4f/a5f0-477d-a79c-58a7efe0099c/sd.jpg) y [otra secuencia de control](https://panoramax-storage-public-fast.s3.gra.perf.cloud.ovh.net/derivates/9f/bc/17/c8/1bc0-4965-b9a9-8540cd1b4066/sd.jpg). Grand Lyon, 12 de abril de 2023, [Licence Ouverte 2.0](https://alliance.numerique.gouv.fr/licence-ouverte-open-licence/). Solo se enlazan los originales. Los demás créditos y licencias constan por imagen en el [índice de cámaras](FR.catalogue.json).
* Se estima el paso de montantes del frente sur. La sección metálica de los perfiles es una hipótesis de representación. Las fotos no certifican su acabado, color, sección ni espesor. El detalle de azotea, interiores, puertas y frentes restantes sigue aproximado.

A la izquierda, generación sin medidas fotográficas. A la derecha, generación con la salida automática. Misma cámara y luz en ambas. La cámara de calle mira hacia arriba cerca de la posición de la toma de ajuste. La vista alta permite comprobar que el análisis no altera el volumen.

![Vista de calle](FR.0.jpg)
![Vista superior](FR.1.jpg)

## Método y límites

De 362 registros en el [área de consulta](https://api.panoramax.xyz/api/search?bbox=4.85748,45.76239,4.85912,45.76345&limit=500), 34 panorámicas pasan el filtro geométrico y de resolución. El análisis comprueba la orientación y la línea de visión con las huellas próximas. Admite una arista visible de al menos el 75 % de un tramo colineal si el resto está tapado. Rectifica tres franjas sobre el plano de la fachada entre 8 y 34 m sobre la cámara, limitado por la altura cartografiada. Suma magnitudes espectrales por fila para tolerar desplazamientos. Exige dos franjas concordantes y tres cámaras distintas, con separación y dispersión acotadas.

La primera secuencia cronológica aporta cuatro imágenes. Tres producen señal suficiente. Su mediana extrapolada da 23 repeticiones sobre 16,20 m. La coincidencia por orientación y ancho permite transferirla al segundo panel sur, de 15,74 m. Este número representa una periodicidad, no un recuento certificado de ventanas.

Las demás secuencias no votan. Solo 5 de sus 30 fotos permiten comparar el mismo azimut y un ancho compatible. La diferencia absoluta media es de 1,27 ciclos frente a la predicción de 23. Cuatro de esas cinco lecturas son del panel contiguo y comparten sesión de captura. Las demás 25 siguen sin señal comparable. Durante el desarrollo se inspeccionaron vistas de la zona, incluidas secuencias de control. Esta es una comprobación de consistencia entre secuencias y no un ensayo ciego. Las tomas adicionales que no se habían inspeccionado no aportaron una lectura fiable. No se generaliza esta cifra a otros edificios.

## Repetición

`FR.json.gz` deriva de [OpenStreetMap](https://www.openstreetmap.org/copyright), © colaboradores, ODbL 1.0, mediante `extract.py` sobre la caja 4.851,45.757,4.859,45.764. La opción de catálogo completo vuelve a seleccionar las cámaras. El índice reducido conserva solo las que pasaron el filtro, con SHA-256 de cada archivo. Las imágenes se usan localmente para medir. Si se altera un archivo se rechaza. Si no hay consenso, la salida no impone una modulación.

```sh
export PYTHONPATH=.
d=examples/offices/sites
python -m mapgen.office_survey "$d/FR.json.gz" "$d/FR.catalogue.json" 45.76291 4.8584 \
  --cache-dir /tmp/frcache --report /tmp/report.json > /tmp/rules.json
cmp /tmp/rules.json "$d/FR.rules.json"
cmp /tmp/report.json "$d/FR.report.json"
python -c 'from examples.offices.sites.district import Path, export
for folder, args in [("/tmp/frn", []), ("/tmp/fry", ["--rules", "/tmp/rules.json"])]:
    assert not export("FR", Path(folder), ["--cache-dir", "/tmp/officecache", *args], centre=(45.76291, 4.8584), radius=67, profile=False)'
blender -b -t 3 -P "$d/render.py" -- /tmp/frn /tmp/fry
godot --headless --script examples/offices/check.gd -- /tmp/frn/FR.glb /tmp/fry/FR.glb
python -m pytest -q tests/test_office_survey.py tests/test_office_sites.py tests/test_offices.py
```

Se usa la misma CLI y el mismo simulador de red que en [los controles de barrio](README.md). Se desactiva una segunda búsqueda en vivo de fotos durante la generación para aislar la intervención. Se puede reutilizar el JSON generado en `mapgen generate` mediante `--rules`.

El GLB de control y el revisado cargaron en Godot 4.7.2 headless. Los dos tienen 146 superficies. La escena pasó de 73 969 a 74 497 triángulos por los 44 perfiles de dos paños. Sigue un aviso de vereda ocupada por otro edificio (OSM 549823957). No se midió tiempo de GPU.
