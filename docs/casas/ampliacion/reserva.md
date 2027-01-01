# Ampliación de la prueba residencial

Antes de cruzar las fuentes se reservan tres cuadrados de 170 m de lado, con los mismos parámetros de la CLI del ensayo anterior. Se eligen barrios fuera del centro histórico, sin filtrar los emparejamientos por sus resultados. Se mantienen Delft centro y Zúrich centro como controles previos.

| Zona | Latitud | Longitud |
|---|---:|---:|
| Delft oeste | 52.0105 | 4.343 |
| Zúrich este | 47.3665 | 8.566 |
| Augsburgo oeste | 48.3605 | 10.8725 |

Se evalúa el registro sobre todos los emparejamientos de #41. Se declaran también edificios totales y rechazos anteriores. Se separan los controles de identidad de OSM, las comparaciones de área contra registro y de altura contra campañas de elevación. Campos de procedencia común no son mediciones independientes. Para el nuevo país sin censo de unidades se requiere corroboración del tipo casa y dirección en OSM. En ese caso la dirección pasa a ser predictor, no se cuenta como control.

En Augsburgo ninguno de los seis pares tiene etiqueta de casa individual. Se mantiene el recorte completo como control y se añade, antes de abrir sus datos, Trudering en Múnich (48.1192, 11.6776) con el mismo criterio y radio.
