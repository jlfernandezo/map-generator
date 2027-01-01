# Posiciones civiles observadas

`mapgen generate` acepta una instantánea local y opcional. El GLB funciona sin red, claves, cuenta ni receptor. El barco conserva las coordenadas y la orientación de una observación fechada. La flotación cambia la altura y actitud del casco. No se proyecta una ruta a partir de la velocidad. Las dimensiones proceden del informe y la silueta es una interpretación de la clase de buque.

## Ensayo en Helsinki

Source: [Fintraffic / digitraffic.fi](https://www.digitraffic.fi/en/marine-traffic/ais/), licencia [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Los [términos](https://www.digitraffic.fi/en/terms-of-service/) permiten uso comercial con atribución. El [archivo de ejemplo](../examples/ais_helsinki.json) y la visualización derivada conservan este crédito. Son una selección de tráfico civil de pasajeros con unión de posición y ficha, anonimización, conversión de unidades y representación con modelos propios. Datos tal como se ofrecen, sin garantía, inadecuados para navegación. El ejemplo de datos no se relicencia bajo MIT. Costa y muelles © [colaboradores de OpenStreetMap, ODbL](https://www.openstreetmap.org/copyright).

La respuesta de posiciones marcaba `dataUpdatedTime=2027-01-01T13:55:26Z`. Se usa esa fecha de la fuente para la reproducción, sin certificar la hora del transmisor ni afirmar que son ubicaciones actuales. Se cruzaron tres registros de pasajeros de tipo 60, de 28, 34 y 35 m. Dos quedaron fuera de la máscara admisible o de la separación entre cascos. El aceptado informó 34 × 8 m, calado 3,9 m, rumbo 177°, 0 kn, a las 13:55:22,085 UTC. No se desplazó ninguno para hacerlo caber.

| Mismo sector y cámara | Cascos en mapa | Llamadas | Primitivas del cuadro |
|---|---:|---:|---:|
| Sin fichero | 6 procedimentales | 26 | 345575 |
| Instantánea a las 13:55:26 UTC | 1 observado | 29 | 369917 |
| Reproducción a las 14:10 UTC | 6 procedimentales | GLB idéntico al primero | GLB idéntico al primero |

Arriba se ve el sector sin observaciones, abajo el ferri con fecha. La cámara encuadra el punto observado. Las seis embarcaciones procedimentales se encuentran fuera de esta vista. Se usaron únicamente vías náuticas de OSM, sin DEM ni ortofoto.

![Comparación en Godot 4.5.1 Forward+](buques/helsinki.jpg)

Para repetir el ensayo sin conexión, preparar una caché aislada con un extracto PBF local de Helsinki que cubra la terminal. La prueba usó el [mapa OSM](https://api.openstreetmap.org/api/0.6/map?bbox=24.943,60.161,24.968,60.173) convertido a PBF con osmium. Las ediciones posteriores de la costa pueden cambiar los descartes.

```sh
export PYTHONPATH=.
python examples/vessel_cache.py helsinki.osm.pbf /tmp/hel-cache 60.167 24.9556 --radius 160
python -m mapgen generate 60.167 24.9556 --radius 160 --offline --cache-dir /tmp/hel-cache \
  --resolution 1 --visual ultra --no-download-textures --texture-size 128 \
  --no-buildings --no-roads --no-trees -o /tmp/helsinki.glb \
  --ais-snapshot examples/ais_helsinki.json --ais-at 2027-01-01T13:55:26Z --ais-max-age 300
godot --path docs/godot --rendering-method forward_plus --resolution 1024x576 \
  -s res://tests/vessel_capture.gd -- /tmp/helsinki.glb
```

## Importación independiente del proveedor

El JSON local funciona como caché de las observaciones. Se retienen hasta dos lecturas en memoria por ruta, fecha de modificación y tamaño. No se almacena ninguna credencial. Se admiten ficheros de hasta 16 MiB. Usar una exportación autorizada, filtrada a barcos civiles no sensibles y recortada a la zona de interés. Usar alias locales en vez de identificadores marítimos. El adaptador no determina titularidad ni permisos a partir de una transmisión.

* La raíz contiene `schema: "mapgen-ais-1"`, un texto público de atribución sin credenciales en `attribution`, el booleano `synthetic` y una lista `reports`. Marcar expresamente las pruebas sintéticas. La atribución se añade al mapa si se renderizó alguna observación. Conservarla también junto al mapa publicado.
* Cada fila requiere `track` (alias local), `civil: true`, `sensitive: false`, `observed_at` ISO 8601 con zona, `lat`, `lon` WGS84, `type` AIS entero, `length_m`, `beam_m`, `sog_kn` y `heading_deg` respecto del norte real. El calado declarado `draft_m` es opcional. Si falta se estima por proporciones y se indica con `draft_reported=false`. No se infiere profundidad navegable.
* Para coordenadas del centro usar `reference: "center"`. Para una antena, dar `antenna_m` con distancias A a proa, B a popa, C a babor y D a estribor. Deben sumar las dimensiones. Con centro conocido, si falta rumbo o vale 511, se admite `cog_deg` como aproximación desde 2 kn. Se registra qué ángulo se utilizó. Las posiciones sin orientación suficiente se omiten.
* Clases admitidas en esta versión: 30 pesca, 52 remolcador, 60/69 pasajeros, 70/79 carga, 80/89 cisterna. Para carga solo se especializa como `container` o `bulk` si se proporciona el campo adicional `subtype` verificado. Se rechazan clases militares, policiales, desconocidas, categorías peligrosas explícitas y proporciones incompatibles con el catálogo. Un tipo AIS no acredita por sí solo el uso civil.
* Se conserva el último mensaje por alias en el intervalo entre el instante solicitado menos la caducidad y dicho instante. Sin `--ais-at` se utiliza la hora UTC del generador. La caducidad se evalúa en cada generación, con valor inicial 300 s y límites de 1 a 3600 s. Un GLB exportado sigue siendo una instantánea fechada.
* Se valida el rectángulo orientado con margen de 65 cm contra el agua, el recorte del mapa, los muelles y las observaciones más recientes. Si al menos una es válida se desactiva el relleno procedural y la detección de barcos por imagen en ese mapa. Si no queda ninguna, se informa el motivo en `ais` y `notes` y se retoma la generación habitual. Una ruta explícita ilegible o un formato raíz incorrecto generan error. La máscara de agua depende de los datos de costa disponibles.
* `extras.mapgen_ais` registra fecha, velocidad, tipo, ángulo y procedencia del calado, sin alias ni nombres. `extras.mapgen_vessel` mantiene el contrato de flotación y LOD. El JSON de escena distingue aceptados, dibujados y descartes.

Para convertir dos descargas autorizadas de los endpoints públicos [locations](https://meri.digitraffic.fi/api/ais/v1/locations) y [vessels](https://meri.digitraffic.fi/api/ais/v1/vessels), seguir las instrucciones de Digitraffic sobre identificación del cliente, compresión gzip y límites. Revisar localmente los buques y preparar una lista privada de MMSI civiles aprobados, uno por línea. El conversor cruza metadatos próximos en el tiempo, usa `timestampExternal` en milisegundos y convierte calado en decímetros a metros. No distribuir la lista ni la descarga íntegra.

```sh
python examples/ais_fintraffic.py locations.json vessels.json aprobados.txt instantanea.json
```

## Cobertura y permisos

| Fuente | Resultado de la revisión |
|---|---|
| Fintraffic | Verificada la importación de observaciones de Finlandia. No acredita cobertura de Chile. |
| [OpenSeaFeed](https://openseafeed.com/docs) | [README](https://github.com/BetterInc/openseafeed/blob/4210d4f990b6489208912ed02de98006f6a61366/README.md) declara datos CC BY 4.0 y software Apache 2.0. Acceso anónimo documentado. La tabla indica 10 min para la instantánea gratuita, mientras [la implementación](https://github.com/BetterInc/openseafeed/blob/4210d4f990b6489208912ed02de98006f6a61366/services/snapshotter/src/main.rs) sirve la última y retiene estados hasta 24 h. El reloj relevante es el de cada posición. |
| [DIRECTEMAR / SITPORT](https://www.directemar.cl/directemar/servicios-online/situacion-portuaria-sitport) | Información de situación portuaria. No se verificó autorización comercial para redistribuir coordenadas AIS por buque. |
| [MarineTraffic](https://servicedocs.marinetraffic.com/tag/AIS-API/) | API contractual de Kpler. Hace falta confirmar expresamente almacenamiento, uso comercial y distribución en GLB. |
| [Datalastic](https://datalastic.com/pricing/) | Referencia Starter de 199 €/mes por 20000 créditos. [Condiciones](https://datalastic.com/terms-of-services/) para productos con valor añadido limitan la extracción de los datos subyacentes. Las transformaciones GLB son extraíbles. |
| [VesselFinder](https://www.vesselfinder.com/realtime-ais-data) | Referencia de 175 € por 5000 créditos, vigencia de 12 meses. Un registro AIS cuesta un crédito, los datos maestros se cobran aparte. [Condiciones](https://www.vesselfinder.com/terms) sujetan el uso público y la divulgación a los permisos del plan. |

Los precios son orientativos, no ofertas ni permisos de redistribución. No se abrió ninguna cuenta ni se contrató servicio alguno. Se excluyeron opciones que requieren aportar una estación y fuentes sin licencia comercial adecuada.

El intento anónimo de acceder a `GET https://api.openseafeed.com/v1/snapshot` dio HTTP 403. El proxy rechazó también la conexión a `wss://stream.openseafeed.com/v1/stream` antes de poder enviar las dos suscripciones previstas. Las áreas eran Valparaíso (−33,05 a −32,99, −71,65 a −71,56) y Helsinki (60,13 a 60,19, 24,89 a 25,01). No se pudo medir cantidad, antigüedad ni tamaño de las observaciones de esa red. No es evidencia de ausencia de tráfico. El [inventario de conectores](https://github.com/BetterInc/openseafeed/blob/4210d4f990b6489208912ed02de98006f6a61366/docs/feeds-research.md) incluye Digitraffic, Kystverket, DMA y una fuente ya cerrada, [AISStream](https://aisstream.io/). La [oferta abierta noruega](https://www.kystverket.no/en/sea-transport-and-ports/ais/access-to-ais-data/) utiliza NLOD y excluye pesqueros menores de 15 m y embarcaciones de recreo menores de 45 m por privacidad. La [autoridad danesa](https://www.dma.dk/safety-at-sea/navigational-information/ais-data) anuncia descarga histórica gratuita, lo que por sí solo no demuestra un permiso de redistribución comercial. No se verificó una cadena de derechos de redistribución para el conjunto, ni atribución por origen en cada fila. No se incorporaron esos datos.

Para Valparaíso y otros puertos se necesita un archivo autorizado de la zona, con fecha, dimensiones, referencia de antena o centro, rumbo y derechos de almacenamiento y publicación. No se presupone cobertura mundial.

### Opciones para Valparaíso sin receptor

**No se confirmó una opción gratuita con tráfico civil reciente de Valparaíso y permiso para almacenar y redistribuir posiciones en un juego comercial.** No se verificó un conjunto con esos campos y permisos en [Datos.gob.cl](https://datos.gob.cl/). [Sernapesca](https://www.sernapesca.cl/informacion-utilidad/monitoreo-satelital-de-naves-y-embarcaciones-pesqueras/) publica seguimiento satelital pesquero (VMS) mensual. La [programación de Puerto Valparaíso](https://pln.puertovalparaiso.cl/pln/) y SITPORT aportan contexto operativo. Ninguno de esos antecedentes basta para reconstruir el tráfico civil del puerto a una hora dada.

Las tarifas públicas de arriba y las siguientes corresponden al acceso al servicio. Una captura de pantalla y una instantánea con coordenadas recuperables en un GLB plantean permisos distintos.

| Servicio | Indicio de cobertura local | Uso en un juego, caché y reproducción |
|---|---|---|
| Datalastic | Consultas por zona y consumo por registro. Sin garantía local verificada. | Las cláusulas 8 y 12.4 permiten visualizaciones de valor añadido que impidan extraer los datos. Exigen borrar las copias al terminar el servicio, salvo obligación legal. Haría falta una autorización adicional para entregar mapas recuperables o replays permanentes. |
| VesselFinder | Hay [ficha del puerto](https://www.vesselfinder.com/ports/CLVAP001). Falta confirmar la cobertura efectiva del plan para la bahía. | Las secciones 7 y 8 sujetan retención y uso por terceros al contrato. La [tarifa por créditos](https://api.vesselfinder.com/docs/faq.html) por sí sola no autoriza publicar en el juego, distribuir derivados ni guardar instantáneas fuera del plazo pactado. |
| [Open Waters](https://openwaters.io/ais/pricing/) | Region cuesta 24 USD/mes o 240 USD/año por hasta 2500 grados cuadrados y 10 flujos. Fleet solo filtra por identificadores. Según las [preguntas frecuentes](https://openwaters.io/ais/faq/) pagar no añade receptores. Falta confirmar señal en Chile. | El nivel personal gratuito excluye el uso comercial. Region permite acceso comercial al servicio. Los [términos](https://openwaters.io/terms/) y las [licencias por origen](https://openwaters.io/ais/faq/license/) requieren conservar `source` por registro al almacenar o exportar, identificar las fuentes en la vista o panel vinculado y acompañar las capturas con créditos. |

De las ofertas por área revisadas, Open Waters Region sería la primera a evaluar si se confirma cobertura. Antes de usarla habría que filtrar fuentes y conservar su procedencia por fila desde la conversión. Para la base de voluntarios, las recepciones individuales se ofrecen bajo CC0 y la base agregada bajo ODbL. El almacenamiento interno por sí solo no obliga a compartir. Si se publica una base derivada o un mapa hecho a partir de ella, hay que atender las obligaciones de ofrecer la base o sus cambios en formato legible por máquina y con licencia compatible. Cada otra fuente conserva sus condiciones. No se activó ningún servicio ni se validó la redistribución de datos locales.
