# Portal, parcela y frente de calle

**Ninguna fachada nueva verificada.** En dos recortes franceses hay 117 entradas certificadas y 108 tienen una única parcela de referencia. El enlace estricto acierta 71 y deja sin resolver las otras 37 evaluables. Cuatro entradas ofrecen panorámica candidata y otras cuatro ofrecen control. No coinciden. La vía fotográfica se detiene aquí. El ensayo queda separado de la generación y no cambia las estimaciones del motor.

| [Richelieu](richelieu.csv) | [Châteaubriant](chateaubriant.csv) |
|---|---|
| ![Plano de Richelieu](richelieu.png) | ![Plano de Châteaubriant](chateaubriant.png) |

En crema las parcelas y en gris las huellas de construcción sólida. Los puntos verdes tienen una huella propuesta y los naranjas quedaron fuera o sobre límites compartidos. Los puntos grises son cámaras. Los rayos azules indican vistas candidatas y los rosados la secuencia reservada. Cada abanico apunta al frente central y sus vecinos. Norte arriba. Datos de BAN, Cadastre Etalab y posiciones de Panoramax.

## Resultados por entrada

Se fijaron [zonas y protocolo](protocolo.md) en `1daa1e7` y el algoritmo en `e9c5157` antes de cotejar las claves. El orden de cada celda es acierto / discrepancia / sin clave única / abstención. Los tres primeros suman la cobertura. Los CSV incluyen todas las entradas como C, D, ? y guion respectivamente. Solo se puntúa la **parcela** declarada en BAN. No se ha validado la huella individual, su uso ni la imagen de una puerta. El control forma parte del mismo registro administrativo que el portal y no es una medición de terreno independiente.

| Método | Richelieu (61) | Châteaubriant (56) | Cobertura /117 | Aciertos /108 | Falsos entre asignaciones evaluables |
|---|---|---|---|---|---|
| Huella más cercana, parcela dominante | 50/3/8/0 | 54/1/1/0 | 117 | 104 (96,3 %) | 4/108 (3,7 %) |
| Contención única | 16/0/3/42 | 55/0/1/0 | 75 | 71 (65,7 %) | 0/71 |
| Con huella en el lote | 16/0/3/42 | 55/0/1/0 | 75 | 71 (65,7 %) | 0/71 |
| Terna ordenada | 5/0/1/55 | 16/0/0/40 | 22 | 21 (19,4 %) | 0/21 |
| Con panorámica candidata | 0/0/1/60 | 3/0/0/53 | 4 | 3 (2,8 %) | 0/3 |
| Con panorámicas en ambos grupos | 0/0/0/61 | 0/0/0/56 | 0 | 0 | Sin denominador |
| Exploratorio posterior, huella en lote o estimación más cercana | 51/2/8/0 | 55/0/1/0 | 117 | 106 (98,1 %) | 2/108 (1,9 %) |

La tasa de falsos positivos por par portal–parcela usa las 19 058 alternativas incorrectas del recorte ampliado 45 m (53 × 206 y 55 × 148). Resulta 4/19 058 (0,021 %) para proximidad, cero para los pasos estrictos y 2/19 058 (0,010 %) para la combinación posterior. Hay muchos negativos lejanos, de ahí la importancia de mostrar también los errores entre las asignaciones. La tasa visual es indeterminada.

La estimación combinada del CSV (`estimate`) conserva 42 inferencias por proximidad. Sus dos correcciones afectan a [una escuela](https://www.openstreetmap.org/way/63691038) y [una huella de uso desconocido](https://www.openstreetmap.org/way/273809528). **No demuestran mejora en casas.** Quedan dos fallos en Richelieu, claves abreviadas `f6c02386e1df062a` y `dade1dd4b5192c52`. Allí los 37 portales evaluables sin contención están a 0–2,2 m de su parcela declarada (redondeo a decímetros). No se desplazaron los portales para recuperar aciertos.

## Decisiones y límites

- El adaptador separa `cad_parcelles` de las entradas antes de inferir. Admite una clave de 14 caracteres para puntuar. Para cada entrada se busca una parcela única que cubra el punto y una construcción de tipo 01 con más del 80 % de su área dentro. Se descartan distancias superiores a 25 m y empates a menos de 1 m. Se cruza la huella con OSM solo si hay una intersección sobre unión superior a 0,7 y única. De las 75 propuestas hay 72 entradas con `building=yes`, dos con `apartments` y una con `school`. Varias entradas pueden compartir edificio.
- El módulo genérico trabaja en metros. Ordena por vía y paridad, comprueba tres parcelas distintas y el orden de portales y centroides. Usa como ancla el punto del contorno más próximo al portal. Los vecinos son consecutivos en la muestra. Puede haber accesos sin registrar y la paridad no siempre identifica el lado de calle.
- Se proyectan las tres anclas según el rumbo de la panorámica, exigiendo orden angular, incidencia transversal y líneas de vista libres de huellas. Se usaron 46 y 14 cámaras de entrada frente a 37 y 19 reservadas respectivamente. La búsqueda de control retira la colección más numerosa antes de generar. Los enlaces y ángulos del CSV son hipótesis. La geometría 2D no detecta todas las obstrucciones ni corrige la pose. No se abrió la imagen para elegir umbrales. Las cuatro candidatas son de uso desconocido.
- Los [152 controles previos](../identidad/README.md) permanecen intactos. En los 141 nuevos de aquel ensayo la propuesta cayó de 8 a 6 aciertos, de 12 a 10 falsos y de 34 a 27 sugerencias. No se imputaron portales franceses a esas escenas ni se mezclaron métricas visuales con administrativas.
- Siguiente prueba recomendada para el contrato georreferenciado de #41: usar un identificador de edificio enlazado oficialmente a direcciones y uso residencial, polígonos y alturas o LOD2 con datum y fecha. Conservar el fallback en lotes con varias edificaciones sin identificador. Para validar identidad visual hacen falta dos recorridos con poses calibradas que cubran los mismos portales, con verificación independiente del número y el frente.

## Reproducción

[Base Adresse Nationale](https://www.data.gouv.fr/datasets/base-adresse-nationale) y [Cadastre Etalab](https://www.data.gouv.fr/datasets/cadastre), Licence Ouverte. También [OpenStreetMap](https://www.openstreetmap.org/copyright) © colaboradores, ODbL y [Panoramax](https://panoramax.fr/) según cada ficha. Solo se publican diagramas y resultados, sin fotos. Las fuentes vivas cambian. Ver [sumas de los seis archivos](sha256.txt). Ejecutar desde la raíz con mapgen instalado y Matplotlib opcional para los planos.

```bash
mkdir -p /tmp/geo28
for spec in '37196 richelieu 47.0138 0.3219' '44036 chateaubriant 47.718 -1.3765'; do
  read -r code town lat lon <<< "$spec"
  dept=${code:0:2}
  dir=/tmp/$town
  curl -fL "https://adresse.data.gouv.fr/data/ban/adresses/latest/csv/adresses-$dept.csv.gz" -o "/tmp/geo28/a$dept.gz"
  for kind in parcelles batiments; do
    curl -fL "https://cadastre.data.gouv.fr/data/etalab-cadastre/latest/geojson/communes/$dept/$code/cadastre-$code-$kind.json.gz" -o "/tmp/geo28/$code-$kind.gz"
  done
  python examples/casas_validacion.py "$dir" "$lat" "$lon"
  mkdir -p "$dir/cadastral"
  python -m mapgen generate "$lat" "$lon" -r 70 --offline --cache-dir "$dir/train" --parked-cars --no-download-textures --no-ml-buildings --no-landmarks --pedestrians --texture-size 256 -o "$dir/cadastral/$town.glb"
  python examples/casas_catastro.py /tmp/geo28 "$code" "$dir/cadastral/$town.json" --plot "$dir/plan.png" > "$dir/results.csv"
done
```

Los dos GLB coincidieron byte a byte con `4776c6c`. Godot 4.5.1 en modo headless abrió los dos (70 mallas y 125 superficies, 61 y 108) y las ocho escenas de control anteriores. No se midieron FPS ni llamadas de dibujo. Pruebas de casas, fachadas, techos y fotos de rama, 75 aprobadas y una omitida.
