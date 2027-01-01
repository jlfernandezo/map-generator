"""Línea de comandos: ``mapgen generate``, ``mapgen corridor``, ``mapgen extend``, ``mapgen recorrido``, ``mapgen serve``, ``mapgen check``, ``mapgen rules`` y ``mapgen doctor``."""

from __future__ import annotations

import argparse
import json
import sys
from typing import TYPE_CHECKING

from . import __version__

if TYPE_CHECKING:  # el generador se carga al usarlo: «mapgen doctor» debe poder avisar que falta una biblioteca
    from .scene import Options

from .climate import PROFILES as CLIMATES


def _pair(text: str) -> tuple[float, float]:
    try:
        lat, lon = (float(v) for v in text.replace(";", ",").split(","))
    except ValueError:
        raise argparse.ArgumentTypeError("se escribe LAT,LON, por ejemplo -33.4372,-70.6506") from None
    return lat, lon


def _add_generate(sub) -> None:
    p = sub.add_parser("generate", help="Genera un modelo 3D alrededor de un punto")
    p.add_argument("lat", type=float, help="Latitud en grados decimales (ej. -33.4372)")
    p.add_argument("lon", type=float, help="Longitud en grados decimales (ej. -70.6506)")
    p.add_argument("-r", "--radius", type=float, default=300.0, help="Radio en metros; el mapa es un cuadrado de 2 x radio (300)")
    p.add_argument("-o", "--output", default="output/map.glb", help="Archivo .glb de salida")
    p.add_argument("--tiles", type=float, default=0.0, metavar="METROS",
                   help="Mapa en partes para mapas grandes: en vez de un .glb, una carpeta con un .glb por baldosa de este lado, texturas compartidas y tiles.json")
    p.add_argument("--yard-ortho", help="Manifiesto JSON de ortofoto local para patios de contenedores")
    p.add_argument("--ais-snapshot", help="Instantánea civil autorizada local (JSON mapgen-ais-1)")
    p.add_argument("--ais-at", help="Instante de reproducción ISO 8601 con zona. Por defecto ahora")
    p.add_argument("--ais-max-age", type=int, default=300, help="Caducidad en segundos (1 a 3600)")
    _add_options(p)


def _add_corridor(sub) -> None:
    p = sub.add_parser("corridor", help="Genera solo una franja alrededor de una línea (el trazado de un metro o un tren), en tramos")
    p.add_argument("--path", required=True, metavar="ARCHIVO",
                   help="Trazado: GeoJSON con LineString o MultiLineString (lon, lat), o lista de puntos lat,lon en .json o .csv")
    p.add_argument("--corridor-width", type=float, default=200.0, metavar="METROS", help="Ancho de la franja a cada lado de la línea (200)")
    p.add_argument("--chunk-along", type=float, default=400.0, metavar="METROS", help="Largo de cada tramo a lo largo de la línea (400)")
    p.add_argument("--origin", type=_pair, metavar="LAT,LON",
                   help="Origen geográfico común de todos los tramos (por omisión, el primer punto de la línea). "
                        "Usa el mismo en todas tus líneas para que calcen entre sí")
    p.add_argument("--skip", default="", metavar="DESDE-HASTA[,…]",
                   help="Tramos que no se generan, como distancias en metros a lo largo de la línea (ej. 1200-1850,4000-4600): los túneles")
    p.add_argument("--skip-area", metavar="ARCHIVO", help="GeoJSON con polígonos que tampoco se generan")
    p.add_argument("--anchos", "--widths", default="", metavar="DESDE-HASTA:ANCHO[,…]", dest="widths",
                   help="Otro ancho por lado en esos tramos (metros a lo largo de la línea), por ejemplo 1200-1850:350")
    p.add_argument("--ancho-viaducto", "--viaduct-width", type=float, default=0.0, metavar="METROS", dest="viaduct_width",
                   help="Ancho por lado donde la línea va en puente o en alto según OSM, que se ve más lejos (0: igual que el resto)")
    p.add_argument("--restart", action="store_true", help="Rehacer todos los tramos aunque la carpeta ya tenga los de una corrida igual")
    p.add_argument("--lejania", "--backdrop", type=float, default=60.0, metavar="KM", dest="backdrop",
                   help="Relieve real alrededor de la franja hasta esta distancia, para el horizonte (60; 0 lo apaga)")
    p.add_argument("--edificios-lejanos", "--far-buildings", type=float, default=3.0, metavar="KM", dest="far_buildings",
                   help="Edificios de 40 m o más hasta esta distancia de la franja, sin detalle (3; 0 los apaga)")
    p.add_argument("-o", "--output", default="output/corredor", help="Carpeta de salida (un .glb y un .json por tramo, texturas y corredor.json)")
    p.set_defaults(lat=0.0, lon=0.0, radius=300.0, tiles=0.0)
    _add_options(p)


def _add_extend(sub) -> None:
    p = sub.add_parser("extend", help="Agranda un mapa por partes (generado con --tiles) hacia el norte, el sur, el este o el oeste")
    p.add_argument("folder", help="Carpeta del mapa: la que tiene tiles.json")
    p.add_argument("--norte", "--north", type=float, default=0.0, metavar="METROS", help="Metros que se suman hacia el norte")
    p.add_argument("--sur", "--south", type=float, default=0.0, metavar="METROS", help="Metros que se suman hacia el sur")
    p.add_argument("--este", "--east", type=float, default=0.0, metavar="METROS", help="Metros que se suman hacia el este")
    p.add_argument("--oeste", "--west", type=float, default=0.0, metavar="METROS", help="Metros que se suman hacia el oeste")
    p.add_argument("--mapillary-token", help="Token de Mapillary (o variable MAPILLARY_TOKEN), si el mapa lo usó")
    p.add_argument("--cache-dir", default=".mapgen-cache", help="Carpeta de caché de descargas")
    p.add_argument("--offline", action="store_true", help="No usar la red: solo lo ya descargado en la caché")
    p.add_argument("--quiet", action="store_true", help="No mostrar el avance")


def _add_options(p) -> None:
    p.add_argument("--agriculture", help="Parcelas agrícolas GeoJSON con procedencia y licencia (docs/agriculture)")
    p.add_argument("--resolution", type=float, default=0.3, help="Metros por píxel de la textura del suelo (0.3)")
    p.add_argument("--visual", choices=("low", "medium", "high", "ultra"), help="Detalle de vehículos, agua, puertos y mobiliario")
    p.add_argument("--ground", choices=("tiled", "catalog", "satellite"), default="tiled",
                   help="Suelo: tiled = materiales repetidos a tamaño real (por omisión); catalog = una imagen pintada por baldosa; satellite = la foto satelital")
    p.add_argument("--textures", help="Carpeta con texturas propias (grass.jpg, grass_normal.jpg, grass_orm.jpg…)")
    p.add_argument("--texture-size", type=int, default=1024, help="Lado en píxeles de cada textura de material (1024)")
    p.add_argument("--no-download-textures", action="store_true", help="No bajar las texturas CC0 del catálogo; usar las generadas por código")
    p.add_argument("--terrain-step", type=float, default=4.0, help="Tamaño de celda del terreno en metros (4)")
    p.add_argument("--terrain-smooth", type=float, default=15.0, help="Suavizado del relieve en metros (15)")
    p.add_argument("--chunk-size", type=float, default=512.0, help="Lado de cada baldosa de terreno en metros (512)")
    p.add_argument("--max-texture", type=int, default=4096, help="Tamaño máximo de cada textura satelital (4096)")
    p.add_argument("--flat", action="store_true", help="Terreno plano, sin elevación")
    p.add_argument("--flatten-window", type=float, help="Relieve falso: largo en metros dentro del cual un lomo se aplana (200)")
    p.add_argument("--flatten-slope", type=float, help="Relieve falso: pendiente máxima en grados de un lomo que se aplana (5)")
    p.add_argument("--no-flatten", action="store_true", help="No corregir relieve falso")
    p.add_argument("--no-buildings", action="store_true", help="Sin edificios")
    p.add_argument("--no-roads", action="store_true", help="Sin mallas de calles (quedan en la imagen satelital)")
    p.add_argument("--no-water", action="store_true", help="Sin mallas de agua")
    p.add_argument("--no-level-water", action="store_true",
                   help="No emparejar el agua: por omisión lagos y mar quedan planos y los ríos solo bajan, corrigiendo la elevación bajo ellos")
    p.add_argument("--no-trees", action="store_true", help="Sin árboles")
    p.add_argument("--max-trees", type=int, default=6000, help="Máximo de árboles (6000)")
    p.add_argument("--tree-inventory", help="CSV WGS84 de arbolado municipal (docs/regional-trees.md)")
    p.add_argument("--climate", default="auto", choices=["auto", *CLIMATES],
                   help="Clima con que se elige la vegetación sin etiquetar y el techo normal de las casas. "
                        "auto (por omisión) lo deduce de la latitud, la altura, la región y lo que se ve en el lugar")
    p.add_argument("--no-furniture", action="store_true", help="Sin faroles, semáforos, bancas ni paraderos")
    p.add_argument("--no-barriers", action="store_true", help="Sin rejas, muros ni setos")
    p.add_argument("--no-front-yards", action="store_true", help="Sin antejardines, rejas de las casas ni muros medianeros")
    p.add_argument("--no-rails", action="store_true",
                   help="Sin vías, andenes ni viaductos ferroviarios (su franja queda libre igual, para poner los propios)")
    p.add_argument("--night-lights", action="store_true", help="Luces de farol dentro del modelo, y faroles y ventanas que brillan")
    p.add_argument("--max-lights", type=int, default=300, help="Tope de luces dentro del modelo (por omisión: 300)")
    p.add_argument("--light-intensity", type=float, default=150.0, help="Intensidad de cada luz de farol, en candelas (por omisión: 150)")
    p.add_argument("--light-temperature", type=float, default=3000.0,
                   help="Temperatura de color de los faroles, en Kelvin: 2000 sodio, 3000 cálido, 4000 neutro, 5500 frío (por omisión: 3000)")
    p.add_argument("--no-urban-details", action="store_true", help="Sin letreros con el nombre de los locales, toldos ni detalles de la ciudad (canchas, juegos, tumbas, fuentes, monumentos, nombres de calle…)")
    p.add_argument("--parked-cars", action="store_true", help="Autos estacionados donde OpenStreetMap dice que se estaciona (calles y playas)")
    p.add_argument("--traffic", action="store_true", help="Autos, buses y camiones circulando por las pistas de las calles (y su tramo del grafo en el .json)")
    p.add_argument("--no-clouds", "--sin-nubes", action="store_true", dest="no_clouds", help="Sin datos de nubes para el cielo de Godot y del visor")
    p.add_argument("--no-haze", "--sin-bruma", action="store_true", dest="no_haze", help="Sin bruma de distancia (niebla según clima, ciudad y valle)")
    p.add_argument("--date", "--fecha", default=None, dest="date", metavar="AAAA-MM-DD",
                   help="Fecha para la estación del follaje (árboles caducos sin hojas o amarillos en otoño-invierno, según el hemisferio). "
                        "Por omisión, el mes de --mes; sin ninguno, todos con hojas")
    p.add_argument("--month", "--mes", type=int, default=0, choices=range(0, 13), metavar="1-12", dest="month",
                   help="Mes del año para las nubes, la bruma y el sol (0 = promedio del año)")
    p.add_argument("--pedestrians", action="store_true",
                   help="Peatones en veredas, cruces, paraderos, plazas y andenes; más donde hay comercio y estaciones")
    p.add_argument("--no-power-lines", action="store_true", help="Sin postes, torres ni cables de las líneas eléctricas")
    p.add_argument("--fuel-mode", choices=("evidence", "illustrative"), default="evidence",
                   help="Bencineras con equipos observados (evidence) o con distribución de respaldo (illustrative)")
    p.add_argument("--no-facade-details", action="store_true",
                   help="Fachadas como antes: planas, sin relieve, planta baja propia, cornisas ni balcones")
    p.add_argument("--no-roof-details", action="store_true",
                   help="Sin pretiles, equipos de techo, zócalo comercial (vitrinas) ni balizas en edificios altos")
    p.add_argument("--no-photos", action="store_true", help="No usar fotos de calle para el color de las fachadas")
    p.add_argument("--no-ml-buildings", action="store_true", help="No completar con huellas detectadas en imágenes los edificios que OSM no tiene")
    p.add_argument("--no-landmarks", action="store_true", help="No tratar distinto a los edificios emblemáticos ni consultar Wikidata")
    p.add_argument("--save-references", action="store_true", help="Guardar las fotos de referencia de los edificios emblemáticos junto al modelo")
    p.add_argument("--mapillary-token", help="Token de Mapillary (o variable MAPILLARY_TOKEN) para sumar sus fotos")
    p.add_argument("--city-model", help="Manifiesto local con sólidos LoD2 CityJSON o CityGML y licencia")
    p.add_argument("--photo-coverage", action="store_true", help="Priorizar caras y secuencias al limitar fotos (experimental)")
    p.add_argument("--max-photos", type=int, default=400, help="Máximo de fotos de calle a analizar (400)")
    p.add_argument("--rules", help="Archivo JSON con reglas de calles (ver «mapgen rules»)")
    p.add_argument("--models", help="Carpeta con modelos .glb propios (tree_broadleaf.glb, lamp.glb, ...)")
    p.add_argument("--instancing", action="store_true",
                   help="Árboles y mobiliario como copias de un modelo (archivo mucho más liviano). Godot solo las importa con el complemento docs/godot/addons/mapgen")
    p.add_argument("--no-instancing", action="store_true", help=argparse.SUPPRESS)  # era la opción anterior; hoy es el comportamiento normal
    p.add_argument("--no-tiles-lod", action="store_true", help="Con --tiles o en un corredor, no escribir la versión liviana de cada parte para ver de lejos")
    p.add_argument("--copy-triangles", type=int, default=500_000,
                   help="Tope de triángulos para las copias fundidas de árboles y mobiliario; sobre él sus modelos se simplifican. 0 = nunca (500000)")
    p.add_argument("--no-compact", action="store_true", help="Guardar las mallas sin compactar (todo en 32 bits, como antes)")
    p.add_argument("--no-collision", action="store_true", help="No marcar terreno y edificios para colisión en Godot")
    p.add_argument("--imagery-url", help="Plantilla XYZ de otro proveedor de imagen, con {z} {x} {y}")
    p.add_argument("--imagery-max-zoom", type=int, help="Zoom máximo de ese proveedor")
    p.add_argument("--imagery-attribution", help="Atribución de ese proveedor")
    p.add_argument("--cache-dir", default=".mapgen-cache", help="Carpeta de caché de descargas")
    p.add_argument("--no-graph", action="store_true", help="No escribir el grafo de calles para navegación (archivo «_grafo.json»)")
    p.add_argument("--no-places", action="store_true", help="No incluir lugares con nombre, direcciones ni nombres de calles en el .json")
    p.add_argument("--no-quality", "--sin-revision", action="store_true", dest="no_quality",
                   help="No revisar la escena al terminar (sección «quality» del .json: edificios sobre la vía, agua de más, objetos flotando…)")
    p.add_argument("--offline", action="store_true", help="No usar la red: solo lo ya descargado en la caché")
    p.add_argument("--quiet", action="store_true", help="No mostrar el avance")


def _add_serve(sub) -> None:
    p = sub.add_parser("serve", help="Abre la interfaz web con mapa en el navegador de este equipo")
    p.add_argument("--host", default="127.0.0.1",
                   help="Dirección donde escucha la interfaz; la de omisión solo es visible desde este equipo")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--no-browser", action="store_true", help="No abrir el navegador al partir")
    p.add_argument("--output-dir", default="output", help="Carpeta donde se guardan los modelos")
    p.add_argument("--cache-dir", default=".mapgen-cache")
    p.add_argument("--rules", help="Archivo JSON con reglas de calles")
    p.add_argument("--models", help="Carpeta con modelos .glb propios")


def _add_ride(sub) -> None:
    p = sub.add_parser("recorrido", help="Arma un recorrido desde la ventana del tren por un corredor ya generado")
    p.add_argument("folder", help="Carpeta del corredor (la que tiene corredor.json)")
    p.add_argument("--desde", help="Tramo inicial (p. ej. parte_010); por omisión, el primero")
    p.add_argument("--hasta", help="Tramo final; por omisión, el último. Si va antes que --desde, se recorre al revés")
    p.add_argument("--otra-via", action="store_true", help="Ir por la otra vía (la de enfrente)")
    p.add_argument("--vistas", type=float, metavar="METROS", help="Además, escribir vistas cada METROS para un render cuadro a cuadro")
    p.add_argument("-o", "--output", help="Archivo de salida (por omisión recorrido.json dentro de la carpeta)")


def _ride(args) -> int:
    from pathlib import Path

    from . import ride

    data = ride.track(args.folder, args.desde, args.hasta, -1.0 if args.otra_via else 1.0)
    if len(data["points"]) < 2:
        print("Error: no se encontraron rieles que seguir en esos tramos.", file=sys.stderr)
        return 1
    out = Path(args.output or Path(args.folder) / "recorrido.json")
    out.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    print(f"{out}: {data['length']:.0f} m por {len(data['pieces'])} tramos", file=sys.stderr)
    if args.vistas:
        rows = [f"f{n:05d}:" + ",".join(f"{v:.2f}" for v in (*eye, *aim)) for n, (eye, aim) in enumerate(ride.views(data, args.vistas))]
        out.with_suffix(".views").write_text(";".join(rows), encoding="utf-8")
        print(f"{out.with_suffix('.views')}: {len(rows)} cuadros", file=sys.stderr)
    return 0


def _add_doctor(sub) -> None:
    p = sub.add_parser("doctor", help="Revisa que Python, las bibliotecas, la caché y los servidores de datos estén en orden")
    p.add_argument("--cache-dir", default=".mapgen-cache", help="Carpeta de caché que se va a revisar")
    p.add_argument("--no-network", action="store_true", help="No probar los servidores de datos")
    p.add_argument("--timeout", type=float, default=15.0, help="Segundos de espera por servidor (15)")


def _add_check(sub) -> None:
    p = sub.add_parser("check", help="Revisa una salida ya generada (un .glb, o una carpeta de tramos o partes) y lista lo que se ve mal")
    p.add_argument("target", help="Archivo .glb o carpeta con archivos .glb (y su .json al lado)")
    p.add_argument("--write", "--escribir", action="store_true", dest="write", help="Guardar la revisión en la sección «quality» del .json de cada uno")
    p.add_argument("--json", action="store_true", help="Escribir el resultado completo en JSON en vez del resumen")
    p.add_argument("--max", type=int, default=20, help="Hallazgos que se muestran por archivo en el resumen (20)")


def _check(args) -> int:
    from . import quality

    try:
        result = quality.check_output(args.target, args.write, lambda message: print(message, file=sys.stderr))
    except (ValueError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    for row in result["results"]:
        sev = row["by_severity"]
        print(f"{row['glb']}: {sev.get('error', 0)} errores, {sev.get('aviso', 0)} avisos")
        for f in row["findings"][: max(0, args.max)]:
            where = ", ".join(f"{v:g}" for v in f["position"])
            link = f"  {f['edit_url']}" if f.get("edit_url") else ""
            print(f"  [{f['severity']}] {f['type']} en ({where}): {f['message']}{link}")
        if len(row["findings"]) > args.max:
            print(f"  … y {len(row['findings']) - args.max} más (usa --json para verlos todos)")
    totals = ", ".join(f"{k}: {n}" for k, n in sorted(result["counts"].items())) or "nada que informar"
    print(f"{result['files']} archivo(s) revisado(s): {totals}")
    return 0


def options_from_args(args) -> Options:
    from .scene import Options

    opts = Options(
        lat=args.lat,
        lon=args.lon,
        radius=args.radius,
        output=args.output,
        agriculture=args.agriculture,
        resolution=args.resolution,
        ground=args.ground, visual=args.visual,
        textures_dir=args.textures,
        texture_size=args.texture_size,
        download_textures=not args.no_download_textures,
        terrain_step=args.terrain_step,
        terrain_smooth=args.terrain_smooth,
        chunk_size=args.chunk_size,
        max_texture=args.max_texture,
        flat=args.flat,
        buildings=not args.no_buildings,
        roads=not args.no_roads,
        water=not args.no_water,
        ais_snapshot=getattr(args, "ais_snapshot", None),
        ais_at=getattr(args, "ais_at", None),
        ais_max_age=getattr(args, "ais_max_age", 300),
        level_water=not args.no_level_water,
        trees=not args.no_trees,
        max_trees=args.max_trees,
        tree_inventory=args.tree_inventory,
        climate=args.climate,
        date=args.date,
        collision=not args.no_collision,
        furniture=not args.no_furniture,
        barriers=not args.no_barriers,
        front_yards=not args.no_front_yards,
        rails=not args.no_rails,
        night_lights=args.night_lights,
        max_lights=max(1, args.max_lights),
        light_intensity=args.light_intensity,
        light_temperature=min(8000.0, max(1800.0, args.light_temperature)),
        roof_details=not args.no_roof_details,
        facade_details=not args.no_facade_details,
        fuel_mode=args.fuel_mode,
        urban_details=not args.no_urban_details,
        parked_cars=args.parked_cars,
        traffic=args.traffic,
        pedestrians=args.pedestrians,
        power_lines=not args.no_power_lines,
        photos=not args.no_photos,
        landmarks=not args.no_landmarks,
        ml_buildings=not args.no_ml_buildings,
        save_references=args.save_references,
        mapillary_token=args.mapillary_token,
        max_photos=args.max_photos,
        city_model=getattr(args, "city_model", None),
        photo_coverage=getattr(args, "photo_coverage", False),
        rules_path=args.rules,
        yard_ortho=getattr(args, "yard_ortho", None),
        models_dir=args.models,
        instancing=args.instancing and not args.no_instancing,
        graph=not args.no_graph,
        places=not args.no_places,
        quality=not getattr(args, "no_quality", False),
        copy_triangles=max(0, args.copy_triangles),
        compact=not args.no_compact,
        tiles=max(0.0, args.tiles),
        tiles_lod=not args.no_tiles_lod,
        cache_dir=args.cache_dir,
        offline=args.offline,
    )
    flatten = {}
    if args.flatten_window is not None:
        flatten["window_m"] = args.flatten_window
    if args.flatten_slope is not None:
        flatten["max_slope_deg"] = args.flatten_slope
    if args.no_flatten:
        flatten["enabled"] = False
    if flatten:
        opts.rules = {"terrain": {"flatten": flatten}}
    sky = {k: v for k, v in (("clouds", False if args.no_clouds else None), ("haze", False if args.no_haze else None), ("month", args.month or None)) if v is not None}
    if sky:
        opts.rules = {**(opts.rules or {}), "atmosphere": sky}
    if args.imagery_url:
        opts.imagery_url = args.imagery_url
        opts.imagery_attribution = args.imagery_attribution or "Imagen: proveedor indicado por el usuario"
    if args.imagery_max_zoom:
        opts.imagery_max_zoom = args.imagery_max_zoom
    return opts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="mapgen", description="Modelos 3D de cualquier punto del mundo, listos para Godot")
    parser.add_argument("--version", action="version", version=f"mapgen {__version__}", help="Muestra la versión y sale")
    sub = parser.add_subparsers(dest="command", required=True)
    _add_generate(sub)
    _add_corridor(sub)
    _add_extend(sub)
    _add_ride(sub)
    _add_serve(sub)
    _add_doctor(sub)
    _add_check(sub)
    sub.add_parser("rules", help="Muestra las reglas de calles por omisión, para copiarlas y editarlas")
    args = parser.parse_args(argv)

    if args.command == "rules":
        from .rules import DEFAULT_RULES

        print(json.dumps(DEFAULT_RULES, ensure_ascii=False, indent=2))
        return 0

    if args.command == "recorrido":
        return _ride(args)

    if args.command == "check":
        return _check(args)

    if args.command == "doctor":
        from .doctor import report, run_checks

        return report(run_checks(args.cache_dir, network=not args.no_network, timeout=args.timeout))

    if args.command == "serve":
        from .server import serve

        serve(args.host, args.port, args.output_dir, args.cache_dir, args.rules, args.models,
              open_browser=not args.no_browser)
        return 0

    def progress(fraction: float, message: str) -> None:
        if not args.quiet:
            print(f"[{fraction * 100:3.0f}%] {message}", file=sys.stderr, flush=True)

    try:
        from .scene import generate
    except ImportError as exc:
        print(f"Error: falta una biblioteca ({exc}). Ejecuta «mapgen doctor» para ver cuál.", file=sys.stderr)
        return 1
    try:
        if args.command == "extend":
            from . import extend

            summary = extend.extend_map(args.folder, {"norte": args.norte, "sur": args.sur, "este": args.este, "oeste": args.oeste},
                                        args.cache_dir, args.offline, args.mapillary_token, progress)  # fmt: skip
        elif args.command == "corridor":
            from pathlib import Path

            from . import corridor

            summary = corridor.generate_corridor(
                options_from_args(args), corridor.read_path(args.path), args.corridor_width, args.chunk_along, args.origin,
                corridor.parse_ranges(args.skip),
                corridor.parse_polygons(Path(args.skip_area).read_text(encoding="utf-8")) if args.skip_area else None,
                args.restart, progress, backdrop_km=args.backdrop, far_buildings_km=args.far_buildings,
                widths=corridor.parse_widths(args.widths), viaduct_width=args.viaduct_width,
            )  # fmt: skip
            summary = {k: v for k, v in summary.items() if k != "pieces"} | {"pieces": len(summary["pieces"])}
        else:
            summary = generate(options_from_args(args), progress)
    except (ValueError, RuntimeError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
