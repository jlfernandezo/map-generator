# Filtro de altura y colindancias de #28

Este cambio sustituye la selección automática por identidad del [ensayo de ampliación](../ampliacion/README.md). La identidad sigue siendo necesaria. Sin una comprobación de altura adicional, el selector conserva el edificio original. El importador y el cálculo de terreno permanecen en #41.

## Orden para QA

1. Probar la regla en #28 con `python -m pytest -q tests/test_casas_altura.py`. El padre del cambio es `a9bc8c0a583cd66877bae835de2a7f8774fb5f96`.
2. Para evaluar sólidos, usar una copia temporal de #41 en `98bfec91172ef8a1fa69d341d23fc8eff2212d9c`, que ya incluye main `c0a1646435fb3512a4e8a44e204f35c8d63f5713`. Copiar desde #28 los módulos `mapgen/casas_registro.py` y `mapgen/casas_altura.py` y el adaptador `examples/casas_registro.py`. Estos archivos bastan para la selección sobre las salidas de #41. El código de integración de escenas y fotos no se incluye en este cambio.
3. Generar el informe de emparejamientos completo antes de filtrar. Para terreno suizo usar el contrato de #41 con `artificial_base` y la referencia documental de `examples/citymodel/terrain_check.py`. Ejecutar el selector con evidencia independiente de la muestra de evaluación. Generar de nuevo con el manifiesto residencial. Abrir los controles reservados solo después.

El adaptador `select(folder, name, provider, check=...)` recibe una función que devuelve un diccionario de mediciones por sólido o `None`. Invocar el ejemplo desde la línea de comandos sin esta función produce una selección vacía. Es un cambio intencional. Los comandos históricos sin evidencia de altura dejan de reproducir las sustituciones anteriores.

Ejemplo de uso con los módulos de #41, el recorte suizo ya preparado y dos matrices de puntos del vuelo de selección en el sistema local de la escena. Las columnas son este, norte y cota absoluta en metros. El ejemplo reutiliza la medición de #41 y conserva sus unidades.

```python
from casas_registro import select
from validate import measure  # examples/citymodel en PYTHONPATH

def decision(solid, obj):
    level = obj.get("terrain_level_m", solid.ground)
    return measure(solid, roof_2018, ground_2018, level)

rows = select(folder, "zurich", "gwr", check=decision)
```

Se usaron los retornos de clases 6 y 2 de [swissSURFACE3D](https://www.swisstopo.admin.ch/en/height-model-swisssurface3d) de 2018 en las teselas 2683-1247 y 2685-1246. Los retornos de 2024 quedaron fuera de la decisión. Son campañas distintas de swisstopo y pueden compartir procedencia con otros productos de terreno. Los resultados históricos de 2024 se conocían, por lo que no es una validación prospectiva ciega. El llamante debe verificar la independencia y procedencia del insumo.

## Decisión y resultados

Se requieren al menos 30 muestras de suelo y 30 de cubierta, cobertura del 80 % del interior y error medio de planos de techo de hasta 1 m. La altura propuesta debe ser estrictamente mejor en ambos extremos del intervalo de ±1 m alrededor de la medición. Se rechazan los datos ausentes y no finitos. Si una sustitución aumenta el área de intersección con otra huella en más de 0,01 m², se revierte y se vuelven a comprobar los vecinos hasta estabilizar el conjunto.

[Auditoría por inmueble](audit.csv) de la integración local. Se evaluaron 76 pares en cinco escenas. De 22 candidatos residenciales se conservaron 10 cambios. Hubo 7 abstenciones sin medición adicional (Delft oeste y Múnich), 1 sin ventaja clara y 4 por colindancia, incluidas dos en cascada. Augsburgo no tenía candidatos. La columna de error de cubierta evalúa la propuesta aunque se haya descartado.

En las 15 casas suizas, incluidas las abstenciones, el error absoluto medio frente al vuelo de 2024 pasó de 5,273 a 1,272 m sin regresiones en esa muestra. En OSM 78521310 se mantuvieron 7,462 m frente a una propuesta de 8,884 m. El vuelo de 2018 indicó 7,659 m y el control posterior 7,780 m. Estos resultados no acreditan posiciones de ventanas ni garantizan la misma precisión en otros lugares.

Fuentes y condiciones de uso en [registro](../registro/README.md) y [ampliación](../ampliacion/README.md). © colaboradores de OpenStreetMap, ODbL. Federal Office of Topography swisstopo.
