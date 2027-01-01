# Auditoría de integración de MapGen

**Resultado**. Cuatro de los diez pares necesitan resolución manual. Tras una
resolución provisional local, no aparecieron hallazgos de contenido adicionales
en dos recortes. El puerto conserva alertas de imagen y crecimiento de malla
que requieren aprobación humana. La referencia sigue siendo main. Estos
resultados no certifican otros SHA ni la seguridad de la vía.

## Revisiones ensayadas

| Revisión | Commit |
|---|---|
| main | `c0a1646435fb3512a4e8a44e204f35c8d63f5713` |
| #44 puerto | `8b62802285bc1a4457cd28a30e82587586cc3946` |
| #45 agua | `1accaee75a8b25496c2ad3f5d1891d6046b741e6` |
| #46 PBR | `a2ab36981f526c9b5a3d1c8acb54863e5f9cc941` |
| #48 instancias | `5720747669cb6449687951bbd2f6b9893ab9bace` |
| #49 barcos | `ccb62459502d2cee0ec54e1aae6779d42031a2d8` |

Se comprobó cada par con `git merge-tree --write-tree`. «Limpio» indica
compatibilidad textual. Se ejecutaron las cinco propuestas por separado y
juntas, sin ejecutar las diez parejas individualmente.

| PR | #45 | #46 | #48 | #49 |
|---|---|---|---|---|
| #44 | scene.py | Limpio | Limpio | scene.py |
| #45 | — | gltf.py | test_visual.py | Limpio |
| #46 | — | — | Limpio | Limpio |
| #48 | — | — | — | Limpio |

**Pendiente para integración**. En un worktree separado se aplicaron cambios
de mapgen, tests y docs/godot en orden 44, 45, 49, 46, 48. El árbol de prueba
`b9ab61cc3a0ff41d049a0d4ab26a0ac5aa84eed4` solo identifica esa resolución
local. No hay commit descargable del candidato.

- #44 y #45 deben conservar la retícula, la máscara de orilla y una única
  separación visual de 0,12 m. En esta prueba se usó la constante de waterscape.
- #44 y #49 deben conservar la consulta náutica, el contexto de amarre,
  las superficies de flotación, las reservas de casco y las huellas fijas.
  Revisar especialmente la lista de muelles que consume #49, pues #44
  sustituye la variable original. Se reconstruyó desde las entidades de
  puerto. Queda por validar en una terminal con amarres reales e imagen autorizada.
- #45 y #46 deben exportar tanto UV2 de agua como tangentes y atributos
  adicionales. #45 y #48 deben conservar ambos bloques finales de pruebas.

## Evidencia

| Zona y vista | main | Combinación local |
|---|---|---|
| Valparaíso, cabina | ![Vía original](c0a1646-port-cab0.png) | ![Vía y patio](qall-port-cab0.png) |
| Valparaíso, frente portuario | ![Terminal original](c0a1646-port-control0.png) | ![Terminal con pilas](qall-port-control0.png) |
| Santiago, cabina | ![Santiago original](base-scl.png) | ![Santiago combinado](all-scl.png) |

Cada celda contiene triángulos de MeshInstance3D inspeccionados, materiales
PBR completos y rango de llamadas de dibujo. El recuento geométrico no
multiplica las copias de MultiMesh. Los JSON incluyen las medidas por vista.

| Build | [Puerto](port.json) | [Santiago](scl.json) |
|---|---|---|
| main | 53 890 / 7 / 16–122 | 175 254 / 12 / 65–126 |
| #44 | 59 114 / 8 / 19–124 | Igual a main |
| #45 | 64 824 / 7 / 16–122 | Igual a main |
| #46 | 53 890 / 18 / 16–124 | 175 254 / 27 / 67–128 |
| #48 | Igual a main | Igual a main |
| #49 | Igual a main | Igual a main |
| Combinado | 70 048 / 20 / 19–126 | 175 254 / 27 / 67–128 |

- **Puerto**. El patio de #44 estima 134 pilas y cuatro grúas. El aumento
  total de 16 158 triángulos se descompone en 5 224 del patio y 10 934
  del agua. Se mantiene la alerta de crecimiento al 10 %. El máximo cambio
  por vista fue 30,30 % en #44 y 30,24 % combinado. Las cinco vistas
  superan el umbral visual. Solo 11 de 648 000 píxeles cruzaron el umbral
  exclusivamente en combinación. El máximo por canal pasó en esos puntos
  de 20 a 21 o 22 niveles. No se enmascaró ningún píxel.
- **Santiago**. Ningún píxel adicional superó el umbral. Se mantienen el
  contacto de la vía de patio 1295121812 con el edificio 701978262 y la
  posible invasión de calzada junto al edificio 599062645. El primero
  coincide con el extremo del eje, el segundo queda a 47 cm del eje de la
  calle. El responsable de geometría debe verificar los accesos y anchos
  antes de corregirlos. Ambos están fuera del replay.
- **Alertas heredadas**. En el puerto se mantienen 18,7 m² de posible
  solape de vereda entre edificio 442135193 y calle 27126910. Este recorte
  de 390 m de lado no reproduce los 15 errores y 79 avisos de otra
  extensión de Valparaíso. Hace falta el mismo perímetro y caché para
  pronunciarse sobre esos casos. No se modificó el generador de los PR.
- **Falsos positivos**. ShipPaint pasó de Harbour a PortEquipment y
  GarageDoors cambió de índice. Se compara el número de superficies con
  albedo por nombre de material, manteniendo los controles explícitos
  por ranura. Dos materiales homónimos pueden ocultar una sustitución.
  Ninguna firma de posiciones e índices quedó fuera de los cambios
  aislados. Esto no comprueba todas las UV, texturas o transformaciones.
- **Controles específicos**. Al faltar amarres identificados y vegetación
  arbórea representativa, se usaron también los ensayos de #49 y #48.
  En el [muelle de control](quay.jpg), dos cascos respondieron a diez
  sondas con máximos de 4,11 y 3,88 cm, muelle fijo y pausa comprobada.
  El ensayo ferroviario de 1 000 copias sobre 2 km mantuvo 18 sectores y
  2,71 llamadas medias. Tanto #48 como el combinado pasaron de 18 mallas
  a una y de 23 760 a 1 320 bytes geométricos estimados. Los 30 puntos
  del ensayo de shader tuvieron error máximo de componente 0,000031.
- **Ejecución**. Godot 4.5.1 Forward+ Vulkan, llvmpipe LLVM 19.1.7.
  Las 70 vistas coincidieron píxel a píxel al repetir. Pasaron 118 pruebas
  del árbol provisional en agua, barcos, terminales, PBR y visuales, y las
  cinco pruebas del harness. Faltan mediciones en GPU física, rendimiento
  del juego completo y replays de rutas extensas.

## Comparar futuros SHA

Usa worktrees desacoplados de confianza, un directorio nuevo por SHA y
la misma máquina. Instala los [requisitos del harness](../../README.md).
El ejemplo compara dos revisiones aisladas con un candidato local. Repite
para scl. Para más PR, agrega una captura y un argumento --isolated por SHA.

```bash
qa=examples/qa
site=port
out=output/qa-$site
base=$(git -C "$BASE" rev-parse HEAD)
a=$(git -C "$A" rev-parse HEAD)
b=$(git -C "$B" rev-parse HEAD)
# LOCAL contiene la resolución revisada y preparada en el índice, sin commit.
mix=$(git -C "$LOCAL" write-tree)
bash "$qa/snapshot.sh" "$BASE" "$base" "$site" "$out/$base"
plan="$out/$base/route.json"
bash "$qa/snapshot.sh" "$A" "$a" "$site" "$out/$a" "$plan"
bash "$qa/snapshot.sh" "$B" "$b" "$site" "$out/$b" "$plan"
bash "$qa/snapshot.sh" "$LOCAL" "$mix" "$site" "$out/$mix" "$plan"
python "$qa/matrix.py" --baseline "$base" "$out/$base" \
    --isolated "$a" "$out/$a" --isolated "$b" "$out/$b" \
    --candidate "$mix" "$out/$mix" "$out/report.json"
```

Reutiliza la referencia y las capturas sin cambios. Solo regenera los SHA
nuevos si no cambiaron el entorno, los datos o el harness. El análisis
vuelve a calcular los PNG de diferencias junto a las capturas comparadas.
El código de salida de matrix.py indica si pudo preparar el informe.
Revisa siempre problems, new_findings, removed_findings, same_track,
novel_meshes, missing_changes y outside_isolated_px. Un cambio fuera del
conjunto de los aislados puede deberse a interacción visual legítima.
Conserva las alertas y registra la decisión antes de promover una referencia.

**Fuentes**. [Datos de Santiago, elevación Mapzen y atribuciones](../README.md).
El extracto port.json.gz deriva de la [API de mapas de OSM](https://api.openstreetmap.org/api/0.6/map.json?bbox=-71.64,-33.044,-71.622,-33.029),
© [colaboradores de OpenStreetMap](https://www.openstreetmap.org/copyright),
bajo [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). Incluye vías
filtradas, la relación de terminal 14349711 y el eje 1166205018. Se emplea
Terrarium 14/4932/9786. Las imágenes son capturas procedurales sin fotos.
