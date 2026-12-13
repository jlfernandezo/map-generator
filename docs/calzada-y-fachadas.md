# El entorno desde la cabina

Cada par compara el [estado anterior del PR](https://github.com/jlfernandezo/map-generator/commit/68109489f1f71da22cfbd291fad1a22334259c02) arriba con el nuevo abajo. Usamos Godot 4.7.2 Forward+, 1280 × 720, MSAA 2× y campo vertical de 43°. La cámara está a 2,30 m sobre el riel y gira hacia el edificio. Se conserva la misma posición, luz y orientación entre ambas versiones. Las [vistas en marcha](cabina.md) cubren otros puntos de las cuatro líneas de Santiago y de Limache–Puerto.

## Valparaíso · Casa Central y Avenida España

La torre sobresale de los paños con arcos y cornisas. La [reseña de la USM](https://infraestructura.usm.cl/noticias/universidad-tecnica-federico-santa-maria-un-icono-arquitectonico-y-un-emblema-de-valparaiso/) orienta la silueta. Se estimaron 23 m desde la base para el ejemplo. La torre requiere una altura explícita y una fachada neogótica. El generador usa la cara principal hacia la vía como aproximación a su posición.

[![Casa Central y avenida](cabina-detalle/oeste2.jpg)](cabina-detalle/oeste2.jpg)

Al bajar la mirada se aprecia cómo el relieve de la ladera invadía la calzada. El ajuste suaviza la pendiente transversal y recorta el pavimento por los mismos triángulos del terreno. La altura del eje vial solo sustituye el apoyo del vehículo en un puente o una rampa identificada.

[![Calzada y tráfico junto al tren](cabina-detalle/calle.jpg)](cabina-detalle/calle.jpg)

Medimos los 18 vehículos en movimiento con |X| ≤ 90 e |Z| ≤ 65 m en coordenadas locales de Godot. En cada centro proyectamos la posición del JSON sobre los triángulos del material `Roads` del GLB mediante interpolación baricéntrica. La distancia vertical absoluta mediana bajó de 18,4 a 4,6 cm. La máxima pasó de 1,63 a 0,30 m. El terreno superaba la calzada en tres centros y ahora en ninguno. El valor de 30 cm corresponde a un auto en una discontinuidad de pendiente. Se conserva el ajuste del plano bajo el vehículo completo para evitar que un extremo atraviese el terreno. Esta prueba no mide el contacto individual de cada rueda.

## Camino Agrícola · USM San Joaquín

La fachada del [edificio K](https://infraestructura.usm.cl/obra-edificio-k/) lleva una segunda piel dorada sobre un primer piso vidriado. Los huecos y las divisiones entre pisos interrumpen el ritmo vertical. La cubierta vecina oculta parte del zócalo desde esta posición.

[![Celosías del edificio K](cabina-detalle/k14.jpg)](cabina-detalle/k14.jpg)

## INACAP Santiago Sur

Las líneas claras atraviesan los extremos de ladrillo y enmarcan el último nivel. La distribución se inspira en las [fotografías de GRAA](https://www.graa.cl/proyectos/inacap-santiago-sur/).

[![Frente largo de INACAP](cabina-detalle/inacap.jpg)](cabina-detalle/inacap.jpg)

## Florida Center

Los paneles respetan el color del edificio. Se resaltan los accesos con marcos en relieve, inspirados en [COSUD](https://www.cosud.com/proyecto/118). El nombre Cenco Florida proviene de la [huella de OSM](https://www.openstreetmap.org/way/36920839).

[![Acceso de Florida Center](cabina-detalle/mall.jpg)](cabina-detalle/mall.jpg)

## Plaza Vespucio

Los segmentos cortos del perímetro comercial reciben vitrinas y marquesinas. El volumen bajo y el estacionamiento dominan esta vista y el rótulo del ala alta se conserva. La diferencia es más discreta que en Florida Center.

[![Frentes comerciales de Plaza Vespucio](cabina-detalle/l5.jpg)](cabina-detalle/l5.jpg)

## Configuración y costo

Las reglas se aplican a cualquier ciudad. Los datos de los recintos están en los ejemplos de [Santiago](ejemplos/santiago_etiquetas.json) y [Valparaíso](ejemplos/valparaiso_etiquetas.json). Las proporciones, los colores y las posiciones de los elementos son aproximaciones. En los campus se puede especificar `building:facade:material=metal` junto con `building:facade:colour`. En los centros comerciales este último color distingue los marcos. Además de cuatro frentes largos se admiten hasta 24 paños comerciales de 5 a 24 m orientados al tren a menos de 220 m.

Con relieve activo, `terrain.flatten.road_bench` permite desactivar la corrección de avenidas. Requiere una malla de hasta 6 m y calzadas principales de al menos 6 m de ancho. Se activa a partir de un 5,5 % de pendiente transversal cerca de vías descubiertas. El cambio de cota se limita a 8 m de corte y 65 cm de relleno. Se excluyen los nodos de agua, edificios y la franja que sostiene el eje ferroviario. La precisión depende del modelo de elevación.

Se repitieron las [cuatro escenas y cámaras](entorno.md) con terreno cada 4 m, vegetación, tráfico, autos estacionados, texturas de 512 y la misma caché. Se desactivaron fotos, logos, aprendizaje automático, descarga de texturas, colisiones, grafo y LOD. Las dos cámaras adicionales usan las siguientes coordenadas de Godot en metros.

| Vista | Posición | Objetivo |
|---|---|---|
| Edificio K | 64.8, 13.2, −77.5 | −25, 11, −14 |
| Avenida España | −39.7, 4.1, 16.6 | 10, 14, 75 |

| Escena | MB antes → ahora | Triángulos antes → ahora |
|---|---:|---:|
| INACAP y USM | 29,39 → 29,49 | 430.424 → 431.838 |
| Florida Center | 48,35 → 48,42 | 771.059 → 772.005 |
| Plaza Vespucio | 49,12 → 49,29 | 790.995 → 793.281 |
| Casa Central | 47,64 → 47,83 | 817.074 → 822.659 |

Datos © [colaboradores de OpenStreetMap](https://www.openstreetmap.org/copyright).
