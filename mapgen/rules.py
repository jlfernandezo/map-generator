"""Reglas de calles: cómo se convierte una vía de OpenStreetMap en calzada, veredas,
demarcación y mobiliario. Todo se puede cambiar con un archivo JSON (``--rules``).

Las etiquetas de OSM mandan cuando existen (``lanes``, ``width``, ``sidewalk``, ``oneway``);
estas reglas son lo que se asume cuando no dicen nada. Los detalles que dependen de datos que solo
OSM puede dar (flechas de ``turn:lanes``, ciclovías, pistas de bus, estacionamientos, señales) aparecen
solo donde están etiquetados; aquí se fija cómo se dibujan. Lo que cambia de un país a otro va en
``country_styles``.
"""

from __future__ import annotations

import copy
import json

DEFAULT_RULES: dict = {
    "asset_library": True,  # modelos CC0 locales en high/ultra, después de los propios
    # Lado por el que se conduce: decide dónde van los semáforos, las señales y las pistas de cada sentido.
    # Entorno: "auto" lo deduce de cuánto hay construido; "urban" o "rural" lo fijan.
    # En entorno rural no hay veredas ni faroles (salvo que OSM los indique) y el suelo sin datos no es pavimento.
    "context": "auto",
    "driving_side": "auto",  # auto: según el país; o "right" / "left"
    # País (código ISO de dos letras) del que salen los estilos de ``country_styles``. "auto": el del punto elegido.
    "country": "auto",
    "lane_width": 3.3,
    # Velocidades máximas (km/h) que se asumen en el grafo de calles cuando OSM no trae ``maxspeed``.
    # Vacío: las generales del país. Claves: urban, rural, motorway, o un tipo de vía (living_street, service, track…).
    "speeds": {},
    # Por tipo de vía (etiqueta highway):
    #   width        ancho de calzada en metros si OSM no trae lanes ni width
    #   lanes        pistas totales que se asumen
    #   sidewalk     ancho de vereda por lado (0 = sin vereda)
    #   centre_line  eje central en vías de doble sentido
    #   edge_lines   líneas de borde continuas
    #   lamps        distancia entre faroles en metros para un farol de lamps.height (0 = sin faroles)
    #   trees        distancia entre árboles de vereda en metros (0 = solo los que trae OSM)
    "roads": {
        "motorway":       {"width": 14.0, "lanes": 4, "sidewalk": 0.0, "centre_line": True,  "edge_lines": True,  "lamps": 30, "trees": 0},
        "trunk":          {"width": 12.0, "lanes": 4, "sidewalk": 0.0, "centre_line": True,  "edge_lines": True,  "lamps": 30, "trees": 0},
        "primary":        {"width": 11.0, "lanes": 3, "sidewalk": 3.0, "centre_line": True,  "edge_lines": False, "lamps": 30, "trees": 0},
        "secondary":      {"width": 9.0,  "lanes": 2, "sidewalk": 2.5, "centre_line": True,  "edge_lines": False, "lamps": 30, "trees": 0},
        "tertiary":       {"width": 8.0,  "lanes": 2, "sidewalk": 2.2, "centre_line": True,  "edge_lines": False, "lamps": 35, "trees": 0},
        "residential":    {"width": 6.5,  "lanes": 2, "sidewalk": 1.8, "centre_line": False, "edge_lines": False, "lamps": 32, "trees": 0},
        "unclassified":   {"width": 6.5,  "lanes": 2, "sidewalk": 1.5, "centre_line": False, "edge_lines": False, "lamps": 45, "trees": 0},
        "living_street":  {"width": 5.5,  "lanes": 1, "sidewalk": 0.0, "centre_line": False, "edge_lines": False, "lamps": 40, "trees": 0},
        "service":        {"width": 3.8,  "lanes": 1, "sidewalk": 0.0, "centre_line": False, "edge_lines": False, "lamps": 0,  "trees": 0},
        "busway":         {"width": 6.5,  "lanes": 2, "sidewalk": 0.0, "centre_line": True,  "edge_lines": False, "lamps": 0,  "trees": 0},
        "road":           {"width": 6.0,  "lanes": 2, "sidewalk": 0.0, "centre_line": False, "edge_lines": False, "lamps": 0,  "trees": 0},
        "track":          {"width": 3.0,  "lanes": 1, "sidewalk": 0.0, "centre_line": False, "edge_lines": False, "lamps": 0,  "trees": 0},
        "motorway_link":  {"width": 7.0,  "lanes": 1, "sidewalk": 0.0, "centre_line": False, "edge_lines": True,  "lamps": 0,  "trees": 0},
        "trunk_link":     {"width": 7.0,  "lanes": 1, "sidewalk": 0.0, "centre_line": False, "edge_lines": True,  "lamps": 0,  "trees": 0},
        "primary_link":   {"width": 6.5,  "lanes": 1, "sidewalk": 0.0, "centre_line": False, "edge_lines": False, "lamps": 0,  "trees": 0},
        "secondary_link": {"width": 6.0,  "lanes": 1, "sidewalk": 0.0, "centre_line": False, "edge_lines": False, "lamps": 0,  "trees": 0},
        "tertiary_link":  {"width": 6.0,  "lanes": 1, "sidewalk": 0.0, "centre_line": False, "edge_lines": False, "lamps": 0,  "trees": 0},
    },
    # Vías peatonales y ciclovías: ancho en metros.
    "paths": {"pedestrian": 5.0, "footway": 2.0, "path": 1.6, "cycleway": 2.2, "steps": 2.2, "bridleway": 2.0},
    "curve_limit": 0.8,  # desplazamiento máximo en curvas entre tramos, en metros
    "sidewalk": {
        "curb_height": 0.15,       # altura de la solera sobre la calzada
        "building_gap": 0.0,       # espacio que se deja entre vereda y fachada
    },
    # Desgaste del pavimento (ver ``mapgen.pavement``): tapas, sumideros, parches, zanjas, grietas, rodadas, pintura
    # gastada, losas de hormigón y baldosas rotas. Tope de cuadros sueltos por cada cuadro de 100 × 100 m.
    # ``history``: cortes de servicio, grietas selladas, colector por el eje y goteo donde esperan los autos.
    "decals": {"enabled": True, "max_per_hectare": 260, "wheel_tracks": True, "paint_wear": True, "slab_length": 4.5, "history": True},
    # Matas de pasto sobre parques y prados: una cada ``spacing`` metros, hasta ``max``.
    "grass": {"enabled": True, "spacing": 1.2, "max": 12000},
    # Suelo vivo (ver ``mapgen.soil``): ``edges`` bordes graduales e irregulares entre suelos naturales (``fringe_m``: metros en que
    # uno se desvanece sobre el otro; ``warp_m`` de ondulación); ``dry_grass`` pasto seco según clima y estación; ``sparse_grass`` matas sobre
    # la tierra; ``vacant`` maleza y basura en sitios eriazos; ``trails`` senderos de tierra y ``shortcuts`` atajos
    # marcados por el uso (hasta ``max_shortcuts``). Topes de matas y de basura para todo el mapa.
    "soil": {"enabled": True, "edges": True, "fringe_m": 1.6, "warp_m": 0.55, "dry_grass": True, "sparse_grass": True,
             "vacant": True, "trails": True, "shortcuts": True, "max_shortcuts": 80, "max_tufts": 5000, "tuft_spacing": 1.6,
             "max_litter": 1200, "litter_spacing": 7.0},
    # Letreros con el nombre de cada local y toldos sobre algunas vitrinas.
    # Letreros de estaciones (ver ``mapgen.stations``): nombre de la estación en el tótem o la fachada de cada acceso
    # y placas en los andenes cada ``board_every`` metros; logos: el de la red o del operador (Wikidata).
    "station_signs": {"enabled": True, "logos": True, "board_every": 45.0},
    # Primer piso (ver ``mapgen.groundfloor``): fracción de zócalos comerciales con cortinas metálicas bajadas, de locales
    # sin letrero con toldo, de edificios de uso mixto y de departamentos en suelo comercial que tienen locales cuando dan
    # a una calle importante; portones de garaje donde llega un acceso vehicular (``garage_share``: probabilidad de una
    # casa con portón cuando el mapa no dibuja accesos). Las rejas de la planta baja van por país: ``window_bars``.
    "ground_floor": {"enabled": True, "closed_shutters": 0.25, "awnings": 0.35, "mixed_use_share": 0.85, "commercial_zone_share": 0.6,
                     "garages": True, "garage_share": 0.35, "max_garages": 600},
    "shop_signs": {"branch_photos": True, "catalog": [], "max": 160, "awnings": True, "logos": True, "brand_bands": True, "institutions": True, "totems": True},  # logos: el de la marca (Wikidata); brand_bands: franja del color de la marca; institutions: logo de universidades, hospitales…
    # Autos estacionados (solo con --parked-cars): cuántos como máximo y qué fracción de los puestos se ocupa.
    # ``curbside``: autos junto a la solera (ver ``mapgen.curbside``). Lo que OSM dice manda; sin etiquetas, en las
    # calles de ``roads`` con vereda, si queda al menos ese ancho libre para pasar (``oneway_clear`` en las de sentido
    # único). Metros libres desde el parachoques: ``corner`` a la calle que cruza, ``driveway`` a un pasaje o entrada,
    # ``crossing`` a un paso peatonal o semáforo, ``hydrant`` a un grifo, ``stop`` al poste del paradero.
    # ``empty_sides``: fracción de cuadras sin autos de un lado; ``density``: rango de ocupación de cada cuadra.
    "parked_cars": {"max": 500, "occupancy": 0.6,
                    "curbside": {"enabled": True, "roads": {"residential": 4.0, "living_street": 3.0, "unclassified": 4.5, "tertiary": 5.5},
                                 "oneway_clear": 3.0, "max_speed": 60.0, "corner": 5.0, "driveway": 1.0, "crossing": 5.0, "hydrant": 3.0,
                                 "stop": 12.0, "empty_sides": 0.15, "density": [0.6, 1.0]}},
    # Tránsito (solo con --traffic, ver ``mapgen.traffic``): vehículos por km y por pista según el tipo de vía,
    # fracción de buses (donde pasan recorridos: ``bus_share_route``; si no se conocen, ``bus_share``) y de camiones,
    # largo máximo de una cola ante un semáforo en rojo, y topes: por tesela de ``tile`` metros y en total.
    "traffic": {
        "scale": 1.0, "max": 1500, "per_tile": 150, "tile": 250.0, "queue": 6, "bus_share_route": 0.22,
        "density": {"motorway": 26, "trunk": 24, "primary": 20, "secondary": 14, "tertiary": 9, "unclassified": 6,
                    "residential": 3, "road": 3, "living_street": 1, "service": 0.8, "busway": 3, "track": 0},
        "bus_share": {"trunk": 0.05, "primary": 0.06, "secondary": 0.04, "tertiary": 0.02},
        "truck_share": {"motorway": 0.15, "trunk": 0.12, "primary": 0.07, "secondary": 0.04, "tertiary": 0.02, "unclassified": 0.02},
    },
    # Vehículos (ver ``mapgen.vehicles``), para el tránsito y los autos estacionados. ``detail``: "full" o "low"
    # (modelos más livianos). ``mix``: proporción base de cada tipo entre los autos; ``street`` y ``zones``
    # la multiplican por tipo de vía y por zona de OSM (``landuse``; en ``zones``, ``truck`` multiplica la fracción
    # de camiones); ``country``: proporciones propias de cada país (reemplazan las de ``mix``, con
    # ``country_mix``). ``taxi``: estilo del taxi por país (white, yellow, black_yellow, black, ivory, red, green,
    # blue). ``bus``: libreas [principal, franja] por país, cuando OSM no anota el color del recorrido.
    "vehicles": {
        "detail": "full", "country_mix": True,
        "model_scale": {},  # unidades a metros por clave de modelo propio, también para su nivel lejano
        "semi_share": {},  # fracción de los camiones por vía y uso de suelo, solo en corredores habilitados
        "mix": {"wagon": 0.035, "sedan": 0.265, "hatch": 0.25, "suv": 0.22, "pickup": 0.05, "van": 0.07, "moto": 0.05, "taxi": 0.06},
        "street": {"motorway": {"moto": 0.5, "taxi": 0.5, "van": 1.3}, "trunk": {"taxi": 1.1, "van": 1.2}, "primary": {"taxi": 1.6},
                   "secondary": {"taxi": 1.4}, "tertiary": {"taxi": 1.0}, "residential": {"taxi": 0.35, "van": 0.7, "moto": 1.2},
                   "living_street": {"taxi": 0.2, "van": 0.6}, "service": {"taxi": 0.2, "van": 1.8, "pickup": 1.5}},
        "zones": {"commercial": {"van": 2.5, "truck": 1.5, "taxi": 1.3}, "retail": {"van": 2.5, "truck": 1.4, "taxi": 1.3},
                  "industrial": {"van": 3.0, "pickup": 2.0, "truck": 2.5, "taxi": 0.4, "moto": 0.6}},
        "country": {"US": {"sedan": 0.24, "hatch": 0.05, "suv": 0.38, "pickup": 0.18, "moto": 0.01, "taxi": 0.03},
                    "CA": {"sedan": 0.24, "hatch": 0.08, "suv": 0.38, "pickup": 0.15, "moto": 0.01, "taxi": 0.03},
                    "AU": {"suv": 0.32, "pickup": 0.14, "moto": 0.02}, "NZ": {"suv": 0.3, "pickup": 0.12, "moto": 0.02},
                    "MX": {"pickup": 0.1, "moto": 0.06}, "CL": {"suv": 0.27, "pickup": 0.09}, "AR": {"pickup": 0.09, "moto": 0.07},
                    "BR": {"hatch": 0.3, "moto": 0.12}, "CO": {"moto": 0.25}, "PE": {"moto": 0.1, "taxi": 0.1},
                    "TH": {"pickup": 0.16, "moto": 0.35}, "VN": {"moto": 0.75}, "ID": {"moto": 0.6}, "MY": {"moto": 0.3},
                    "PH": {"moto": 0.3}, "IN": {"hatch": 0.35, "moto": 0.45}, "PK": {"hatch": 0.3, "moto": 0.4}, "TW": {"moto": 0.45},
                    "JP": {"hatch": 0.4, "suv": 0.17, "moto": 0.04}, "IT": {"hatch": 0.42, "moto": 0.1}, "FR": {"hatch": 0.4},
                    "ES": {"hatch": 0.34}, "GB": {"hatch": 0.36}, "DE": {"sedan": 0.32}, "CN": {"sedan": 0.38, "moto": 0.02}},
        "taxi": {"default": "white", "US": "yellow", "CL": "black_yellow", "AR": "black_yellow", "IN": "black_yellow", "GB": "black",
                 "DE": "ivory", "AT": "ivory", "PT": "ivory", "CO": "yellow", "EC": "yellow", "VE": "yellow", "TR": "yellow", "HK": "red"},
        "bus": {"GB": [["#d0202a", "#d0202a"]], "CL": [["#f2f2ee", "#d52b1e"]], "US": [["#f2f2ee", "#1f4e9c"], ["#f2f2ee", "#c8202a"]]},
    },  # fmt: skip
    # Peatones (solo con --pedestrians, ver ``mapgen.pedestrians``): tope total y por tesela de ``tile`` metros (o del
    # lado de las partes del mapa), un puesto cada ``spacing`` metros por lado de calle, y cuánto atraen el comercio a
    # menos de ``shop_reach`` m, las estaciones y los paraderos. ``streets`` cambia la probabilidad base por tipo de calle.
    "pedestrians": {"enabled": True, "max": 400, "per_tile": 40, "tile": 100.0, "spacing": 7.0, "shop_reach": 40.0, "shop_bonus": 0.1,
                    "shop_cap": 6, "station_reach": 150.0, "station_bonus": 0.35, "stop_bonus": 0.2, "busy_cap": 0.85, "crossing": 0.25,
                    "stop_max": 3, "platform_density": 0.02, "plaza_density": 0.006, "children": 0.08,
                    "streets": {"primary": 0.2, "secondary": 0.18, "tertiary": 0.14, "unclassified": 0.07, "residential": 0.06,
                                "living_street": 0.12, "service": 0.02, "primary_link": 0.05, "secondary_link": 0.05, "tertiary_link": 0.04,
                                "pedestrian": 0.45, "footway": 0.1, "path": 0.03}},  # fmt: skip
    # Mobiliario menor: basureros, bicicleteros, buzones y bebederos de OSM; y un basurero junto a los
    # paraderos y a parte de las bancas cuando OSM no trae ninguno cerca.
    "quays": {"enabled": True},
    # Puertos (ver ``mapgen.harbour``): barcos y contenedores leídos de la imagen satelital, grúas en los terminales.
    "harbour": {"enabled": True, "ships": True, "containers": True, "cranes": True, "ship_length": [10.0, 400.0],
                "ship_contrast": 38.0, "max_ships": 80, "container_saturation": 0.22, "max_containers": 6000,
                "yard_density": 0.73, "yard_triangles": 48000,
                "crane_spacing": 100.0, "max_cranes": 40, "resolution": 1.0},
    "portals": {"enabled": True},
    # Trincheras (``cutting``) y terraplenes (``embankment``) de OSM: el terreno se excava o se rellena bajo la vía.
    # Catenarias, desvíos, topes, señales y pasos a nivel de las vías férreas (ver ``mapgen.railgear``).
    # Faja de la vía (``mapgen.trackside``): manchas en el balasto, maleza en sus bordes, canaleta de cables, cierre
    # perimetral y armarios. ``weeds``: cuánta maleza deja cada tipo de vía (0 nada; ``freight`` vale para carga y servicio).
    "trackside": {"enabled": True, "stains": True, "troughs": True, "fences": True,
                  "weeds": {"subway": 0.25, "light_rail": 0.5, "tram": 0.5, "rail": 0.9, "narrow_gauge": 1.0, "freight": 1.4},
                  "weed_colour": [0.66, 0.66, 0.50], "max_tufts": 4000, "cabinet_every": 220.0, "max_cabinets": 300,
                  "fence_offset": 3.0, "fence_height": 2.0, "wall_height": 2.2, "wall_near_road": 6.0,
                  "urban_reach": 40.0, "barrier_clearance": 4.0},
    "rail_gear": {"enabled": True, "catenary": True, "third_rail": True, "viaduct_railings": True, "mast_spacing": 50.0, "tram_mast_spacing": 30.0, "max_masts": 3000},
    # Grafitis y manchas de uso (ver ``mapgen.grime``): multiplicadores de densidad y tope de calcomanías;
    # ``weathering``: la suciedad y el desteñido siguen la edad del edificio y el clima (ver ``mapgen.weathering``).
    "grime": {"enabled": True, "graffiti": 1.0, "exclude_ids": [], "stains": 1.0, "max_decals": 8000, "weathering": True},
    "earthworks": {"enabled": True, "cutting_depth": 5.0, "embankment_height": 4.0, "road_share": 0.7, "slope": 1.5,
                   "rail_grade": 0.03, "road_grade": 0.06},
    "details": {"enabled": True, "osm": True, "max_headstones": 3000, "house_numbers": True},
    "occluders": {"enabled": True},
    # Oclusión ambiental horneada (ver mapgen.occlusion): oscurece la base de los muros, los rincones entre volúmenes
    # y bajo los aleros (en el color por vértice), y pone manchas de contacto en el suelo junto a edificios, bajo
    # árboles, bajo puentes, en los rincones interiores y bajo autos, mobiliario, postes y personas. Cada número es
    # cuánto oscurece (0 = nada); "enabled": false lo apaga entero.
    "ambient_occlusion": {"enabled": True, "walls": 0.4, "wall_height": 1.5, "corners": 0.45, "eaves": 0.18,
                          "ground": 0.5, "halo_width": [0.8, 2.4], "trees": 0.35, "bridges": 0.45,
                          "seam": 0.3, "inner_corners": 0.35, "objects": 0.7},
    "boats": {"enabled": True, "max": 400},
    "street_items": {"enabled": True, "generated_bins": True, "max": 600, "max_bikes": 200},
    "markings": {
        "line_width": 0.12,
        "dash": 3.0,               # largo del trazo de las líneas segmentadas
        "gap": 5.0,                # separación entre trazos
        "solid_centre_from_lanes": 4,  # desde cuántas pistas el eje central es continuo
        "junction_clearance": 2.0, # metros sin demarcación antes de cada cruce
        "crosswalk_stripe": 0.5,   # ancho de cada franja del paso de cebra
        "crosswalk_gap": 0.5,
        "crosswalk_depth": 3.0,    # largo del paso en el sentido de la calle
        # Estilo del paso peatonal cuando OSM no trae ``crossing:markings``: "auto" (según el país),
        # "zebra" (franjas a lo largo de la calle), "lines" (dos líneas atravesadas), "ladder" (escalera)
        # o "dashes" (dos líneas segmentadas). El segundo vale para los pasos con semáforo.
        "crosswalk_style": "auto",
        "crosswalk_style_signals": "auto",
        "centre_colour": "auto",   # color del eje central: "auto" (según el país), "white" o "yellow"
        "yellow": [0.95, 0.72, 0.10],
        "stop_line_width": 0.4,    # línea de detención ante semáforos y señales PARE
        "stop_line_setback": 1.0,  # metros entre la línea de detención y el paso peatonal o el cruce
        "arrows": True,            # flechas de viraje donde OSM trae ``turn:lanes``
        "arrow_length": 4.0,
        "arrow_setback": 6.0,      # metros entre la punta de la flecha y la línea de detención
    },
    # Pistas especiales, a partir de las etiquetas de OSM (``cycleway*``, ``busway*``, ``lanes:bus``, ``parking:*``).
    "cycleways": {
        "lane_width": 1.5,         # ciclovía pintada en la calzada (cycleway=lane)
        "track_width": 2.0,        # ciclovía segregada junto a la vereda (cycleway=track)
        "colour": "auto",          # "auto" (según el país), "red", "green", "blue" o "none" (solo líneas y símbolos)
        "colour_paths": True,      # pintar también las ciclovías independientes (highway=cycleway)
        "symbol_every": 40.0,      # metros entre símbolos de bicicleta
        "colours": {"red": [0.55, 0.20, 0.16], "green": [0.16, 0.42, 0.24], "blue": [0.14, 0.32, 0.58]},
    },
    "bus_lanes": {
        "text": "BUS",             # letras pintadas en la pista ("" = sin letras; solo A-Z)
        "text_every": 60.0,
        "line_width": 0.25,        # línea continua que separa la pista
        "colour": "auto",          # "auto" (según el país), "red", "green", "blue" o "none"
    },
    "parking": {
        "parallel": 2.2,           # ancho de la franja de estacionamiento según cómo se estaciona
        "diagonal": 4.5,
        "perpendicular": 5.0,
        "bay_parallel": 5.5,       # largo de cada cajón en el sentido de la calle
        "bay_other": 2.6,
    },
    # Bandejón central: el espacio entre las dos calzadas de una avenida (dos vías de un sentido, paralelas).
    "medians": {
        "enabled": True,
        "max_width": 14.0,         # separación máxima entre los bordes de las calzadas
        "grass_from": 2.0,         # desde este ancho lleva pasto; más angosto es de hormigón
    },
    "kerb_ramps": {"enabled": True, "width": 2.4, "depth": 1.2},  # rebaje de solera frente a cada paso peatonal
    # Señales de tránsito: PARE y CEDA EL PASO donde OSM trae el nodo (highway=stop / give_way) y
    # velocidad máxima donde la vía trae ``maxspeed``. Van al lado por el que se conduce, mirando a quien llega.
    "signs": {
        "enabled": True,
        "style": "auto",           # "auto" (según el país), "vienna" (disco rojo) o "mutcd" (rectángulo blanco)
        "stop_text": "auto",       # texto del octágono: "auto" (según el país) o el que se quiera
        "speed_limits": True,
        "speed_spacing": 150.0,    # no repetir la misma velocidad a menos de estos metros
        "offset": 0.7,             # distancia desde el borde de la calzada
        "height": 2.2,             # altura del centro de la placa
        "max": 800,
        "osm": True,               # leer los nodos ``traffic_sign=*`` (consulta aparte; ver ``mapgen.signage``)
        "implied": "stop",         # calle local que llega a una principal sin control en OSM: "stop", "give_way" o "none"
        "implied_clearance": 30.0, # no se infiere si hay un semáforo o una señal de OSM a menos de estos metros
        "implied_max": 200,
        "one_way": True,           # placa de sentido único al comienzo de cada cuadra de una vía ``oneway``
        "bus_stop_poles": True,    # poste con placa en los paraderos sin refugio (``shelter=no``)
    },
    # Estilos que cambian de un país a otro. ``default`` vale para todos; cada país solo anota lo distinto.
    #   crosswalk / crosswalk_signals   estilo del paso peatonal sin y con semáforo
    #   crosswalk_colour, centre        color de la pintura: "white" o "yellow"
    #   cycle, bus                      color del pavimento de ciclovías y pistas de bus
    #   signs, stop_text                forma de las señales y texto del PARE
    #   window_bars                     fracción de viviendas con rejas en ventanas y puerta de la planta baja (sin
    #                                   anotar: la tabla de ``mapgen.groundfloor.WINDOW_BARS``, o 0,35)
    "country_styles": {
        "default": {"crosswalk": "zebra", "crosswalk_signals": "zebra", "crosswalk_colour": "white", "centre": "white",
                    "cycle": "green", "bus": "none", "signs": "vienna", "stop_text": "STOP", "stop_shape": "octagon", "street_names": "blue", "house_numbers": "blue"},
        "US": {"crosswalk": "ladder", "crosswalk_signals": "lines", "centre": "yellow", "signs": "mutcd", "street_names": "green"},
        "CA": {"crosswalk": "ladder", "crosswalk_signals": "lines", "centre": "yellow", "signs": "mutcd", "street_names": "green"},
        "DE": {"crosswalk_signals": "dashes", "cycle": "red"}, "AT": {"crosswalk_signals": "dashes", "cycle": "red"},
        "GB": {"crosswalk_signals": "dashes", "cycle": "red", "bus": "red", "street_names": "white"},
        "IE": {"crosswalk_signals": "dashes", "cycle": "red", "bus": "red"}, "AU": {"street_names": "green"},
        "CH": {"crosswalk_colour": "yellow", "cycle": "red"},
        "NL": {"cycle": "red"}, "BE": {"cycle": "red"}, "LU": {"cycle": "red"}, "PL": {"cycle": "red"}, "CZ": {"cycle": "red"},
        "HU": {"cycle": "red"}, "PT": {"cycle": "red"}, "DK": {"cycle": "blue"}, "JP": {"cycle": "blue", "stop_shape": "triangle"},
        "NO": {"centre": "yellow", "cycle": "red"}, "KR": {"centre": "yellow"}, "CN": {"centre": "yellow"}, "TW": {"centre": "yellow"},
        "TH": {"centre": "yellow"}, "PH": {"centre": "yellow"},
        "MX": {"centre": "yellow", "stop_text": "ALTO"}, "GT": {"centre": "yellow", "stop_text": "ALTO"},
        "SV": {"centre": "yellow", "stop_text": "ALTO"}, "HN": {"centre": "yellow", "stop_text": "ALTO"},
        "NI": {"centre": "yellow", "stop_text": "ALTO"}, "CR": {"centre": "yellow", "stop_text": "ALTO"},
        "PA": {"centre": "yellow", "stop_text": "ALTO"},
        "BR": {"centre": "yellow", "stop_text": "PARE", "cycle": "red"}, "AR": {"centre": "yellow", "stop_text": "PARE"},
        "CO": {"centre": "yellow", "stop_text": "PARE", "cycle": "red"}, "PE": {"centre": "yellow", "stop_text": "PARE"},
        "VE": {"centre": "yellow", "stop_text": "PARE"}, "EC": {"centre": "yellow", "stop_text": "PARE"},
        "BO": {"centre": "yellow", "stop_text": "PARE"}, "PY": {"centre": "yellow", "stop_text": "PARE"},
        "UY": {"centre": "yellow", "stop_text": "PARE"}, "DO": {"centre": "yellow", "stop_text": "PARE"},
        "CU": {"centre": "yellow", "stop_text": "PARE"}, "PR": {"centre": "yellow", "stop_text": "PARE", "signs": "mutcd"},
        "CL": {"stop_text": "PARE"},
    },
    # Ferrocarril: cama de balasto, durmientes y dos rieles por vía, a la trocha de ``gauge`` (milímetros).
    # El tranvía va a ras: sobre la calzada solo se ven los rieles; fuera de ella, sobre una losa.
    "rails": {
        "cab_views": False,       # exportar cámaras de revisión a la altura de los rieles
        "cab_eye_m": 2.3,         # altura sobre la cabeza del riel
        "gauge": 1.435,            # trocha en metros si OSM no trae ``gauge``
        "ballast_height": 0.3,
        "ballast_shoulder": 0.8,   # balasto a cada lado de los durmientes
        "track_spacing": 4.0,      # entre ejes cuando una sola línea de OSM representa varias vías (``tracks``)
        "max_grade": 0.03,         # pendiente con que la vía baja de un puente por el terraplén
        "tram_max_grade": 0.06,
        "sleeper_spacing": 0.6,
        "sleepers": "auto",        # "texture": pintados; "mesh": una pieza por durmiente; "auto": piezas mientras no pasen de max_sleeper_meshes
        "max_sleeper_meshes": 3000,
        "sleeper_colour": [0.62, 0.61, 0.58],  # hormigón; para madera, algo como [0.30, 0.22, 0.16]
        "platform_height": 0.9,    # andén de tren o metro, sobre el riel
        "tram_platform_height": 0.3,
        "platform_roofs": True,    # techo propio sobre los andenes con ``covered``/``shelter`` que no están bajo un edificio
        "platform_width": 3.0,     # cuando OSM dibuja el andén como una línea
        "platform_edge": "yellow", # franja de seguridad al borde del andén: "yellow", "white" o "none"
    },
    "lamps": {
        "offset": 0.6,             # distancia desde el borde de la calzada
        "height": 8.0,             # alto del farol de barrio; los ``lamps`` de cada vía valen para este alto y se
                                   # estiran en proporción al alto del estilo que le toca (ver mapgen/luminaires.py)
        "heights": {},             # alto de otros estilos: highway, avenue, median, utility, bracket, wall, heritage, park
        "path_spacing": 40.0,      # como ``lamps`` de una vía, para los senderos de parques y calles peatonales
        "prefer_osm": True,        # usar los faroles que trae OSM; la regla solo rellena donde faltan
        "max": 1500,
        "pool": 0.8,               # con luces de noche: radio del charco de luz en el suelo, como fracción del alto (0 = sin)
    },
    "tree_regions": [],  # mezclas por extensión WGS84 y hábitat, ver docs/regional-trees.md
    "street_trees": {"offset": 1.0, "max": 3000, "pit": 1.2, "grates": 0.3},
    # Cableado aéreo de barrio: postes de distribución por una vereda de las calles residenciales, con sus cables,
    # acometidas, transformadores y cables de telecomunicaciones (ver mapgen/overhead.py).
    "water_waves": True,  # retícula y máscara Gerstner en high/ultra
    "overhead_lines": {
        "observed_only": False,    # solo apoyos, vanos y transformadores documentados, sin acometidas supuestas
        "enabled": "auto",         # "auto": donde OSM trae postes o el barrio es de casas; true: en todas; false: nunca
        "highways": ["residential", "tertiary", "unclassified", "living_street"],
        "spacing": 35.0,           # metros entre postes
        "offset": 0.45,            # desde el borde de la calzada
        "corner": 8.0,             # metros libres desde el borde del cruce
        "max_span": 55.0,          # vano más largo dentro de una calle
        "link": 40.0,              # en los cruces, se une con el poste más cercano de la otra calle hasta esta distancia
        "lamps_on_poles": True,    # un farol en el tramo de vereda queda montado en el poste
        "lamp_snap": 6.0,
        "telecom": True,           # cables de telecomunicaciones más abajo
        "cell": 100.0,             # lado de las celdas en que se decide si la red es aérea (el barrio: la celda y sus 8 vecinas)
        "evidence_reach": 150.0,   # postes de OSM a esta distancia hacen aérea la celda
        "min_buildings": 4,        # sin evidencia en OSM: celdas con al menos tantos edificios,
        "max_height": 12.0,        #   de alto medio hasta esto
        "max_coverage": 0.55,      #   y que no cubran más que esta fracción del suelo
        "max_poles": 2500,
    },
    # Etiquetas propias por objeto de OSM, encima de las del mapa: para lo que OSM aún no dice y uno sabe
    # (por ejemplo {"way/39611831": {"building:material": "brick"}} o una altura). Un valor vacío borra la etiqueta.
    # Lo correcto a la larga es agregarlo en OpenStreetMap, donde le sirve a todos.
    "tags": {},
    "buildings": {
        "roof_observations": [],  # puntos de cubierta en metros sobre el suelo local
        "facade_region": "auto",  # clima detectado o nombre de una zona del proyecto
        "facade_profiles": [],  # reglas ordenadas, ver docs/regional-facades.md
        "volumes": {},
        # Forma de techo que se asume por tipo de edificio cuando OSM no trae roof:shape.
        # Formas: flat, gabled (dos aguas), hipped (cuatro aguas), pyramidal, dome, round, skillion.
        # Solo se aplica a plantas simples, de hasta 2.500 m² y 30 m de alto.
        # Según el clima del lugar, el techo normal de las casas cambia (plano en desierto cálido, a dos aguas
        # donde nieva, a cuatro aguas en el trópico). Con false se usa la tabla de abajo tal cual en todo el mundo.
        "roofs_by_climate": True,
        # En una cuesta más fuerte de lo que aguanta la planta baja, el edificio se corta en escalones con su propio
        # piso cada uno (ver layers.step_on_slope). Con false queda entero y su lado de arriba, bajo tierra.
        "step_on_slopes": True,
        # Color del muro cuando ni OSM ni las fotos lo dicen: material de OSM, paleta del clima, tono de los techos
        # del barrio, vecinos de distinto color y conjuntos parejos (mapgen.wallcolour). Con false, paleta neutra.
        "colours_by_region": True,
        "default_roofs": {
            "church": "gabled", "cathedral": "gabled", "chapel": "gabled", "basilica": "gabled",
            "house": "hipped", "detached": "hipped", "semidetached_house": "hipped", "bungalow": "hipped",
            "terrace": "gabled", "hut": "gabled", "cabin": "gabled", "barn": "gabled", "farm": "hipped",
        },
        # Edificios icónicos sin partes en OSM: campanarios, cúpulas, minaretes, aleros de Asia oriental, torres
        # hindúes, retranqueos y remates de rascacielos, accesos de centros comerciales y arcos (ver mapgen.iconic).
        "iconic": {
            "enabled": True,
            "setback_share": 0.0,   # estimación estilística opcional de torres sin partes
            "temples": True,        # campanarios, cúpulas, minaretes, aleros y torres de templos
            "skyscrapers": True,    # retranqueos, aguja, antena, helipuerto y corona iluminada
            "malls": True,          # marquesina, acceso vidriado, claraboyas y bolardos
            "arches": True,         # arcos de triunfo y puertas de ciudad con su vano
            "stadiums": True,       # graderías con filas de asientos y torres de iluminación
        },
        # Equipamiento de las azoteas planas (ver mapgen.rooftops). "auto": según país, clima y latitud; un número
        # entre 0 y 1 fija la probabilidad para todos los edificios que pueden llevarlo.
        "rooftops": {
            "tanks": "auto",        # estanques de agua sobre la vivienda
            "solar": "auto",        # paneles fotovoltaicos (o colectores con termo, donde son lo común)
            "max_per_tile": 500,    # copias por tesela, sumando todos los tipos
        },
    },
    # Relieve falso: un lomo o un hoyo que sube y vuelve a bajar dentro de window_m metros,
    # con pendiente de hasta max_slope_deg grados, se aplana. Lo demás se respeta.
    "terrain": {
        # Luz y sombra del suelo según la imagen satelital (pavimento gastado, manchas, sombra de árboles): rompe las
        # explanadas de un solo tono. Ver ``mapgen.ground.SatShade``.
        "satellite_shade": True,
        # Costa baja (ver ``mapgen.coast``): junto al mar, donde OSM muestra puerto, calles o playa, el terreno baja
        # hasta ``freeboard_m`` sobre el agua y vuelve a la elevación original a ``band_m`` tierra adentro.
        "coast": {"enabled": True, "band_m": 200.0, "probe_m": 25.0, "freeboard_m": 2.0, "max_drop_m": 25.0},
        "flatten": {
            "enabled": True,
            "road_bench": True,  # reducir el peralte falso de avenidas junto a vías de superficie
            "window_m": 200.0,
            "max_slope_deg": 5.0,
            "remove_dips": True,   # aplanar también los hoyos, no solo los lomos
            "use_buildings": True, # un lomo no más alto que los edificios que tiene encima es falso
            # Solo mesetas con calles más bajas en los cuatro costados.
            "street_plane": True,
        },
    },
    # Cielo y bruma (ver ``mapgen.atmosphere``): datos que el complemento de Godot y el visor web usan para las
    # nubes y la niebla de distancia. clouds / haze apagan cada parte; month: 1 a 12 (0 = promedio del año).
    # basin_probe_km: radio del relieve grueso con que se mira si el punto está en un valle cerrado (0 = no mirar).
    # Por clima: cover = (nubosidad en la estación seca, en la lluviosa), kind = tipo de nube en cada una,
    # visibility_km = alcance de la vista con aire limpio, dust y humidity de 0 a 1 (color de la bruma).
    "atmosphere": {
        "enabled": True, "clouds": True, "haze": True, "month": 0, "basin_probe_km": 30.0,
        "cover_jitter": 0.06, "overcast": 0.8,
        "urban_haze": 0.45, "coastal_haze": 0.2, "basin_haze": 0.45, "altitude_clearing": 0.35,
        "min_visibility_km": 6.0, "max_visibility_km": 150.0,
        "climates": {
            "tropical_wet":  {"cover": (0.45, 0.75), "kind": {"dry": "cumulus", "wet": "cumulus"}, "visibility_km": 25.0, "dust": 0.0, "humidity": 0.9},
            "tropical_dry":  {"cover": (0.10, 0.60), "kind": {"dry": "cirrus",  "wet": "cumulus"}, "visibility_km": 35.0, "dust": 0.45, "humidity": 0.5},
            "arid_hot":      {"cover": (0.03, 0.15), "kind": {"dry": "cirrus",  "wet": "cumulus"}, "visibility_km": 30.0, "dust": 0.9, "humidity": 0.15},
            "arid_cold":     {"cover": (0.15, 0.35), "kind": {"dry": "cirrus",  "wet": "cumulus"}, "visibility_km": 60.0, "dust": 0.5, "humidity": 0.25},
            "mediterranean": {"cover": (0.08, 0.60), "kind": {"dry": "cirrus",  "wet": "stratus"}, "visibility_km": 45.0, "dust": 0.3, "humidity": 0.45},
            "subtropical":   {"cover": (0.35, 0.65), "kind": {"dry": "cumulus", "wet": "cumulus"}, "visibility_km": 30.0, "dust": 0.05, "humidity": 0.8},
            "temperate":     {"cover": (0.50, 0.78), "kind": {"dry": "cumulus", "wet": "stratus"}, "visibility_km": 35.0, "dust": 0.0, "humidity": 0.7},
            "boreal":        {"cover": (0.55, 0.78), "kind": {"dry": "cumulus", "wet": "stratus"}, "visibility_km": 50.0, "dust": 0.0, "humidity": 0.65},
            "subpolar":      {"cover": (0.60, 0.85), "kind": {"dry": "cumulus", "wet": "stratus"}, "visibility_km": 60.0, "dust": 0.0, "humidity": 0.7},
            "alpine":        {"cover": (0.30, 0.60), "kind": {"dry": "cumulus", "wet": "cumulus"}, "visibility_km": 120.0, "dust": 0.0, "humidity": 0.35},
            "polar":         {"cover": (0.45, 0.80), "kind": {"dry": "cirrus",  "wet": "stratus"}, "visibility_km": 80.0, "dust": 0.0, "humidity": 0.6},
        },
    },
    # Perspectiva aérea (ver ``mapgen.aerial``): niebla de distancia, color, altura y desaturación de lo lejano que
    # Godot aplica en su WorldEnvironment, y el tinte que la lejanía (relieve, cordillera, ciudad lejana) lleva
    # horneado. density_scale multiplica la extinción de la bruma; latitude_weight: cuánto pesa la humedad típica de
    # la latitud frente a la del clima; layer_top_m: cima de la capa de mezcla (la bruma se ralea sobre ella, con
    # scale_height_m); ground_fog: densidad de la niebla baja (por metro bajo ground_fog_clearance_m bajo el origen);
    # far_desaturation y desaturation_distance (fracción de la visibilidad): cuánto color pierde lo lejano;
    # rayleigh_per_m: el azul del aire limpio; bake: parte de la bruma horneada en la lejanía (0: la pone el motor);
    # max: tope del velo horneado.
    "aerial": {
        "enabled": True, "density_scale": 1.0, "latitude_weight": 0.35, "clear_visibility_km": 120.0,
        "layer_top_m": 1200.0, "min_layer_m": 250.0, "max_layer_m": 3000.0, "scale_height_m": 1200.0,
        "ground_fog": 0.0012, "ground_fog_clearance_m": 60.0,
        "aerial_perspective": 0.75, "far_desaturation": 0.35, "desaturation_distance": 0.4,
        "rayleigh_per_m": 1.2e-5, "bake": 0.0, "max": 0.8,
    },
}  # fmt: skip


def _merge(base: dict, extra: dict, where: str = "") -> dict:
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _merge(base[key], value, f"{where}{key}.")
        elif key in base or where.startswith(("vehicles.model_scale.", "roads.", "country_styles.", "vehicles.semi_share.", "vehicles.street.", "vehicles.zones.", "vehicles.country.", "vehicles.taxi.", "vehicles.bus.")) or where in ("buildings.default_roofs.", "country_styles.", "speeds.", "tags.") \
                or where.startswith(("tags.", "buildings.volumes.")):
            base[key] = value
        else:
            raise ValueError(f"Regla desconocida: {where}{key}")
    return base


def load_rules(path: str | None = None, overrides: dict | None = None) -> dict:
    """Reglas por omisión, con lo que traiga el archivo JSON encima."""
    rules = copy.deepcopy(DEFAULT_RULES)
    if path:
        with open(path, encoding="utf-8") as fh:
            _merge(rules, json.load(fh))
    if overrides:
        _merge(rules, overrides)
    return rules


def apply_tags(osm: dict, rules: dict) -> int:
    """Pone las etiquetas propias de ``rules["tags"]`` (claves ``way/123``, ``node/…``, ``relation/…``) en los
    elementos descargados. Devuelve cuántos elementos cambió."""
    wanted = rules.get("tags") or {}
    if not wanted:
        return 0

    def put(el, extra) -> None:
        tags = dict(el.get("tags") or {})
        for key, value in extra.items():
            if value in ("", None):
                tags.pop(key, None)
            else:
                tags[key] = str(value)
        el["tags"] = tags

    changed = 0
    areas = []
    for el in osm.get("elements", []):
        extra = wanted.get(f"{el.get('type')}/{el.get('id')}")
        if not extra:
            continue
        put(el, extra)
        changed += 1
        # Un recinto (campus, hospital, centro comercial) que no es edificio: lo de edificio y techo pasa a los de adentro.
        inherited = {k: v for k, v in extra.items() if k.startswith(INHERITED_PREFIXES)}
        if inherited and not (el.get("tags") or {}).get("building"):
            outline = _outline(el)
            if outline is not None:
                areas.append((outline, inherited))
    if areas:
        from shapely.geometry import Point

        for el in osm.get("elements", []):
            tags = el.get("tags") or {}
            if el.get("type") not in ("way", "relation") or not (tags.get("building") or tags.get("building:part")):
                continue
            centre = _centre(el)
            if centre is None:
                continue
            for outline, inherited in areas:
                if outline.contains(Point(centre)):
                    # Lo que el edificio ya trae en OSM manda sobre lo heredado del recinto.
                    put(el, {k: v for k, v in inherited.items() if k not in tags})
                    changed += 1
                    break
    return changed


INHERITED_PREFIXES = ("building:", "roof:")


def _coords(geometry) -> list[tuple[float, float]]:
    return [(g["lon"], g["lat"]) for g in geometry or [] if g and "lat" in g]


def _outline(el):
    """Contorno (lon, lat) de una vía cerrada o de los anillos exteriores de una relación; None si no tiene."""
    from shapely.geometry import Polygon
    from shapely.ops import polygonize, unary_union

    if el.get("type") == "way":
        pts = _coords(el.get("geometry"))
        return Polygon(pts) if len(pts) >= 4 and pts[0] == pts[-1] else None
    lines = [_coords(m.get("geometry")) for m in el.get("members", []) if m.get("role", "outer") in ("outer", "")]
    from shapely.geometry import LineString

    polys = list(polygonize(unary_union([LineString(p) for p in lines if len(p) >= 2]))) if lines else []
    return unary_union(polys) if polys else None


def _centre(el):
    pts = _coords(el.get("geometry"))
    if not pts and el.get("type") == "relation":
        pts = [p for m in el.get("members", []) if m.get("role") == "outer" for p in _coords(m.get("geometry"))]
    if el.get("center"):
        return (el["center"]["lon"], el["center"]["lat"])
    if not pts:
        return None
    return (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))


def road_rule(rules: dict, highway: str) -> dict | None:
    rule = rules["roads"].get(highway)
    if rule is None:
        return None
    # Un tipo definido a medias en el archivo del usuario hereda de «residential».
    return {**rules["roads"]["residential"], **rule}


def country_style(rules: dict) -> dict:
    """Estilos de pintura y señales del país en uso: los de ``default`` con lo que anote el país encima."""
    styles = rules.get("country_styles", {})
    code = str(rules.get("country", "")).upper()
    return {**styles.get("default", {}), **(styles.get(code, {}) if code != "DEFAULT" else {})}
