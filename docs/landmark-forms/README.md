# Integración de hitos y estadios

La base es [main 2d6a405](https://github.com/jlfernandezo/map-generator/tree/2d6a405) y el origen es el [borrador #31 en 39bedca](https://github.com/jlfernandezo/map-generator/tree/39bedcadfc74010070762d1b17399d872b8fe964). Se portaron cambios propios sobre la base actual. La [decisión original](../integracion-27-40.md) se refería a [0d29825](https://github.com/jlfernandezo/map-generator/tree/0d29825bddd2c61b1340fb9fd3be8771e95cd774/docs/landmark-forms/panoramas). Se conservan [las imágenes y mediciones del diagnóstico](https://github.com/jlfernandezo/map-generator/tree/39bedcadfc74010070762d1b17399d872b8fe964/docs/landmark-forms/surfaces).

**[Mediciones, cámaras y límites del ensayo](mediciones.md)**. Cada par usa el mismo plan de Godot 4.5.1 Forward+ a 480 × 270. Son poses fijas de aproximación, detalle y cubierta. Las fotografías muestran los mismos inmuebles. Tienen sus propias posiciones y ópticas. En las franjas de Panoramax se ven dos tomas rectificadas, los píxeles con soporte en ambas y la prueba de textura. El informe indica cuándo se descartó esa prueba. No se transfirieron las fotos de los estadios ni la de Berlín.

## Ñuñoa · Estadio Nacional

![Acceso real, Aeveraal](cl-street-real.jpg)

| Main | Propuesta |
|---|---|
| ![Aproximación](cl-base-cab.png) | ![Aproximación](cl-fix-cab.png) |
| ![Detalle](cl-base-close.png) | ![Detalle](cl-fix-close.png) |
| ![Planta](cl-base-roof.png) | ![Planta](cl-fix-roof.png) |

![Vista real del Gobierno de Chile](cl-aerial-real.jpg)

El [anillo de OSM](https://www.openstreetmap.org/relation/8647176) mide unos 284 × 193 m, tiene dos niveles etiquetados y altura declarada de 32 m. Una [parte perimetral de cuatro niveles](https://www.openstreetmap.org/way/1204042654) controla el eje y ancho del acceso. Se conserva el máximo de 32 m en la torre y se estiman 25,6 m para la grada con un límite de pendiente **media** de 34° y separación de la coronación. Se usa el punto más exterior del anillo sobre todo el ancho del acceso. Se interrumpe la cornisa en ese intervalo. Antes atravesaba las ventanas. La cara interior apoya bajo el terreno muestreado en cada extremo. Los equipos se asocian por posición y la pista conserva su hueco. La selección de torre se abstiene ante varios candidatos, niveles ausentes, geometría incompatible o altura independiente de la parte.

La [referencia patrimonial](https://www.chilepatrimonio.gob.cl/index.php/ficha?doi=03FTP-1890) confirma la marquesina sobre Pacífico. En esta prueba automática faltan la cubierta sectorial verificada y el color real del graderío. La fachada aproxima tres bandas, mientras la imagen permite distinguir cuatro. La relación de alturas obtenida de la referencia asistida anterior era 0,775 frente al 0,80 estimado. La altura absoluta de 32 m sigue sin verificación externa. Se descartó aplicar automáticamente el dato aislado de elevación de 520 m del edificio sobre el terreno Terrarium de 568,86 m de origen. El [control de altura del terreno](https://api.open-meteo.com/v1/elevation?latitude=-33.4644748&longitude=-70.6106323) dio 563 m en ese punto. Ninguna de las tres cotas representa un levantamiento topográfico de la pista.

Miniaturas redimensionadas de [Aeveraal, 2023](https://commons.wikimedia.org/wiki/File:20231101_Coliseo_Estadio_Nacional_2.jpg), [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) y [Gobierno de Chile, 2011](https://commons.wikimedia.org/wiki/File:Vista_aerea_del_Estadio_Nacional_de_Chile.jpg), [CC BY 2.0](https://creativecommons.org/licenses/by/2.0/).

## Montpellier · Porte du Peyrou

![Fotos de immergis y máscara HD](mtp-reference.png)

| Main | Propuesta |
|---|---|
| ![Rampa](mtp-base-cab.png) | ![Paso libre](mtp-fix-cab.png) |
| ![Detalle](mtp-base-close.png) | ![Detalle](mtp-fix-close.png) |
| ![Cubierta](mtp-base-roof.png) | ![Cubierta](mtp-fix-roof.png) |

El [puente](https://www.openstreetmap.org/way/83835240) ya se elevaba en main porque el planificador de calles añadía gálibo encima de dos tranvías en túnel. Se excluyen del cálculo los trenes subterráneos, conservando el gálibo de cruces en superficie. Máximo local de calzada en el recorte auditado de 5,542 a 0,066 m. La puerta usa las cotas de partes de OSM de hasta 17,5 m. [PSS](https://www.pss-archi.eu/immeubles/FR-34172-4628.html) publica 15 m. No se resolvió la discrepancia.

El registro usa las vistas de #37. Tras verificar la pose con una tercera imagen, vuelve a proyectar las dos panorámicas originales con las funciones de cámara compartidas. Evita ampliar la tira de búsqueda de 128 filas. [Informe de immergis, 2024](mtp-report.json). La correlación HD es 0,866, la de control 0,793 y la cobertura compartida 48,6 %. Se detectó un borde circular en ambas imágenes. Las zonas no confirmadas conservan material liso, visible sobre todo en las bases y el medallón derecho. La profundidad máxima de 11,5 cm y la curvatura son estimaciones. El LOD bajo prescinde de la subdivisión. No se infieren letras ni se completan figuras ocultas.

## París · Porte Saint-Martin

![Fotos de leo_mdp y prueba descartada](mart-reference.png)

| Main | Propuesta |
|---|---|
| ![Aproximación](mart-base-cab.png) | ![Tres pasos](mart-fix-cab.png) |
| ![Detalle](mart-base-close.png) | ![Detalle](mart-fix-close.png) |
| ![Techo](mart-base-roof.png) | ![Techo](mart-fix-roof.png) |

El artefacto negro corresponde a la revisión histórica #31. El main actual genera otra cubierta. En el GLB histórico había 60,85 m² coplanares duplicados en las coronaciones de [dos piezas](https://www.openstreetmap.org/way/236262715) del [mismo propietario](https://www.openstreetmap.org/relation/3178897). El recorte conserva 76,01 m² únicos y deja 0 m² superpuestos. [París](https://parisjetaime.com/culture/porte-saint-martin-p1799) confirma 18 m. Se estiman intradoses a partir de tres luces entre apoyos y las cotas inferiores de las losas. No se aplicó textura por fallo del registro de control. [Informe de leo_mdp, 2025](mart-report.json). Las esculturas de piedra siguen ausentes.

## París · Porte Saint-Denis

![Fotos de nassigny y prueba descartada](den-reference.png)

| Main | Propuesta |
|---|---|
| ![Aproximación](den-base-cab.png) | ![Aproximación](den-fix-cab.png) |
| ![Detalle](den-base-close.png) | ![Detalle](den-fix-close.png) |

Un único vano de 11,24 m entre apoyos bajo una losa a 15,35 m. La bóveda estimada recorta las esquinas de la abertura rectangular de OSM, lo que reduce la coincidencia con esa envolvente aunque reproduce el perfil curvo de la foto. [Control fotográfico de nassigny](den-report.json) de 0,645, por debajo del umbral de 0,65. Se omite la textura. La piedra queda demasiado uniforme.

## Berlín · Puerta de Brandeburgo

![Foto real de Cezary p](ber-street-real.jpg)

| Main | Propuesta |
|---|---|
| ![Aproximación](ber-base-cab.png) | ![Aproximación](ber-fix-cab.png) |
| ![Detalle](ber-base-close.png) | ![Detalle](ber-fix-close.png) |

La [referencia independiente](https://www.bbfc-cloud.de/en/public/locations/brandenburger-tor) publica 26 m y cinco pasos. El cuerpo principal tiene partes hasta 20 m. La [escultura de cubierta](https://www.openstreetmap.org/node/3786417057) ocupa el intervalo de 20 a 26 m. La altura superior antes se sumaba entera al pedestal. [Wikidata](https://www.wikidata.org/wiki/Q90610978) aporta ubicación P625 y sujeto P180. Solo se acepta el sujeto si corresponde al mismo identificador, dentro de 5 m, con punto de OSM sobre la huella. Se utiliza la categoría del objeto representado y la dirección cartografiada. La escultura es una representación procedural y los frisos quedan sin detalle. En primer plano hay un peatón en la misma posición en ambos renders. Se conserva la toma con la oclusión.

Foto redimensionada de [Cezary p, Wikipedia polaca](https://commons.wikimedia.org/wiki/File:Berlin-Brandenburg_Gate_overview.jpg), [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/). Wikidata en CC0.

## Río de Janeiro · Maracaná, control reservado

![Vista aérea real de Arne Müseler](rio-real.jpg)

| Main | Propuesta |
|---|---|
| ![Aproximación](rio-base-cab.png) | ![Aproximación](rio-fix-cab.png) |
| ![Detalle](rio-base-close.png) | ![Detalle](rio-fix-close.png) |
| ![Cubierta](rio-base-roof.png) | ![Cubierta](rio-fix-roof.png) |

Se reservó el [Maracaná](https://www.openstreetmap.org/relation/4587734) para probar el resultado sin altura ni niveles en el contorno principal. En el primer ensayo un único mástil cercano sin altura suprimió el sistema de luces de todo el recinto. Tras observar el fallo, se exige corroboración para sustituir el conjunto. La repetición sirve de regresión y dejó de ser una prueba ciega. Se conserva la solución base de las gradas. La membrana anular blanca de la fotografía sigue ausente. Las partes con altura de estructuras vecinas no acreditan esa membrana. La primera cámara estaba bajo una estructura ajena al estadio y se repitieron las dos versiones desde el mismo acceso despejado.

Foto reducida de [Arne Müseler / www.arne-mueseler.com](https://www.arne-mueseler.com/), [Maracana 2022](https://commons.wikimedia.org/wiki/File:Maracana_2022.jpg), [CC BY-SA 3.0 Alemania](https://creativecommons.org/licenses/by-sa/3.0/de/deed.en).

Cartografía de [© colaboradores de OpenStreetMap](https://www.openstreetmap.org/copyright), ODbL. Elevación [Terrarium](https://registry.opendata.aws/terrain-tiles/). Las panorámicas se recortaron, rectificaron y enmascararon. Atribuciones, fechas y enlaces a las fuentes en los informes. [Licence Ouverte 2.0](https://www.etalab.gouv.fr/licence-ouverte-open-licence/).
