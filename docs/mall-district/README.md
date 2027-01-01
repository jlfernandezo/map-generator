# Centros comerciales en su entorno

**[Prueba automática sin anotaciones en otros tres inmuebles](automatic.md)** · Asociación por rayos, cámaras de control y límites de confianza.

## Ejemplos con fotografías anotadas opcionales

Los pares siguientes muestran la misma descarga OSM y de relieve, antes en `fdec6e4` y después con [reglas de observación](../../examples/mall-district/rules.json). Se renderizó el GLB de la CLI en Cycles a 960 × 540, con las mismas cámaras, sol y exposición en ambas revisiones. Las fotografías externas son referencias de contraste. La perspectiva de esas fotos es aproximada y no se dispone de calibración ni levantamiento de obra. Los recortes terminan en el borde del terreno.

Los planos propios muestran en verde la huella y sus partes, en rojo el nodo seleccionado, en naranja el estacionamiento cartografiado, en gris los vecinos y en marrón los recorridos peatonales. Norte arriba. Datos © [colaboradores de OpenStreetMap](https://www.openstreetmap.org/copyright), ODbL. Las parcelas catastrales no están verificadas.

## Mall Marina · Viña del Mar

[Foto del acceso](https://segreader.emol.cl/2016/12/06/content/pages/img/mid/2I32ALKJ.jpg) · [Vista de conjunto](https://www.latercera.com/servicios/noticia/horarios-del-mall-marina-para-diciembre-por-navidad-y-ano-nuevo/WAG2SCX3N5APVHPIVD6422FC3Y/) · [Operador](https://www.mallmarina.cl/sobre-mall-marina/) · [Huella](https://www.openstreetmap.org/way/27633392) · [Nodo](https://www.openstreetmap.org/node/303505045) · [Pasarela](https://www.openstreetmap.org/way/27633413)

| Antes | Después |
|---|---|
| ![Viña desde la calle](marina-street-before.jpg) | ![Pasarela y pórtico](marina-street-after.jpg) |
| ![Viña aérea](marina-air-before.jpg) | ![Torres sobre el podio](marina-air-after.jpg) |

<img src="marina.svg" width="300" alt="Planta de Viña">

El tablero sigue la traza hacia Espacio Urbano. Se ven los cuerpos altos sobre el podio, el frente curvo y el vidrio vertical con marquesina. La foto sólo aporta una muestra cromática del muro. **Se retiró la asignación del pórtico y del letrero al nodo de la pasarela**. Se conoce el inmueble y la llegada de la pasarela. No se confirmó que ese sea el acceso fotografiado en 2016. La rasante elevada, los soportes, los paños y las dimensiones de los tres accesos se estiman. Faltan el emblema y las gráficas comerciales.

## Mall of America · Bloomington

[Foto norte](https://media.bizj.us/view/img/12376971/north-entrance-2%2A1200xx5103-3835-657-0.jpg) · [Acceso en detalle](https://www.startribune.com/mall-of-america-sustainable-practices/600384648) · [Aérea desde otro costado](https://www.costar.com/article/165441141/mall-of-america-owner-falls-behind-on-mortgage-payments) · [Huella](https://www.openstreetmap.org/relation/2240382) · [Nodo](https://www.openstreetmap.org/node/1793634330)

| Antes | Después |
|---|---|
| ![Frente norte inicial](america-street-before.jpg) | ![Vestíbulo norte](america-street-after.jpg) |
| ![Aérea inicial de Bloomington](america-air-before.jpg) | ![Cuerpos del frente norte](america-air-after.jpg) |

<img src="america.svg" width="300" alt="Planta del sector norte">

Se contrasta el acceso acristalado ancho (1,884), los volúmenes a ambos lados, las playas y los viales. El recorte de 410 m sólo abarca parte del complejo. El [volumen vecino](https://www.openstreetmap.org/way/473522346) usa una estimación visual de 15 plantas. Difieren la altura relativa, la modulación y el color de los laterales. Faltan la estrella, las gráficas, la jardinería continua y el remate del hotel.

## ALEXA · Berlín

[Foto del pórtico](https://www.berlin.de/binaries/asset/image_assets/8133401/ratio_4_3/1688624971/800x600/) · [Lateral](https://scoreberlin.de/2022/05/25/alexa-einkaufszentrum/) · [Conjunto](https://www.hi-heute.de/shopping_center/news/alexa-berlin-startet-fashion-kampagne-create-your-style/) · [Huella](https://www.openstreetmap.org/way/258898047) · [Nodo](https://www.openstreetmap.org/node/2938440447)

| Antes | Después |
|---|---|
| ![Acceso inicial de ALEXA](alexa-street-before.jpg) | ![Galería con arcos](alexa-street-after.jpg) |
| ![Aérea inicial de Berlín](alexa-air-before.jpg) | ![Plaza y alas](alexa-air-after.jpg) |

<img src="alexa.svg" width="300" alt="Planta de Berlín">

La [cubierta](https://www.openstreetmap.org/way/1213955730) determina el borde del pórtico. La foto da una proporción de 0,91 y cinco huecos superiores oscuros. La doble arcada se interpreta a partir de la anotación. El [acceso de servicio con pendiente](https://www.openstreetmap.org/way/1153617772) tiene acceso restringido. Los bordes añadidos siguen el terreno, sin modelar un sótano. La cámara queda más lejos que en la referencia. Faltan el viaducto ferroviario (ferrocarril desactivado en la prueba), la pasarela lateral, la textura ornamental y las letras rojas exentas. La plaza queda demasiado despejada.

## Cómo se aplican las anotaciones opcionales

1. Se identifica manualmente el inmueble, la foto, el nodo, el tipo de pórtico, la leyenda y las regiones de interés en el [manifiesto](../../examples/mall-district/observations.json). No hay buscador automático de fotografías ni reconocimiento de texto. Se pueden agregar inmuebles sin cambiar el generador.
2. El extractor valida el tamaño y los rectángulos de la imagen local, calcula medianas RGB, proporción proyectada y, cuando hay una banda anotada, cuenta vanos por contraste. La luz y la perspectiva afectan esas medidas. Sólo se guardan datos y enlaces. Las fotos no se redistribuyen ni se usan como texturas.
3. El motor aplica las reglas por tipo e ID OSM. Para el pórtico específico y la leyenda comprueba también el nodo en el contorno original y simplificado. Coloca las piezas en la tangente de la huella o de la cubierta. Las alas usan el perímetro y alturas disponibles. Se conservan las superficies de calle, estacionamientos, peatones y vehículos del motor compartido. Las jardineras evitan recorridos mapeados. Las conexiones de entrada son tramos visuales de hasta 12 m y no garantizan conectividad navegable.
4. En `stats.building_details`, `mall_photo_matched` indica coincidencia de claves, `mall_photo_placement_estimated` una localización dudosa y `mall_portal_fallback` el acceso sin foto. En estos tres recortes hay respectivamente 3, 3 y 1 accesos sin referencia individual. Las medidas métricas, el mobiliario y la modulación no levantados se tratan como estimaciones. Con fotos de calle activas se usa también la [ruta automática](automatic.md). Sin evidencia suficiente se conserva la aproximación procedural sobre OSM. Se excluyen supermercados independientes.

## Coste del recorte completo

| Caso | Triángulos antes → después | Materiales / primitivas GLB en ambas versiones | Coches estacionados / peatones |
|---|---:|---:|---:|
| Viña | 270800 → 278584 | 80 / 553 | 98 / 173 |
| Bloomington | 164823 → 168935 | 55 / 318 | 167 / 28 |
| Berlín | 387377 → 391367 | 89 / 696 | 97 / 310 |

Godot 4.7.2 headless cargó los seis GLB. Las superficies de Buildings y Details permanecieron en 31, 18 y 38 respectivamente. Las primitivas son un indicador indirecto de coste. No se midieron draw calls ni FPS en SMS2 o Merval. En Bloomington con `--tiles 410` se obtuvieron cuatro baldosas, 168935 triángulos completos y 67969 en LOD. `mapgen check` no informó errores ni avisos en las cuatro. El informe de calidad de generación conserva dos advertencias de calle tapada por recorte y una etiqueta imposible adicional en Berlín, ya presentes antes.

## Reproducción

Desde la raíz, con las dependencias del proyecto, Blender y Godot disponibles. Para repetir la extracción opcional se necesitan copias autorizadas con el encuadre exacto del manifiesto. El JSON publicado permite omitir ese paso.

```bash
base=$PWD
e=$base/examples/mall-district
# Opcional
python -m mapgen.mall_evidence "$e/observations.json" /ruta/fotos /tmp/mediciones.json

bash "$e/generate.sh" /tmp/despues /tmp/cache-mall
git worktree add --detach /tmp/anterior-mall fdec6e4
(cd /tmp/anterior-mall && RULES="$e/baseline.json" bash "$e/generate.sh" /tmp/antes /tmp/cache-mall --offline)
python examples/mall_district_plan.py /tmp/cache-mall /tmp/antes
for d in /tmp/antes /tmp/despues; do
  blender -b -t 4 -P examples/mall_district_render.py -- "$d"
  godot --headless --script examples/mall_check.gd -- "$d"/*.glb
done
python -m pytest -q tests/test_mall*.py tests/test_iconic.py tests/test_architecture.py tests/test_frontages.py tests/test_typology.py
python -m pytest -q tests/test_mapgen.py -k 'lod or tile or bridge or parking'
```

Una descarga posterior de OSM o del terreno puede cambiar la escena. Las cámaras y coordenadas de evaluación están fuera del motor.
