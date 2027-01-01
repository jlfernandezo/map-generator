# Integrar un bus local en mapgen, Godot, SMS2 y Merval

El generador conserva sus buses previos. Esta guía registra un reemplazo de artista. El ejemplo no distribuye geometría, imágenes ni marcas de un operador.

## 1. Preparar el paquete regional

1. Reunir planos, dimensiones de fábrica y fotos autorizadas. Registrar autor, licencia, alcance de uso de logotipos y vigencia de la librea. Sin permiso usar gráfica propia. Separar las carpetas por red y época. Dos operadores pueden compartir un color de ruta.
2. Generar un mapa de prueba con `--traffic`. Leer en el JSON `furniture.traffic[]` las filas con `kind == "bus"`. Copiar exactamente `model`, incluidos guiones bajos. Un color de ruta OSM normalizado tiene prioridad, por ejemplo `bus_c8102e`. Sin color se elige un índice desde 1, por ejemplo `bus_1`. Circulación izquierda añade `_izq` a ambas claves. La clave representa color o variante y lado, no identifica una línea individual.
3. Crear un manifiesto de producción como el siguiente. Lo usa el equipo para preparar los archivos. El CLI solo lee las reglas y los GLB de la carpeta indicada por `--models`.

```json
{
  "region": "XX",
  "network": "red-local",
  "driving_side": "right",
  "models": [{
    "id": "red-local/urbano-12/v1",
    "model": "bus_c8102e",
    "near": "bus_c8102e.glb",
    "far": "bus_c8102e_far.glb",
    "units": "m",
    "length": 12.0,
    "width": 2.55,
    "height": 3.36,
    "axles_x": [3.4, -2.7],
    "license": "pendiente de autorización"
  }]
}
```

## 2. Modelar y exportar

1. Trabajar en metros. En Blender usar +Z arriba, +X al frente, −Y a la derecha. Con la conversión glTF habitual, Godot recibe +Y arriba, +X al frente, +Z a la derecha. El origen está centrado entre extremos de la carrocería y entre costados, en el plano de contacto de los neumáticos. Aplicar rotación y escala. Comprobar el GLB reimportado con transformada identidad.
2. El contrato actual de bus mide 12 × 2,55 × 3,36 m. Modelar solo versiones compatibles con esa envolvente. Para otras longitudes hay que extender primero las dimensiones físicas por variante en el planificador, la comprobación de obstáculos y el campo `length` de tráfico. El reemplazo de GLB por sí solo conserva 12 m.
3. Colocar ejes según la ficha local. Los valores del manifiesto ilustran el contrato actual. Centrar pivotes de rueda en el cubo, giro sobre Z local en Godot, pivote de dirección vertical en el eje delantero. Comprobar radios, gemelas, guardabarros, altura libre y contacto a Y=0. Separar hojas de puertas, bisagras, fuelles y ruedas en la fuente editable. Ubicar puertas en el lado de la parada, comprobar excepciones de andén central manualmente.
4. Hacer un LOD cercano con marcos, cristales, asiento de conductor, pasamanos, letrero y espejos. En el lejano conservar silueta, ejes, puertas y colores. Quitar interior, usar vidrios opacos y simplificar ruedas. Mantener pivote, alturas y orientación idénticos. Comparar desde cabina y andén a 5, 35, 38, 41 y 80 m. Registrar triángulos, superficies y llamadas de dibujo en el hardware de destino.
5. Triangular, revisar normales y UV0. Exportar GLB estático con imágenes base PNG/JPEG embebidas, color base, rugosidad y metalicidad escalares. Agrupar por material. Usar MASK para recortes. El lector de mapgen aplana nodos y combina por material. No depender de esqueletos, animación, texturas ORM, normales, emisión ni colisiones importadas. Para luces animadas o puertas funcionales conservar también una escena Godot independiente.
6. En esa escena crear un cuerpo físico con cajas simples para habitáculo y voladizos, sin espejos ni puertas abiertas. Alinear con el pivote, probar gálibo y capas de colisión. El tráfico generado usa dimensiones y separaciones del grafo. Evitar colisionadores duplicados por LOD y cuerpos estáticos en vehículos móviles.

## 3. Registrar

Reemplazar XX por el ISO de la red. Para selección automática de país y sentido conservar `auto` en ambos campos. Ejemplo de `red.json` con lado explícito y una variante sin color de recorrido.

```json
{
  "country": "XX",
  "driving_side": "right",
  "vehicles": {
    "bus": {"XX": [["#c8102e","#ededed"]]},
    "model_scale": {"bus_c8102e": 1.0, "bus_1": 1.0}
  }
}
```

Copiar el GLB bajo cada clave que el JSON de tráfico vaya a solicitar, incluyendo `bus_1.glb` si corresponde. La regla de color sin ruta genera la clave numérica. Si falta el archivo se conserva el bus previo del generador. Un GLB en centímetros requiere factor 0.01 solo si el exportador aún no convirtió a metros. Las dos mallas comparten el factor. En high y ultra el archivo opcional con sufijo `_far` cambia a 38 m con margen de 2 m. Si falta, se reutiliza el cercano.

```sh
mapgen generate "$LAT" "$LON" -r 350 --traffic --instancing --visual ultra \
  --rules red.json --models paquetes/red-local -o salida/red.glb
```

## 4. Godot y validación en cada juego

1. Instalar `docs/godot/addons/mapgen` como `res://addons/mapgen` y activar el complemento antes de importar. Reimportar si el GLB llegó primero. Con carga dinámica registrar una sola vez `gpu_instancing.gd` como GLTFDocumentExtension antes de abrir el GLB. Conservar JSON y grafo generado junto al paquete.
2. Comprobar nodos `Traffic_bus_*` y sus MultiMesh, posiciones y cantidad por nivel frente al JSON. Para moverlos, usar `mapgen_traffic.gd` con `map` apuntando a la raíz importada y `metadata_path` al JSON del mapa. Mantener una sola autoridad del movimiento.
3. En SMS2 y Merval importar por separado un tramo de prueba de cada red. Si el juego sustituye la representación por una escena propia, usar `model` para elegirla, conservar la pose de la simulación y retirar la copia visual original en ambos niveles. Verificar el reloj y la carga y descarga de tramos. Las animaciones y colisiones de esa escena requieren integración específica en cada juego.
4. Recorrer en ambas direcciones una parada, una pendiente, un cruce, una curva y un límite de tramo. Revisar alineación con el bordillo, rueda y piso, ausencia de doble bus, altura de puentes, lectura del letrero de día y noche, cambio de LOD y cobertura de claves. Probar también sin archivo lejano y con una ruta sin color. Validar permisos antes de distribuir.

La integración específica de SMS2 y Merval queda como procedimiento de aceptación. Esta rama solo prueba el generador y Godot.

## 5. Auditar el paquete antes de distribuirlo

Desde la raíz del repositorio ejecutar esta comprobación con el JSON del **mapa**, la carpeta de modelos y las reglas usadas al generarlo. El código no crea ningún bus. Informa las claves realmente solicitadas, verifica que exista cada reemplazo, aplica la misma conversión de unidades y mide ambas mallas en los ejes internos de mapgen. Un aviso de medidas exige revisar la ficha técnica y la envolvente física.

```sh
python - salida/red.json paquetes/red-local red.json <<'PY'
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

from mapgen.gltf import load_glb

meta, folder, rules = map(Path, sys.argv[1:])
rows = json.loads(meta.read_text(encoding="utf-8"))["furniture"].get("traffic", [])
models = Counter(row["model"] for row in rows if row["kind"] == "bus")
scale = json.loads(rules.read_text(encoding="utf-8")).get("vehicles", {}).get("model_scale", {})
if not models:
    raise SystemExit("El mapa no contiene buses. Elegir una vía con servicio y activar --traffic.")
missing = []
for model, count in sorted(models.items()):
    for suffix in ("", "_far"):
        file = folder / (model + suffix + ".glb")
        if not file.is_file():
            if not suffix:
                missing.append(file.name)
            else:
                print(model, "sin LOD propio")
            continue
        parts = load_glb(str(file))
        pos = np.vstack([mesh.arrays()[0] for mesh, _ in parts]) * float(scale.get(model, 1))
        lo, hi = pos.min(axis=0), pos.max(axis=0)
        print(file.name, count, "copias", sum(m.triangle_count for m, _ in parts),
              "triángulos", len(parts), "superficies", "metros", (hi-lo).round(3))
        if abs(lo[2]) > 0.02 or np.max(np.abs((lo+hi)[:2])) > 0.1:
            print("Revisar centro y contacto de ruedas", file)
        if np.any(np.abs((hi-lo) - [12, 2.55, 3.36]) > [0.12, 0.15, 0.08]):
            print("Revisar envolvente y espejos", file)
if missing:
    raise SystemExit("Faltan reemplazos locales: " + ", ".join(missing))
PY
```

Los umbrales son tolerancias de control visual del ejemplo. El ancho incluye espejos. Para una red con circulación por la izquierda, comprobar que la variante de ruta tenga nombres como `bus_c8102e_izq.glb` y `bus_c8102e_izq_far.glb`. Registrar la escala bajo `bus_c8102e_izq`. Evitar escalas negativas para invertir la carrocería.

Al exportar el juego incluir los JSON del mapa y del grafo entre los recursos adicionales. Probar una compilación instalada, cargar y descargar la misma zona dos veces y registrar versión del motor, identificador del paquete, fecha, hardware y resultado de las pruebas de andén y cabina por juego. Una ruta sin reemplazo conserva el modelo anterior del generador y debe quedar señalada en la revisión de cobertura.
