# Torres con plantas de ancho variable

El archivo cruz_del_sur.json se usa con la opción `--rules`. El identificador
`way/83` pertenece exclusivamente al caso sintético de tests/test_volumes.py.
Antes de generar un mapa real, reemplázalo por el identificador OSM del
edificio correcto y comprueba la altura y la huella. Usa el contorno de la
torre, separado de las construcciones bajas y del núcleo. Para comparar
los dos GLB de prueba desde la raíz del repositorio con pytest instalado:

```sh
python - <<'PY'
from tests.test_volumes import RULES, generate
generate("before.glb", -33.41, -70.58, {})
generate("after.glb", -33.41, -70.58, RULES)
PY
```

La clave `mapgen:volume` en las etiquetas locales elige un perfil de
`buildings.volumes`. Para otra ciudad se pueden definir múltiples perfiles
y reutilizar uno en varios edificios. El generador no infiere la silueta de
una foto y no cambia los edificios sin perfil.

- La envolvente rectangular mínima define la orientación y los dos ejes
  (lado largo primero). En cuadrados se prefiere el más paralelo al este.
  No admite patios ni huellas con menos del 90 % del área del rectángulo.
- Cada par `size` indica las fracciones de ambos lados, entre 0 y 1.
  Cada sección posterior a la primera especifica en `floors` cuántos
  pisos se interpolan hasta su tamaño final. Se puede ensanchar o estrechar
  la torre varias veces. La altura disponible se reparte entre esos pisos.
- `bays` indica los vanos por frente. `recess`, `column` y `slab` miden
  el retiro del vidrio y los espesores del pilar y de la losa en metros.
- Para elevar la torre, define `core` en metros y las alturas de fuste
  y diagonales en `stem` y `transfer`. Con `entrances` se dibujan
  accesos centrales en las cuatro caras si el fuste mide al menos 3,5 m.
  Los cuatro accesos son una aproximación visual. El oclusor rectangular
  se desactiva para conservar las vistas por debajo de los voladizos.

## Referencia del ejemplo

[Izquierdo Lehmann](https://www.izquierdolehmann.com/proyectos/edificio-cruz-del-sur/)
y [guía de arquitectura, pp. 256–257](https://bpb-us-w2.wpmucdn.com/u.osu.edu/dist/2/41305/files/2017/01/CHILE-Arch-guide-combined-1vpz645.pdf#page=72).
Se usan 18 pisos de oficinas, núcleo aproximado de 15 × 15 m y vidrio
retranqueado 0,90 m. La huella de 38 × 38 m, altura de 75 m, apoyos,
espesores y demás proporciones son estimaciones visuales. La prueba aísla
la torre y excluye la placa comercial. Las fotos no se incluyen en el repositorio.

Para analizar lotes de fotos antes de generar el mapa, consulta [Reconocimiento](recognize.md).
