# Reserva de portales

Se fijan estos recortes antes de comparar las claves de parcela o mirar las fotos. Se eligieron a partir de cobertura de entradas certificadas y de metadatos de cámara, sin seleccionar viviendas individuales. Se conservan las 152 filas de [identidad](../identidad/README.md) como control histórico, sin reetiquetarlas.

| Contexto | INSEE | Centro en grados | Radio del cuadrado |
|---|---|---|---|
| Richelieu | 37196 | 47.0138, 0.3219 | 70 m |
| Châteaubriant | 44036 | 47.718, −1.3765 | 70 m |

Se evalúa cada entrada municipal certificada de la Base Adresse Nationale dentro del recorte, incluso si falta coincidencia. El enlace publicado a parcela se separa antes de inferir. Se compara contra el polígono principal de edificación más próximo y su parcela dominante. Se informa también la asignación por parcela que contiene el portal, el paso por una secuencia de tres frentes consecutivos del mismo lado y la disponibilidad de una cámara con línea de vista al conjunto. Cobertura, aciertos, errores y abstenciones se indican para cada paso. Una clave de parcela compartida solo comprueba la parcela. No garantiza la identidad de la construcción dentro de ella.

No se utilizarán las fotos de control para ajustar la regla. Se mantiene fuera de la generación la secuencia más numerosa de cada escena. Una coincidencia visual entre fotos no demuestra el número de puerta. En ausencia de una identidad demostrable no se sustituyen geometrías o materiales. Las huellas de uso desconocido quedan sin clasificar.
