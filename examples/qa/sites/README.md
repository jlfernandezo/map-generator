# Dos tramos reales en Godot 4.5.1

Esta prueba diferencial compara dos propuestas independientes con la misma base.
No requiere fusionarlas. Cada generación usa el código Python del árbol indicado
y cada render copia su complemento en un proyecto temporal. Usa solo árboles de
confianza. Desde la raíz, con los [requisitos del harness](../README.md),
Git, Bash, Vulkan y pantalla disponibles, ejecuta lo siguiente en un clon que
contenga estos commits. La primera ejecución consulta dos teselas públicas.

```bash
git fetch origin refs/pull/45/head refs/pull/46/head
trees=$(mktemp -d)
git worktree add --detach "$trees/base" c0a1646435fb3512a4e8a44e204f35c8d63f5713
git worktree add --detach "$trees/agua" 1accaee75a8b25496c2ad3f5d1891d6046b741e6
git worktree add --detach "$trees/pbr" 3f167889ec0253d80d799a0ade4e1a523ae93113
bash examples/qa/compare_cities.sh "$trees/base" "$trees/agua" "$trees/pbr" output/cities
QA_CITIES="$PWD/output/cities" QA_RENDER=1 pytest -q examples/qa/test_regressions.py
```

Para una segunda generación sin red, copia la carpeta `dem` a una caché
local y reutiliza la de la primera generación con `city.py` en un destino hermano
nuevo. Cada tesela se valida por SHA-256. Para aislar geometría y materiales
sin iniciar Vulkan, tras generar puedes ejecutar, por ejemplo,

```bash
python examples/qa/run.py check output/check-val --plan output/cities/val.json \
    --addon "$trees/agua/docs/godot/addons/mapgen" \
    --glb output/cities/1accaee-val/map.glb
```

## Protocolo de revisión

1. Comprueba el SHA de cada checkout, el controlador y las versiones. Aquí se
   usó Python 3.12.14, NumPy 2.6.0, Shapely 2.2.0, Pillow 13.0.0, Godot
   4.5.1 estable y Vulkan Forward+ con Mesa llvmpipe LLVM 19.1.7. La cámara
   avanza 100 m desde reposo a 60 km/h en 12 s con aceleración constante.
   En los segundos 0, 6 y 12 interpola el perfil construido de la vía base
   con ojos a 2,30 m sobre el riel y objetivo 22 m más adelante. Se congela
   ese guion para evaluar la propuesta. Los dos controles de cámara fija
   aíslan movimiento normal en la misma escena. El tramo no simula frenado,
   dinámica de tren, tiempos de estación o colisiones de SMS2/Merval.
2. Abre `audit.json` del candidato. Primero comprueba `samples[].repeat`
   frente a la primera pasada del mismo GLB. Luego revisa `differences` entre
   builds, las parejas de PNG y los *-diff de `first/`. El tráfico real del
   complemento avanza por pasos de 1/60 s. Cada pose exige el mismo tick y
   las mismas posiciones de vehículos. El shader anterior a #45 recibe el
   tiempo explícito en lugar de TIME únicamente en la copia temporal.
   Compara instantes iguales sin máscaras. Se usan los mismos umbrales RGB
   que en la prueba sintética. El control 0→12 s mide movimiento y se
   registra aparte. Si falla una ejecución individual, mira su `review.json`
   antes de comparar.
3. Revisa cualquier cambio fuera del alcance previsto. Se comparan bytes de
   posiciones e índices de mallas MapGen por nombre y el CSV del riel, además
   de contar materiales usados con normal, AO y metal-rugosidad. Comprueba
   transformaciones, UV, identidad y apariencia a ojo. El recuento de
   triángulos corresponde a MeshInstance3D visibles en el árbol, sin
   multiplicar MultiMeshes. Las 90 sondas de gálibo cubren tres alturas y
   tres desplazamientos laterales en segmentos de 10 m. Las tres de visión
   siguen la mirada. En esta prueba urbana no se aplica el umbral de suelo
   plano ni se certifican cruces fuera del trayecto.
4. Lee todos los hallazgos de `samples[].quality`, aunque `problems` esté
   vacío. Un cambio en esos hallazgos requiere revisión. Conserva los dos
   originales y la decisión humana con la referencia aprobada.

## Resultados de referencia

| Comparación | Base c0a1646 | Propuesta |
|---|---|---|
| [Valparaíso, #45](report/val.json), costa a 12 s | ![Base](report/c0a1646-val.png) | ![Oleaje](report/1accaee-val.png) |
| [Santiago, #46](report/scl.json), cabina a 0 s | ![Base](report/c0a1646-scl.png) | ![PBR](report/3f16788-scl.png) |

- **Valparaíso**. Solo cambió la malla Water. Se pasó de 87 639 a 91 709
  triángulos, con 39 vehículos y 42–137 llamadas por vista en ambos casos.
  El máximo error RGB medio entre builds fue 0,261 sobre 255. A cámara
  fija el 15,66 % de píxeles cambió en algún canal durante los 12 s de oleaje.
- **Santiago**. Los materiales PBR completos pasaron de 12 a 26. Las 151
  mallas conservaron posiciones e índices, con 175 254 triángulos, 14
  vehículos y 65–126 llamadas. El error RGB medio máximo fue 0,795.
  Comparar el tráfico a 0 y 12 s produjo 3,13 % de píxeles con cambios
  mayores de 20 niveles, suficiente para una falsa alarma al 3 %. Al
  sincronizar, las 20 parejas de repetición de las cuatro escenas dieron
  error cero. Las pruebas también invierten una zona de agua o calle de
  110 × 65 px en copias temporales y exigen que se detecte el defecto.
- **Hallazgos pendientes en Santiago**. El edificio 701978262 toca el
  extremo de la vía de patio 1295121812 en un punto. Revisar el acceso y
  el gálibo real antes de decidir si existe penetración. El eje de la calle
  1356403290 pasa a unos 47 cm del edificio 599062645. Comprobar el ancho
  sobre el terreno. Ambos casos están fuera del recorrido y ya estaban en
  la base. En una extracción inicial sin `covered=yes`, la calle 1356403289
  generó otro aviso que desapareció al conservar la etiqueta.
- **Límites**. No aparecieron regresiones inesperadas en las medidas
  comparadas. Las medianas CPU de preparación fueron 0,014–0,022 ms.
  Los topes de 5 ms, 1 500 llamadas y 1,5 M de triángulos son límites de
  prueba amplios. También se controla el crecimiento relativo respecto de
  la base. Faltan GPU física, VRAM dedicada, tiempos de cuadro en los juegos
  y contraste con referencias autorizadas de identidad y escala.

## Datos y licencias

Los dos archivos JSON comprimidos son extractos transformados de
© [colaboradores de OpenStreetMap](https://www.openstreetmap.org/copyright),
distribuidos bajo [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/).
Se conservaron geometrías de vías y etiquetas físicas seleccionadas, sin
usuarios ni historial. Son muestras parciales de 310 × 310 m en el render,
sin relaciones OSM ni garantía de cobertura. No se usan fotos ni satélite.

| Archivo | Consulta original de OSM | Vía del replay | Terrarium z14 |
|---|---|---|---|
| val.json.gz | [Valparaíso](https://api.openstreetmap.org/api/0.6/map.json?bbox=-71.608,-33.043,-71.603,-33.038) | 482978771 | 4933/9786 |
| scl.json.gz | [Santiago](https://api.openstreetmap.org/api/0.6/map.json?bbox=-70.682,-33.466,-70.677,-33.461) | 482594426 | 4975/9809 |

Elevación de [Mapzen Terrain Tiles en AWS](https://registry.opendata.aws/terrain-tiles/).
Datos globales de SRTM y GMTED2010 por cortesía del USGS, ETOPO1 de NOAA.
Véanse [fuentes y atribuciones](https://github.com/tilezen/joerd/blob/master/docs/attribution.md).
Las capturas proceden de MapGen con materiales generados localmente.
