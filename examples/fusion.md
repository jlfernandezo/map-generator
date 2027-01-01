# Fusión de fotos de un mismo edificio

Una carpeta por edificio. Usar fotos propias o con licencia compatible y
salidas nuevas, privadas. Se necesitan dos tomas distintas como mínimo. En
esta ruta la agrupación por edificio viene del usuario o del catálogo. No se
resuelve la identidad de edificios mezclados. Los modelos son para revisión
y no reemplazan reglas del mapa.

Desde la raíz del proyecto, descargar los pesos según [recognize.md](recognize.md).

```sh
python -m pip install -e '.[fusion]'
python -m mapgen.fusion u2netp.onnx fotos salida --height 75 --width 38 --recess 0.9
blender -b -P examples/render_fusion.py -- salida
```

Las tres dimensiones son metros. El primer ejemplo usa escala aproximada y
retranqueo de referencia del piloto [Cruz del Sur](volumes.md). Se ingresa solo
la anchura máxima de la planta cuadrada. No se usa el JSON del modelo manual.
El CLI conserva report.json por imagen, escribe fusion.json y, si hay evidencia,
model.glb. Las fotos de la torre regular deben mostrar la misma esquina. Para
otros edificios se puede ejecutar sin las tres dimensiones. Si se detecta la
retícula y faltan medidas el sistema pide revisión.

## Retícula y diagonales

- Cada observación usa el detector de esquinas y paños. Se exige acuerdo
  en las bandas, variación limitada del ensanchamiento y al menos dos vistas
  con candidatos de soporte. El número de vanos aproxima los ciclos visibles
  redondeando hacia arriba por los vanos parciales de borde.
- Se ajusta una altura inferior común del bloque y una cámara por imagen a seis
  esquinas, suponiendo cámara a 1,7 m y sin alabeo. Los siete parámetros son
  azimut y elevación en radianes, distancia horizontal en metros, focal y
  centro principal en píxeles a 800 px de ancho y altura de cámara. La RMSE
  corresponde al ajuste sobre los mismos puntos, no a un control independiente.
  Se rechazan ángulos separados por menos de 4 grados y ajustes deficientes.
- El detector de segmentos de OpenCV mide diagonales bajo el bloque. Se
  proyectan abanicos de apoyos como los de volumes.build. Se ajustan ancho del
  núcleo y arranque común con pérdida robusta sobre distancias de los extremos
  al segmento más cercano. Varias líneas pueden corresponder a una misma pieza.
  Se exige una mediana de error inferior o igual a 7 px y al menos 10 segmentos
  a menos de 6 px. El ajuste estima dimensiones dentro de esta familia de
  estructuras. No recupera libremente su topología.
- Los pilares y losas tienen espesores proporcionales estimados. El vidrio está
  retranqueado geométricamente con el valor externo. Los colores se obtienen
  de los percentiles de los paños. Las caras traseras y sus apoyos se completan
  por simetría. No hay interiores ni accesos reconstruidos.

## Envolventes de otras tipologías

```sh
python -m mapgen.fusion u2netp.onnx fotos_torre salida_torre --sides 8
python -m mapgen.fusion u2netp.onnx fotos_ovalo salida_ovalo --sides 0 --axis-ratio 0.899
```

Sin retícula reconocible se usa el ancho mediano normalizado por altura entre
vistas compatibles. El extremo inferior oculto se recorta, no se extruye hasta
una cota de terreno desconocida. Altura de salida de una unidad. La planta es
un supuesto externo regularizado de 4, 8 lados o elipse discretizada en 32 lados.
La textura toma detalle de la vista más cercana al tono conjunto, se ajusta por
altura y se repite en espejo. No se mide el relieve de estas fachadas. Las
fotos pueden incluir reflejos y obstrucciones. Esta ruta no estima cámaras.
El render de Blender usa cuatro órbitas de referencia, y para las cámaras
ajustadas del primer modo genera además imágenes a 600 × 900 para fotos 2:3.

## Comprobación privada

En Cruz del Sur se usaron cuatro fotos. Las medidas ajustadas fueron
11,90 m hasta la primera losa y 14,38 m de lado del núcleo. Mediana
de distancia de diagonales de 3,21 px. Al retirar la vista de mayor azimut,
las tres restantes no superan la prueba de separación angular. Los valores
dependen de las dimensiones de partida. Los tres lotes internacionales
produjeron envolventes, con aproximaciones de planta de referencia de
[Torre Glòries](https://www.socotec.es/en/client-project/torre-glories) y
[The Shard](https://www.permasteelisagroup.com/historic-project/the-shard/).
Para Taipei 101 se usó la planta cuadrada predeterminada.

```sh
python -m pytest tests/test_fusion.py tests/test_recognize.py tests/test_volumes.py
```
