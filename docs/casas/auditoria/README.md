# Auditoría de exposición y cobertura

Se congeló el motor en `0f9a723` antes de evaluar el nuevo barrio. La comparación es con `7c60439`. **El método aún no permite declarar una fachada fiel.** El error medio baja al incluir las aproximaciones, a costa de la mitad de las aceptaciones. Para el subconjunto aceptado por ambos métodos el error empeora.

## Qué fallaba en Nantes este

La casa [85947556](https://www.openstreetmap.org/way/85947556) se proyecta hacia 349,36° desde la cámara de control. La proyección usa este y norte en metros, rumbo horario desde el norte y altura de cámara 2,2 m. Se verificaron el signo del rumbo, el ángulo vertical y el cruce de la costura esférica con pruebas de imagen sintética. La revisión visual de las [vistas reservadas](../vistas/README.md) confirma la manzana y el frente, sin garantizar la alineación píxel a píxel.

En la [toma con furgoneta](https://panoramax-storage-public-fast.s3.gra.perf.cloud.ovh.net/derivates/a0/27/a3/b1/fb98-46d1-8bc2-5056fdf0ffe6/sd.jpg) el área proyectada daba (250,250,246). Otras tres muestras daban rojos entre 153 y 161. El consenso descartaba el extremo pero reincorporaba el brillo de la muestra general de miniaturas. Eso llevó el panel a (251,225,200). Otra cámara, con incidencia de unos 50°, mostraba un horizonte inclinado pese a declarar inclinación cero.

- Se elimina el brillo de miniaturas. El ajuste toma la mediana de píxeles neutros en el anillo inferior de la esfera, con objetivo de gris lineal 18 %, corrección parcial y límite de un paso de exposición. Sin apoyo neutral suficiente conserva el valor de la pared. Es una hipótesis de exposición local.
- Se rechaza incidencia superior a 45°, canales casi saturados y soporte escaso en cualquiera de las dos mitades. Se conserva la prueba de rayos contra huellas. Se exige acuerdo de dos tercios de las vistas útiles y se descuenta la fracción disidente de la puntuación. Los reflejos no saturados, obstáculos móviles, errores de pose e imágenes inclinadas siguen siendo posibles.
- En las mismas dos casas del error inicial de 106,13, el error medio cae a 60,13. Las dos mejoran (130,18 → 66,18 y 82,07 → 54,07). La tercera pasa de estimada a aceptada pero empeora (34,31 → 51,02). Estas casas se usaron para diagnosticar el fallo.

## Escena reservada al norte de Nantes

Se seleccionó por cobertura potencial de cámaras y huellas, sin ver los píxeles ni anotar inmuebles. El generador recibió 43 cámaras de entrada y ninguna de la colección reservada `0d92d648-4a3c-43f1-8cd4-720e4997ddf6`. Para conservar el denominador se usó el proyector de control de 7c60439 en las dos versiones, sin normalizar las imágenes de control. Hubo 128 pares de foto y frente. En 30 la estimación de control alcanza 248 o más en al menos un canal. Las mediciones incluyen esas muestras y estiman repetibilidad entre capturas, sin una referencia calibrada de reflectancia.

| Subconjunto fijo | Casas | MAE anterior | MAE nuevo |
|---|---:|---:|---:|
| Todas, incluidas aproximaciones | 19 | 54,24 | 48,88 |
| Aceptadas por el anterior | 12 | 57,07 | 53,78 |
| Aceptadas por el nuevo | 6 | 52,49 | 44,89 |
| Aceptadas por ambos | 5 | 49,78 | 53,13 |

El MAE es el promedio por casa del error absoluto por canal sRGB del tinte de vértice exportado frente a las muestras reservadas, de 0 a 255. La cobertura pasa de 63,2 % a 31,6 %. Se abstuvo por falta de datos en cinco casos y por desacuerdo en ocho.

### Revisión visual

[Esfera de control](https://panoramax-storage-public-fast.s3.gra.perf.cloud.ovh.net/derivates/d9/29/fc/10/27b0-47b9-960b-f57e3436ab1c/sd.jpg) · [Vista de entrada](https://panoramax.openstreetmap.fr/derivates/11/29/c3/47/b2bd-446e-be68-93ffadc1d511/sd.jpg) · [Huella 85530470](https://www.openstreetmap.org/way/85530470)

Se muestra el frente aceptado con más vistas de control, desde la posición de la panorámica reservada, rumbo 325,18°. La imagen de control satura el muro blanco entre dos árboles. Las vistas de entrada muestran el muro a la sombra. El nuevo modelo lo oscurece y aumenta su error. El porche, la puerta, la división de ventanas y los árboles siguen siendo estimaciones.

| Antes | Después |
|---|---|
| ![Calle](north-calle-before.jpg) | ![Calle](north-calle-after.jpg) |
| ![Aérea](north-aerea-before.jpg) | ![Aérea](north-aerea-after.jpg) |

### Resultados por inmueble

Un apoyo de cero corresponde a una aproximación.

| OSM | Muestras de control | Apoyo anterior | Apoyo nuevo | MAE anterior | MAE nuevo |
|---|---:|---:|---:|---:|---:|
| [85530470](https://www.openstreetmap.org/way/85530470) | 10 | 5 | 2 | 51.00 | 85.67 |
| [85530620](https://www.openstreetmap.org/way/85530620) | 10 | 0 | 0 | 68.50 | 68.50 |
| [85530910](https://www.openstreetmap.org/way/85530910) | 8 | 4 | 3 | 49.40 | 21.60 |
| [85531358](https://www.openstreetmap.org/way/85531358) | 8 | 0 | 3 | 66.04 | 3.71 |
| [85531636](https://www.openstreetmap.org/way/85531636) | 3 | 0 | 0 | 24.67 | 24.67 |
| [85531889](https://www.openstreetmap.org/way/85531889) | 5 | 0 | 0 | 59.67 | 59.67 |
| [85531909](https://www.openstreetmap.org/way/85531909) | 5 | 2 | 0 | 118.67 | 53.00 |
| [85531926](https://www.openstreetmap.org/way/85531926) | 3 | 3 | 0 | 94.00 | 58.00 |
| [85532221](https://www.openstreetmap.org/way/85532221) | 8 | 3 | 2 | 84.81 | 96.15 |
| [85532441](https://www.openstreetmap.org/way/85532441) | 4 | 3 | 0 | 21.46 | 21.46 |
| [85532587](https://www.openstreetmap.org/way/85532587) | 5 | 2 | 3 | 46.03 | 12.97 |
| [85532993](https://www.openstreetmap.org/way/85532993) | 4 | 0 | 0 | 31.88 | 31.88 |
| [85533076](https://www.openstreetmap.org/way/85533076) | 8 | 0 | 0 | 80.40 | 80.40 |
| [85533131](https://www.openstreetmap.org/way/85533131) | 9 | 4 | 0 | 44.39 | 29.46 |
| [85533264](https://www.openstreetmap.org/way/85533264) | 10 | 5 | 0 | 18.45 | 15.05 |
| [85533476](https://www.openstreetmap.org/way/85533476) | 6 | 2 | 0 | 127.78 | 92.44 |
| [85533779](https://www.openstreetmap.org/way/85533779) | 9 | 4 | 2 | 17.65 | 49.28 |
| [85534022](https://www.openstreetmap.org/way/85534022) | 10 | 4 | 0 | 11.25 | 110.25 |
| [85534150](https://www.openstreetmap.org/way/85534150) | 3 | 0 | 0 | 14.61 | 14.61 |

### Reproducción y recomendación

Seguir la [receta anterior](../vistas/README.md) con directorio exclusivo, centro 47.231 -1.569, radio 70, nombre `north.glb` y el mismo caché de entrada en ambos directorios. Para congelar el proyector de control usar el guion nuevo con las bibliotecas de la versión anterior. Las imágenes son renders. Las fotografías se enlazan a Panoramax. Huellas © colaboradores de OpenStreetMap, ODbL.

```bash
# old apunta a un checkout independiente de 7c60439
PYTHONPATH="$old" python examples/casas_contraste.py "$root" "$root/after/north.json" 47.231 -1.569 70
blender -b -t 6 -P examples/casas_barrio_render.py -- "$root"/{before,after}/north.glb
```

Se probaron ambas versiones mediante `python -m mapgen generate` y Godot 4.7.2 sin interfaz. La escena pasa de 128 390 a 128 572 triángulos y mantiene 159 superficies. Las pruebas específicas y de regresión dieron 67 aprobadas y una omitida. No se repitió la suite completa ni se midió rendimiento en SMS2/Merval.

**Recomendación**. Mantener la salida como estimación. Para superar este límite hacen falta poses refinadas con puntos de control y nivelación, segmentación de ventanas, vehículos y vegetación antes de rectificar, y estimación conjunta de albedo e iluminación con exposiciones conocidas. Validar con paneles de color medidos en campo o tomas RAW calibradas y máscaras independientes por paño. Reservar barrios y secuencias de otros proveedores y examinar error a igual cobertura antes de activar afirmaciones de fidelidad.
