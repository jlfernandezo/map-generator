# Casas con dirección oficial y volumen LoD2

El selector de #28 aceptó **7 de 60** emparejamientos geométricos de [#41 en 6f8383d](https://github.com/jlfernandezo/map-generator/tree/6f8383d7153ca308cf420c0f7ee026a7b1a3ee7e/docs/citymodel). En cuatro casas coinciden las referencias BAG de OSM y en dos la calle y el número. En una falta el número para comprobarlo. Ninguno de los 13 edificios de uso no residencial ni de los 36 mixtos entró en la selección. Las clases oficiales alimentan la regla, de modo que esto comprueba la exclusión y no estima el error del propio registro.

| CLI sin LoD2 | CLI con selección residencial sobre #41 |
|---|---|
| ![Delft antes](delftbefore.jpg) | ![Delft después](delftselected.jpg) |
| ![Zúrich antes](zurichbefore.jpg) | ![Zúrich después](zurichselected.jpg) |

Renders Blender de los GLB sobre terreno plano, sin fotografías. Misma cámara en cada par, centrada en el objeto seleccionado más próximo al origen. En Delft cambia la cubierta junto a la torre y en Zúrich la casa alargada junto al río. Se conservan las superficies de cubierta de la fuente. Color, materiales y ventanas son aproximaciones del motor. Hay paños sin ventanas y las entradas registradas son metadatos, todavía sin geometría de puerta.

## Cobertura y controles

| Etapa | [Delft por inmueble](delft.csv) | [Zúrich por inmueble](zurich.csv) |
|---|---:|---:|
| Edificios en escena | 156 | 32 |
| Emparejamientos previos de #41 | 44 | 16 |
| Uso exclusivo residencial entre esos pares | 6 | 5 |
| Uso mixto / no residencial | 28 / 10 | 8 / 3 |
| Casas admitidas | 4 | 3 |
| Identidad concordante / discrepante / desconocida | 4 / 0 / 0 | 2 / 0 / 1 |
| Error absoluto medio del área, m² | 8,19 → 5,34 | 4,39 → 0,24 |
| Error absoluto medio de altura, m | 4,33 → 0,22 | 3,95 → 3,07 |
| Triángulos en escena | 66 068 → 65 658 | 48 935 → 48 309 |
| Superficies en Godot | 81 → 84 | 82 → 87 |

El denominador del filtro son los emparejamientos del motor, no todas las casas reales. El recorte 3DBAG solo contiene 58 objetos, 10 con uso exclusivamente residencial según BAG. De los seis residenciales emparejados se excluyen dos con unidades ligadas a varias construcciones. En Zúrich se excluyen dos bloques de cinco y siete viviendas. No conocemos el uso de todas las huellas restantes. La cobertura final de escena fue 4/156 y 3/32. Las siete filas geométricas coinciden con las de #41 sin filtro. La diferencia de dimensiones frente al generador original procede del LoD2 de #41. #28 aporta la selección por identidad, unidad y uso.

- **Identidad.** Se reservan los campos OSM de referencia BAG o calle y número. Son comprobaciones cruzadas con posibles orígenes comunes. El punto GWR cae en una única huella OSM en los tres casos y forma parte del filtro. No se cuenta como confirmación independiente. La vía [78521310](https://www.openstreetmap.org/way/78521310) solo permite cotejar calle.
- **Huella.** En Delft se compara la superficie contra los polígonos BAG actuales, que no entran en la decisión. La intersección sobre unión con ellos varía de 0,824 a 0,995. BAG y 3DBAG comparten procedencia. En Zúrich se reserva el área GWR, sin contorno independiente. La columna osm_iou indica concordancia con la geometría usada para el emparejamiento.
- **Altura.** Referencia de cresta aproximada por percentil 99 del interior a 35 cm del borde menos percentil 10 del terreno en un entorno de 5 m. En Delft se usa la rejilla AHN de 50 cm. AHN también alimenta 3DBAG y no hay independencia garantizada. En Zúrich se usa la campaña láser swissSURFACE3D de 2024 frente a geometría de 2019. El error vertical medio de los planos de techo por casa es 0,261, 0,393 y 0,382 m. La altura total tiene sesgo positivo. En 78521310 el error de altura empeora de 0,318 a 3,890 m, aunque el plano de techo concuerda. El suelo del sólido y el terreno láser cercano pueden diferir. Se necesita verificar el zócalo con un modelo local de terreno antes de aplicar correcciones. No se ha ajustado el volumen con el control.

## Contrato y ejecución

[Registro](../../../mapgen/casas_registro.py) recibe claves de autoridad, edificio, direcciones, partes y puntos en metros locales. Consume los sólidos ya leídos y los emparejamientos aprobados por el motor. Exige un uso exclusivamente residencial, una o dos unidades, identificadores no compartidos, compatibilidad OSM y puntos interiores en ambas huellas. Ante conflicto se mantiene la generación previa. Un registro ausente tampoco habilita cambios. El motor sigue rechazando multipartes no compatibles.

El [adaptador](../../../examples/casas_registro.py) lee BAG con enlaces bidireccionales entre edificio y unidad o EGID de CityGML y GWR con EDID 0. En GWR solo se consulta esa primera entrada. Guarda identificadores, año registral, pisos cuando constan, cubierta cuando consta y puntos oficiales de acceso a menos de un metro del contorno en el archivo local *-register.json. El centro de unidad BAG no genera una puerta. El manifiesto derivado conserva la procedencia y se pasa a la CLI por `--city-model`. El [control](../../../examples/casas_registro_control.py) exige que los pares finales sean exactamente los aprobados. No reutilizar el manifiesto con otra escena o versión de OSM.

La rama de casas por sí sola no incluye el importador. Se ensayó en una copia local temporal de #41 con el módulo de #28. Para repetir con Python, las dependencias citymodel de #41, laspy y lazrs, ejecutar desde una copia desechable de #41 en 6f8383d.

```bash
bash /ruta/absoluta/pr28/docs/casas/registro/replay.sh /ruta/absoluta/pr28 /tmp/ensayo-casas
```

El [script](replay.sh) recopila los pasos ejecutados por separado. Las consultas vivas pueden cambiar, ver [sumas](sha256.txt). Se usó el render de #41 con vector de cámara (−50, 70, 145) y escala ortográfica 48 m. Godot 4.5.1 headless abrió los seis GLB, incluidas las dos versiones con LoD2 sin filtro, y verificó UV y mapas de las superficies procedurales. No se midieron FPS ni llamadas de dibujo. Pasaron 88 pruebas de #28 con una omitida y 13 de citymodel en #41.

## Fuentes

- [Kadaster BAG](https://api.pdok.nl/kadaster/bag/ogc/v2/collections), [AHN](https://www.ahn.nl/) y [3DBAG](https://docs.3dbag.nl/en/copyright/) © 3D geoinformation research group and 3DGI, CC BY 4.0 para 3DBAG.
- [OFS GWR](https://www.housing-stat.ch/), Federal Office of Topography swisstopo, [swissBUILDINGS3D 3.0](https://www.swisstopo.admin.ch/en/landscape-model-swissbuildings3d-3-0-beta) y [swissSURFACE3D](https://www.swisstopo.admin.ch/en/height-model-swisssurface3d).
- [OpenStreetMap](https://www.openstreetmap.org/copyright) © colaboradores, ODbL. Se publican renders y métricas, sin directorio de direcciones ni fotos.
