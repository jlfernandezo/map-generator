# Tercer ensayo · ¿se puede recuperar la pose con dos vistas y verificarla en una tercera?

**Decisión de producto. Mantener la pose de catálogo como estimación y abstenerse de generar geometría fotográfica.** En Lieja faltó paralaje útil en el control y en Toulouse la hipótesis empeoró la transferencia. El ensayo es externo a la generación. Conserva el selector opcional de cobertura y la caché del hito anterior.

El [protocolo y las seis capturas](../../examples/multiview/protocol.md) quedaron fijados en `4952eb0`. El estimador y la partición de prueba se congelaron en `642c3c4` antes de procesar las fotos. [Resultados y huellas digitales de los archivos](../../examples/multiview/results.json). Los umbrales no se variaron. Después del rechazo se midió también qué habría ocurrido con las poses descartadas. La repetición con caché reprodujo todos los valores iniciales.

## Qué se midió

Cada tripleta tiene dos panoramas extremos A y B y uno intermedio C. SIFT y correspondencias mutuas sobre la banda central de SD. Se reservó una columna de celdas de cada cuatro en A. Un ajuste robusto minimiza el error epipolar esférico en el resto. A fija la orientación del sistema. Se resuelven tres ángulos de B y la dirección de la traslación en dos grados de libertad, con priors GPS y de altura. La escala la aporta la separación GPS. El ajuste no identifica un error absoluto común de orientación ni puede medir la escala solo con imágenes.

C no interviene en el ajuste. Después se buscan ciclos de correspondencias A–B–C en las celdas excluidas y se triangulan los puntos desde los extremos. Se compara su dirección prevista en C con la dirección de la detección. La mediana usa el mismo conjunto antes y después. Se asigna una penalización de media vuelta a profundidades negativas o paralaje insuficiente. Se informa aparte cuántos puntos fueron utilizables. El GPS y la nivelación de C también tienen error. Cada ciudad aporta un solo recorrido, con posibles errores correlacionados.

| Control | Lieja | Toulouse |
|---|---:|---:|
| Pares mutuos A–B | 77 | 271 |
| Pares de ajuste | 39 | 212 |
| Compatibles a 3 px y con profundidad y paralaje válidos | 2 (5,1 %) | 106 (50 %) |
| Sectores con soporte | 1/8 | 8/8 |
| Ciclos reservados | 24 | 19 |
| Puntos utilizables antes → hipótesis descartada | 0 → 0 | 18 → 13 |
| Mediana angular en px equivalentes a 2048 px por vuelta | Sin medida | 9,00 → 18,55 |

En Lieja 21 de 24 ciclos tienen paralaje nominal inferior a 3° y los 24 se concentran en dos sectores. El valor 1024 del JSON es la penalización, no una distancia observada. En Toulouse el ajuste propuso un cambio vertical de −5,35 m entre cámaras de calle. El soporte quedó bajo el 60 % exigido y el error en C superó los 5 px. Una correlación entre imágenes no garantiza una trayectoria físicamente plausible.

**Mapa y vecinos.** Ambos rechazos se produjeron antes de consultar la planta para alinear los puntos. Por ello no se pueden atribuir estos fallos a una huella OSM desplazada ni estimar la tasa real de vecinos erróneos. El diagnóstico de planta descarta esquinas ambiguas y fachadas con un segundo edificio próximo, exige normales en dos direcciones y limita la traslación común. Incluso con suficientes puntos solo se observaría un desplazamiento relativo mapa–cámaras. Falta una referencia absoluta externa para identificar cuál está desplazado.

**Control sintético.** Con pose conocida, un sector oculto y una correspondencia desplazada de cada doce, las pruebas exigen errores inferiores a 0,5° y 0,2 m y mediana menor de 0,3 m en puntos 3D excluidos. Incluyen falta de base, profundidades negativas, muros paralelos, desplazamiento conocido de planta y vecino ambiguo. Son verificaciones matemáticas del código y no una cota de precisión real.

## Alternativa con cobertura local

Se consultaron 25 edificios del [servicio 3DBAG](https://docs.3dbag.nl/en/delivery/webservices/) en una ventana neerlandesa de 50 × 50 m. El [ejemplo](../../examples/multiview/laser.py) resta la cota de suelo a la mediana de cubierta de cada inmueble, usando los [atributos derivados del levantamiento AHN](https://docs.3dbag.nl/en/schema/layers/). Se exigieron calidad positiva, nube suficiente, extrusión estándar y validación LoD 2.2 sin incidencias.

[Resultados derivados por identificador de origen](../../examples/multiview/heights.json). Hay 13 registros AHN5 y 10 AHN4 utilizables, con alturas relativas entre 8,31 y 18,73 m. Los otros dos quedan sin altura verificada. La respuesta ocupó 207 091 bytes. Son alturas de un producto láser existente, sin verificación topográfica propia, asociación automática con OSM ni inferencia de surtidores, entradas o apoyos. En una integración futura debe comprobarse la identidad espacial, fecha y datum antes de usar estos datos. Si no hay correspondencia segura o cobertura, conservar la estimación actual con procedencia explícita.

Datos derivados de [3DBAG](https://3dbag.nl/) © 3D geoinformation research group y 3DGI, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Se filtraron registros y calcularon alturas relativas. Plantas locales derivadas de [OpenStreetMap, ODbL](https://www.openstreetmap.org/copyright). Fotos SD de [Lieja, Mizuna](../../examples/multiview/liege.geojson) y [Toulouse, barnes38](../../examples/multiview/toulouse.geojson), [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Los catálogos enlazan los originales. No se redistribuyen fotos.

## Coste y reproducción

Se utilizaron los extras existentes de fusión, sin servicios de pago. Seis fotos SD sumaron 1 902 572 bytes. En una CPU con OpenCV en un hilo el procesamiento tras descarga fue de 5,35 s para Lieja y 2,38 s para Toulouse. Al repetir hubo seis lecturas de caché y cero descargas. El tiempo de proceso excluye las peticiones HTTP y es independiente de los FPS.

Desde la raíz con Python 3.12, OpenCV headless 4.12.0.88, NumPy 2.2.6 y SciPy 1.17.0 en el ensayo. Los servicios vivos pueden actualizar archivos. Contrastar las huellas SHA-256 en orden A, C, B.

```bash
python -m pip install -e '.[fusion,dev]'
work=$(mktemp -d)
export OPENBLAS_NUM_THREADS=1
python examples/multiview/run.py "$work/cache" "$work/results.json"
python examples/multiview/laser.py 121600,487250,121650,487300 "$work/cache" "$work/heights.json"
python -m pytest -q tests/test_photo_multiview.py
```
