# Ondas Gerstner en Godot 4.5.1

Actualiza el directorio completo `docs/godot/addons/mapgen`, activa el complemento, genera con `--visual high` o `--visual ultra` y reimporta el GLB. También funciona al abrir baldosas externas mediante `mapgen_streamer.gd`. El GLB conserva el material estándar para otros visores. La animación no modifica la hidrología, la geometría de la vía ni las colisiones.

| Material y variante Blend | Excursión vertical máxima configurada | Longitud dominante |
|---|---:|---:|
| WaterSea | 62 cm | 34 m |
| WaterCoast | 32 cm | 29 m |
| WaterPort | 9,5 cm | 25 m |
| WaterLake | 16 cm | 24 m |
| WaterRiver | 4,5 cm | 22 m |
| WaterCanal | 1,2 cm | 21 m |

Son parámetros visuales, no mediciones del viento, mareas o corrientes. Se reutiliza la clasificación de agua existente. Se superponen dos ondas en Alto y tres en Ultra, con pesos 0,55 / 0,30 / 0,15 y amplitud horizontal relativa 0,65. La velocidad angular sigue la aproximación de aguas profundas √(9,81 k), con k = 2π/λ. Se redondea a ciclos enteros por hora para cerrar la fase del desplazamiento. Las normales de detalle permanecen en la textura. La fase geométrica usa metros de mundo XZ, con +X al este, −Z al norte e Y hacia arriba. Conserva la escala 1 y un origen común entre tramos.

![Valparaíso en Forward+, misma cámara y tiempo](gerstner-valparaiso.jpg)

[Comparación animada en Compatibility, 48 cuadros a 24 fps](gerstner-valparaiso.mp4)

### Malla, orilla y rendimiento

- UV0 sigue siendo la coordenada del material. UV2.x contiene la atenuación suave calculada antes de dividir en baldosas. Se anula sobre orillas, islas y uniones de materiales, y alcanza 1 a unos 10 m. En un canal estrecho el oleaje se reduce todavía más. UV2.y vale 0,5 en Alto o 1 en Ultra. No sobrescribir UV2 con un segundo atlas de iluminación.
- Para planos se usan celdas nominales de 3,5 / 2,5 m. Se amplían hasta 4 m si el área combinada supera el objetivo de 50.000 celdas interiores. Los recortes y contornos añaden triángulos. Sobre 800.000 m² planos por generación se conservan las normales sin desplazamiento. Un río inclinado conserva la malla que sigue el terreno. En mapas extensos conviene generar por tramos.
- En un GLB único la retícula se genera de antemano. La cámara atenúa la deformación del 55 % al 100 % del alcance de 480 m. Se reserva 1 m adicional de margen de descarte. Con `--tiles`, la versión cercana conserva el detalle, la lejana elimina vértices interiores de parches planos uniformes y omite UV2. El alcance se limita al 80 % de `near_distance` del cargador, hasta 480 m. Situar el objetivo de carga junto a la cámara. No hay teselación dinámica por cuadro.
- `{"water_waves":false}` en `--rules` evita la retícula. Los mapas tipados antiguos siguen con normales animadas. Bajo, Medio, `--flat` y `--no-level-water` mantienen la ruta de agua estándar. Si la GPU no usa Forward+, el shader conserva el camino sin textura de profundidad.

### Contrato para barcos y muelles

La altura hidrológica local es la referencia física. El plano visual del GLB suma **0,12 m** para separar superficies. No sumar ese valor al calado. La consulta física se realiza sobre XZ fijo. Las sondas no acumulan desplazamientos horizontales de cuadros anteriores. Material, máscara, cámara y tiempo deben corresponder al mismo cuadro.

```gdscript
const Waves = preload("res://addons/mapgen/water_waves.gd")
const Clock = preload("res://addons/mapgen/water_clock.gd")

func at_probe(mat: ShaderMaterial, xz: Vector2, level: float, uv2: Vector2, camera: Camera3D):
    return Waves.sample_at(mat, xz, level, Clock.seconds, uv2, camera.global_position)
```

- Obtener `mat` con `water_node.get_surface_override_material(surface_index)`. Para una sonda aproximada, interpolar UV2 de los tres vértices y pasar la cota física local, también en pendientes. `sample_at` invierte la componente horizontal en seis iteraciones a máscara y cota constantes. Devuelve `height` física, `render_height` visual y `normal` analítica. Con material nulo o sin espectro devuelve reposo.
- Para coincidir con la faceta visible, llamar a `Waves.sample_triangle(mat, xz, vertices, masks, Clock.seconds, eye)` con los tres vértices **visuales** en coordenadas globales y sus tres UV2. Se deforman los vértices, se calcula la proyección baricéntrica en XZ y se devuelve además `face_normal` geométrica. Si devuelve un diccionario vacío, probar las caras contiguas en un radio horizontal de 1 m. No incluye el relieve óptico de la normal de textura. El consumidor debe indexar los triángulos al cargar la baldosa y retirar sus datos al descargarla.
- `Waves.sample` es la operación de vértice de bajo nivel y su altura es visual. Para cambiar un sector, usar por ejemplo `Waves.configure(mat, "WaterCoast", 0.7, 35.0, 240.0)`. Los últimos argumentos controlan intensidad (0 a 1,5), dirección en grados de +X hacia +Z y alcance en metros. Mantener idénticos ajustes entre baldosas del mismo sector. El reloj se actualiza con prioridad −100 y respeta la pausa del árbol. Para reproducción manual, usar `apply_water(node, 1.0, false)` en una escena recién leída y `Waves.set_time(mat, seconds)` en todos los materiales. No sumar la deriva de la textura al movimiento físico.
- El complemento no mueve cascos, amarras ni muelles. Las pruebas usan sondas de dos esloras y una orilla inmóvil. Falta probar la dinámica con barcos reales de los juegos.

### Verificación reproducible

Desde la raíz del repositorio, con Godot 4.5.1 y un dispositivo gráfico para las pruebas del shader:

```sh
python -m mapgen generate -33.0305 -71.6290 -r 450 --visual high --no-landmarks --no-photos --instancing --traffic --parked-cars -o valpo.glb
godot --headless --path docs/godot --script tests/water_probes.gd
godot --path docs/godot --rendering-method forward_plus --resolution 96x64 --script tests/water_waves.gd
godot --path docs/godot --rendering-method gl_compatibility --resolution 96x64 --script tests/water_waves.gd
godot --path docs/godot --rendering-method forward_plus --resolution 800x450 --script tests/water_capture.gd -- "$PWD/valpo.glb" "$PWD/valpo-" 8
```

Se usó la misma caché sin conexión en Valparaíso que en la prueba de la base `c0a1646`. Datos © colaboradores de [OpenStreetMap](https://www.openstreetmap.org/copyright). La cámara de prueba está en el puerto de Valparaíso. Las coordenadas de esta prueba no intervienen en el generador. Repetir con el GLB anterior para comparar la retícula real y con intensidad 0 como último argumento para aislar solo el desplazamiento sobre la misma malla.

| Escena de 900 × 900 m | Anterior | Gerstner Alto |
|---|---:|---:|
| Triángulos del agua | 439 | 48.701 |
| Triángulos reportados por el generador | 1.467.459 | 1.515.721 |
| GLB, MB reportados | 53,76 | 55,16 |
| Llamadas de dibujo Forward+ / Compatibility | 726 / 701 | 726 / 701 |
| Primitivas de cuadro | 850.396 | 898.658 |

Coincidieron los atributos e índices de las 1.193 mallas ajenas al agua, las cotas, las vías y el mobiliario. El verificador mantuvo los 15 errores y 79 avisos ya conocidos de la base. En cuatro baldosas sintéticas con lago, canal y río, el agua pasó de 12.956 triángulos a 5.676 al alejarse 650 m y recuperó 12.956 al regresar. Un único tiempo por cuadro en las cuatro baldosas. La prueba de paridad amplifica el residuo CPU–shader 64 veces antes de leer RGB8. En ambos renderizadores, 30 muestras y máximo de 0,000031 por componente (umbral 0,0001). Se usó Mesa llvmpipe, sin GPU dedicada. Los tiempos del renderizado por software dependen de la carga y no predicen FPS de SMS2 ni Merval.
