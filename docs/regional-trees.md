# Arbolado regional

[Revisión actual, comparativas y comprobación del gálibo](regional-trees-review.md)

```sh
mapgen generate 48.8565 2.3505 -r 105 --tree-inventory trees.csv --instancing -o plaza.glb
```

El mismo argumento sirve en `mapgen corridor`. Para leer instancias en Godot se requiere el complemento
de mapgen, en particular [gpu_instancing.gd](godot/addons/mapgen/gpu_instancing.gd). El CSV es opcional.
Debe contener árboles vivos, uno por fila, UTF-8 con cabecera, coordenadas WGS84 en grados y medidas en metros
o con sufijo explícito. La plantilla muestra una fila ficticia.

```csv
id,lat,lon,genus,species,height,circumference,diameter_crown,leaf_type,leaf_cycle,source,license
a1,0,0,Quillaja,Quillaja saponaria,8,95 cm,5,broadleaved,evergreen,Ejemplo,CC0-1.0
```

Se exigen `id,lat,lon,source,license`. Utiliza un identificador estable, una fuente con atribución
y una licencia comprobada del conjunto. Se admiten `CC0-1.0`, `CC-BY-4.0`, `ODbL-1.0` y `OGL-UK-3.0`.
El identificador de licencia declara el origen y no verifica los derechos del fichero. La ruta local se
omite del JSON. Al cambiar el contenido se invalida la caché del corredor. En mapas extensos conviene
recortar primero el fichero porque se lee una vez por tramo.

## Decisiones y trazabilidad

1. Dentro de cada recorte se conserva el primer registro de cada fuente e ID. Se asocia el punto OSM más cercano
   en un radio de 2 m, una vez por individuo, priorizando la pareja más próxima. Se usa la posición municipal.
   Solo se consulta el taxón del nodo asociado si el inventario carece de género y especie.
2. Cada fila de `trees` mantiene el formato histórico de cinco campos. La fila homóloga de `tree_evidence` explica
   `position` (inventory, osm, estimated), `context` y `basis` (point, stand, profile).
   `species` solo se copia de un binomio etiquetado en un individuo. Es una etiqueta declarada, sin validación
   taxonómica. Se abstiene ante listas o nombres incompletos. Los puntos estimados de hileras, polígonos y
   cobertura son posiciones de dibujo. El perfil no afirma un origen nativo ni determina la especie.
3. Se usa la celda climática del centro de la escena o tramo. Tienen prioridad `--climate` y el límite alpino.
   Sin celda se usa la aproximación previa. El JSON conserva el clima general de la escena. Para arbolado consultar
   `tree_habitat`, `tree_wild_mix` y `tree_planted_mix`. A partir de cinco puntos clasificados, sus frecuencias
   pesan junto a ocho observaciones equivalentes del perfil plantado. Los bosques conservan su mezcla silvestre
   y las etiquetas de `natural=wood` o `landuse=forest`. No se infiere que una palmera ornamental sea autóctona.
4. La altura y la copa medidas prevalecen con límites de escala. La palma de género Jubaea tiene fuste ancho y
   recto, corteza aclarada, frondas exteriores arqueadas e interiores erguidas. Las palmas de género desconocido
   conservan el modelo fino. Quillaja y Peumus conservan hoja y difieren en copa. Los caducos responden a
   `--date` según hemisferio. La selección de los demás modelos sigue las familias existentes.
5. Se descartan bases en superficies ocupadas, dentro de 3,6 m del eje ferroviario en superficie y sobre
   agua, edificios y calzadas, incluso al ocultar esas capas. Se limita la copa completa ante vías férreas.
   Puede sobresalir sobre otras superficies. Se reservan los puntos individuales antes de distribuir relleno.
   En `orchard`, `vineyard`, `farmland` y `greenhouse_horticulture` se suprimen copias inferidas si la
   parcela está en las entidades recibidas. Los frutales inventariados quedan en `trees`. Se retiran las instancias agrícolas
   Crop_orchard y Crop_orchard_far a menos de 3 m de cada árbol puntual. Aquí no se generan hileras agrícolas ni invernaderos.

### Configurar distribución

En `--rules` se puede añadir una lista ordenada. Gana el primer perfil que contiene el centro (oeste, sur,
este, norte) y coincide con el hábitat. Ambos filtros son opcionales. Se usan pesos positivos de familias,
con `shrub` reservado al monte. Ejemplo de formato con valores ficticios, sin atribución de especies.

```json
{"tree_regions":[{"bbox":[-75,-39,-70,-30],"habitat":"mediterranean","source":"Ejemplo","license":"CC0-1.0",
 "wild":{"broadleaf":4,"shrub":2},"planted":{"broadleaf":8,"palm":1,"conifer":1}}]}
```

### Datos y licencias

* El archivo `mapgen/koppen_1991_2020.tif` reproduce sin cambios `1991_2020/koppen_geiger_0p1.tif` de
  [Beck et al. (2023), Scientific Data 10, 724](https://doi.org/10.1038/s41597-023-02549-6),
  [datos](https://doi.org/10.6084/m9.figshare.21789074), [CC BY 4.0](https://www.gloh2o.org/koppen/).
  Resolución de 0,1°, insuficiente para microclimas. Los códigos se agrupan en perfiles de dibujo.
* Geometría © [colaboradores de OpenStreetMap](https://www.openstreetmap.org/copyright) y catastro
  [Les arbres, Ville de Paris](https://opendata.paris.fr/explore/assets/les-arbres/export/), ambos ODbL.
  Mantén atribución y revisa las obligaciones de compartir bases derivadas al redistribuir. El repositorio
  incluye el adaptador, sin copiar la base de París.
* Referencias morfológicas de Chile, sin redistribuir sus imágenes o bases. Véanse la
  [ficha de Jubaea chilensis](https://clasificacionespecies.mma.gob.cl/wp-content/uploads/2019/10/Jubaea_chilensis_14RCE_FINAL.pdf)
  y la [ficha de Peumus boldus](https://simbio.mma.gob.cl/Especies/VistaImpresion/7523).

## Medidas históricas de la primera versión (efe6ba3)

Comparación con `c0a1646`. Se usa la misma caché de nodos y vías OSM, sin relaciones multipolígono,
satélite, desnivel ni fotos de fachadas. Cada muestra abarca 210 × 210 m. El script de ejemplo prepara
una caché para la CLI real. Las fuentes en línea pueden cambiar. Ejecuta desde la rama de la revisión con
`mapgen` instalado en un entorno virtual, y un worktree de referencia en `/tmp/base-src`.

```sh
PYTHONPATH=/tmp/base-src python examples/regional_trees.py /tmp/inputs /tmp/base
python examples/regional_trees.py /tmp/inputs /tmp/blind
python examples/regional_trees.py /tmp/inputs /tmp/final --inventory
python examples/regional_tree_metrics.py /tmp/inputs/trees.csv /tmp/base /tmp/blind /tmp/final
godot --path docs/godot --rendering-method forward_plus --resolution 640x360 --audio-driver Dummy \
  --script ../../examples/regional_trees.gd -- /tmp/{base,final}/cl.glb /tmp/{base,final}/sg.glb /tmp/{base,final}/fr.glb
```

| Zona | Árboles/ha antes → después, sin arbustos | Especies declaradas por individuo | Altura de cabina, 3,1 m | Aérea |
|---|---:|---:|---|---|
| Santiago, Plaza de Armas | 18,37 → 18,37 | 27 de 81, incluidos 21 Jubaea chilensis | [antes](regional-trees/base-cl-cab.jpg) · [después](regional-trees/final-cl-cab.jpg) | [antes](regional-trees/base-cl-air.jpg) · [después](regional-trees/final-cl-air.jpg) |
| París, Hôtel de Ville | 33,79 → 54,88 | 183 de 242 | [antes](regional-trees/base-fr-cab.jpg) · [después](regional-trees/final-fr-cab.jpg) | [antes](regional-trees/base-fr-air.jpg) · [después](regional-trees/final-fr-air.jpg) |
| Singapur, Civic District | 0,91 → 0,91 | 0 de 4 | [antes](regional-trees/base-sg-cab.jpg) · [después](regional-trees/final-sg-cab.jpg) | [antes](regional-trees/base-sg-air.jpg) · [después](regional-trees/final-sg-air.jpg) |

En París se reservaron los 212 puntos municipales dentro del cuadrado y se compararon por distancia
uno a uno hasta 2 m. La base tenía 103 coincidencias (media 0,497 m). Sin pasar el inventario, la rama
conservó 89 (0,508 m), con 89/89 clases y 67/67 especies coincidentes entre las etiquetas comparables.
La pérdida de 14 coincidencias al aplicar exclusiones merece revisión de campo. OSM podría haber usado el mismo
catastro. Con el CSV se recuperan 199 posiciones (media 0,004 m por redondeo), 190/190 clases evaluables y
183/183 binomios reproducidos. Esto mide transferencia. Quedan 43 puntos OSM adicionales, posibles duplicados
más allá del umbral. No se calculó exactitud botánica en Chile o Singapur por falta de catastro independiente.

Las fotos de Commons se consultaron como referencia cualitativa, sin incorporarlas al modelo. Las vistas son
cámaras fijas a altura de cabina y aérea, sin correspondencia fotogramétrica ni recorrido en tren.
En [Santiago, Juanjimenezubeda2018](https://commons.wikimedia.org/wiki/File:Palma,_jubaea_chilensis,_plaza_de_armas,_santiago,_chile.jpg)
se aprecia la corona alta de la palma. El modelo mejora el grosor y las hojas centrales, aún muy regulares.
En [París, Chabe01](https://commons.wikimedia.org/wiki/File:For%C3%AAt_Urbaine_Place_H%C3%B4tel_Ville_Esplanade_Lib%C3%A9ration_-_Paris_IV_%28FR75%29_-_2025-07-14_-_1.jpg)
la plantación reciente tiene sotobosque más denso que en la escena. La
[vista del Padang de Yu Chu Chin](https://commons.wikimedia.org/wiki/File:Padang_viewed_from_CapitaSpring,_December_2026_%28028A0329%29.jpg)
muestra copas abundantes junto a la catedral. El recorte ciego de Singapur conserva muy pocos puntos.
Las tres referencias son CC BY-SA 4.0 y cubren ángulos y fechas diferentes.

### Presupuesto y rendimiento

Godot 4.5.1 Forward+, Vulkan llvmpipe, 640 × 360, tres fotogramas de preparación y cinco medidos.
[Registro](regional-trees/godot.txt). Se mide la escena completa. Los tiempos en CPU compartida incluyen
compilación de shaders y varían mucho. No permiten deducir los FPS en una GPU de juego.

| Cabina | Llamadas antes → después | Primitivas antes → después | Memoria de vídeo después (MB) | ms por cuadro antes → después |
|---|---:|---:|---:|---:|
| Santiago | 176 → 178 | 104173 → 108654 | 171,4 | 200,4 → 210,2 |
| París | 218 → 225 | 193338 → 254391 | 152,8 | 379,0 → 209,8 |
| Singapur | 119 → 119 | 41387 → 41153 | 127,1 | 125,8 → 113,6 |

Para revisar estas muestras se fijan como límites de regresión 240 llamadas, 260 mil primitivas y 180 MB
en cabina. Son referencias de QA para estos recortes, sin garantía en mapas más grandes.
Se mantienen el atlas de hojas recortadas y los materiales PBR compartidos. La palma gruesa usa como máximo
1024 triángulos en primer plano. Con `--tiles` o corredor, el LOD lejano agrupa las copas y troncos en
una superficie opaca por tesela, 14 triángulos por árbol sin arbustos ni colisión. Para limitar carga,
usar `--max-trees` (6000 por omisión, incluidos arbustos), teselas e instancias.
