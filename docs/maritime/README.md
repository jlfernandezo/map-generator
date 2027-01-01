# Infraestructura portuaria

El generador usa los polígonos y ejes de OpenStreetMap. La consulta náutica opcional añade los muelles multipolígono, rompeolas, marinas, terminales de ferry y grúas. Sin esa respuesta quedan los elementos de la consulta principal. El JSON expone `stats.maritime.sites` y `works` con el identificador OSM, superficies recortadas, origen de la cota y márgenes de agua.

* Los usos se deducen de etiquetas de carga, puerto, terminal y señalización náutica. Se admiten contenedor, granel, petróleo, pesca, marina y ferry. Una etiqueta desconocida no justifica un modelo especializado. Se asignan bodegas y accesos cartografiados al recinto más pequeño que cubre su punto interior o cruza su vía. Se reutiliza la geometría de las capas de edificios y calles.
* La huella de cada pila debe caber en el patio y quedar libre de vías, agua, estructuras y edificios. Sin imagen solo se estiman pilas en polígonos de terminal de contenedores confirmados. Ver [patios y pruebas a nivel del tren](yards.md). Las grúas STS se orientan hacia el agua desde puntos o centroides cartografiados en terminales de contenedores. En su ausencia se conserva la inferencia por frente de atraque e imagen, marcada como estimación. El modelo de la grúa, incluido su ancho de vía, es aproximado. Las cuatro patas se comprueban por separado.
* Los polígonos mandan sobre los ejes. Sin ancho se estiman 8 m para rompeolas, 5 m para muelles y 2,4 m para pantalanes de marina. El retranqueo de la coronación se genera en alta y ultra. El modelo lejano por baldosas mantiene Piers y sustituye PortEquipment por la silueta PortDistant. Todo Piers ocupa una sola superficie. El equipo terrestre comparte hasta dos superficies, pintura y acero corrugado. La complejidad del contorno depende de OSM.
* Piers, Quays y PortEquipment son estáticos y quedan separados de Harbour. La flota descuenta la huella sólida, incluidos los ejes con ancho. Las alturas se miden en metros. Para pasar de la cota del JSON a Y local se resta origin.elevation_m. La lámina visible en reposo está 0,12 m por encima del nivel físico. Si falta ele se estima el tablero según el tipo y el suelo próximo. El valor water_m usa el mínimo del terreno del borde cuando falta una lámina plana cercana. No sustituye una sonda en un río.
* El ensayo de Godot mueve las mallas de agua entre +0,30 y −0,30 m y comprueba que las transformaciones terrestres permanecen fijas. No implementa ni ensaya el shader Gerstner, su reloj, pausa, muestreo de crestas entre baldosas ni flotación de embarcaciones.

## Comparación de estructuras fijas entre c0a1646 y c1b1845

Datos de [© colaboradores de OpenStreetMap, ODbL](https://www.openstreetmap.org/copyright) y [Mapzen Terrain Tiles](https://registry.opendata.aws/terrain-tiles/). Se convirtió la geometría de la API de mapas de OSM a la caché local de las consultas tras el rechazo de Overpass. Se comparan las mismas fuentes sin imagen aérea ni texturas de red. Los extractos no se distribuyen. La consulta en vivo puede devolver otros elementos.

Las áreas se calculan proyectando los triángulos horizontales del nodo Piers del GLB sobre XY geográfico local e intersectándolos con el polígono OSM recortado. El suelo base ya podía mostrar la silueta costera. Un cero indica que no había tablero de Piers sobre esa huella.

| Huella | OSM m² | Antes m² | Después m² |
|---|---:|---:|---:|
| [Molo de Abrigo, Valparaíso](https://www.openstreetmap.org/relation/14349712) | 10 627,50 | 0 | 10 627,50 |
| [Rompeolas de Barcelona](https://www.openstreetmap.org/relation/17687749) | 13 086,75 | 0 | 13 086,74 |
| [Rompeolas interior](https://www.openstreetmap.org/way/1551280505) | 1 564,73 | 0 | 1 553,01 |

El recorte de obstáculos retira 11,72 m² del último. En Valparaíso se detectaron 132 947,95 m² del [terminal](https://www.openstreetmap.org/relation/14349711) y siete grúas estimadas. El molo queda a 8,51 m con nivel hidrológico estimado de 5,57 m en su cuerpo de referencia. Las dos masas de mar del recorte difieren 0,19 m en el modelo de elevación. En [Marina Vela](https://www.openstreetmap.org/way/1552128916) los cinco ejes pasan de 1,60 a 0,65 m sobre el agua y la coronación de los rompeolas alcanza 2,20 m. Son estimaciones sobre el relieve de Mapzen. No se dispuso de cotas topográficas de obra ni de un inventario independiente de grúas.

Godot 4.5.1 Forward+, Vulkan por software, 1200 × 800, cámara ortográfica y sombras. Los draw calls son del cuadro completo con sus pases. El recuento de triángulos es del archivo completo.

| Lugar | Triángulos antes → después | Draw calls antes → después | Triángulos Piers |
|---|---:|---:|---:|
| Valparaíso | 729 767 → 729 887 | 2 276 → 2 281 | 0 → 120 |
| Barcelona | 88 791 → 88 861 | 300 → 301 | 309 → 379 |

El control de calidad urbano mantuvo los 5 errores y 77 avisos anteriores en Valparaíso, relativos a calles, veredas y un objeto flotante. Barcelona no registró incidencias.

### Valparaíso, antes y después

![Valparaíso](valparaiso.jpg)

### Barcelona, antes y después

![Barcelona](barcelona.jpg)

## Repetición

Con mapgen instalado, ejecutar en cada revisión con un nombre de salida propio. Conservar la caché de la versión nueva para auditar los dos GLB. La prueba de proyección lee archivos de mapgen sin partición en baldosas. Las coordenadas de cámara solo se utilizan para la revisión visual.

```bash
for site in "valparaiso -33.029 -71.628 550" "barcelona 41.3654 2.1874 300"; do
  read -r name lat lon radius <<< "$site"
  mapgen generate "$lat" "$lon" -r "$radius" --visual high --ground catalog \
    --no-download-textures --no-photos --no-ml-buildings --no-landmarks \
    --no-clouds --no-haze --cache-dir .mapgen-cache -o "$name.glb"
  python examples/maritime/audit.py "$name.glb" .mapgen-cache
  godot --path examples/maritime --rendering-method forward_plus --script render.gd -- "$PWD/$name.glb" "$name"
done
```

## Corrección del acceso al Molo de Abrigo

![Acceso en Valparaíso, antes a la izquierda y después a la derecha](pier-access.jpg)

En el [Molo de Abrigo](https://www.openstreetmap.org/relation/14349712) la losa de hormigón ocultaba parte de la [calzada de servicio](https://www.openstreetmap.org/way/375134812). La malla de los muelles fijos poligonales ahora cede la superficie a las calzadas a nivel y aceras generadas. No se recortan los pontones, los ejes de anchura estimada ni la reserva náutica de la obra.

En el recorte de 550 m de radio, la huella reservada mantiene 10 627,50 m². La losa visible mide 10 550,91 m² tras descontar los 76,59 m² de acceso registrados en `stats.maritime.works[].access_m2`. La intersección proyectada de las mallas GLB de calzada y losa pasó de 76,5934 a 0,0001 m² (residuo de precisión en el borde compartido). Con las aceras dio 0 m² en ambos casos. Se verificaron los mismos 41 avisos de veredas tapadas por edificios que en la base. Las grúas sobrevuelan la calzada con al menos 13,23 m de separación vertical en los cruces muestreados.

Comparación con `7e724fa` en Godot 4.5.1 Forward+. Piers pasó de 120 a 145 triángulos. La vista superior mantuvo 504 llamadas de dibujo. Se puede repetir con los mismos datos de Valparaíso de la primera prueba.

```sh
python examples/maritime/audit.py valparaiso.glb cache --access
godot --path examples/maritime --rendering-method forward_plus --script render.gd -- "$PWD/valparaiso.glb" pier-access
```
