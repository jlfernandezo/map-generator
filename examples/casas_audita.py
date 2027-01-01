"""Tabla Markdown navegable. Uso: PYTHONPATH=. python examples/casas_audita.py ruta/mapa.json ..."""
import json
from pathlib import Path
import sys

import numpy as np

from mapgen.geo import Projection, lonlat_to_tile_frac


def audit(path):
    scene = json.loads(path.read_text())
    proj = Projection(scene["origin"]["lat"], scene["origin"]["lon"])
    half = scene["size_m"] / 2
    s, w = proj.to_geo(-half, -half)
    n, e = proj.to_geo(half, half)
    x, y = lonlat_to_tile_frac(np.array([s, n]), np.array([w, e]), 0)
    x, y = (x-.5)*40075016.68557849, (.5-y)*40075016.68557849
    image = ("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/export"
             f"?bbox={x[0]:.2f},{y[0]:.2f},{x[1]:.2f},{y[1]:.2f}&bboxSR=3857&imageSR=3857&size=400,400&format=jpg&f=image")
    photos = {p["id"]: p["url"] for p in scene["photos"] if p["source"] == "panoramax"}
    print(f"\n## {path.stem}\n\n[Imagen aérea del recorte completo]({image})\n")
    print("| OSM | Frente | m² de planta | m de frente | Pisos OSM / dibujados | RGB aéreo | Tono de fachada | Referencia |")
    print("|---|---|---:|---:|---|---|---|---|")
    for h in sorted(scene["houses"], key=lambda r: r["osm_id"]):
        uid = h["osm_id"]
        lat, lon = proj.to_geo(*h["front_xy"])
        rgb = h["image_inference"].get("roof_rgb", "—")
        levels = h["osm"].get("building:levels", "—")
        source = h["source"]
        links = [f"[Ficha]({source})"] if source else []
        links += [f"[Foto {i+1}]({photos[key]})" for i, key in enumerate(h["candidate_photo_ids"]) if key in photos]
        print(f"| [{uid}](https://www.openstreetmap.org/way/{uid}) "
              f"| [Mapa](https://www.google.com/maps/@{lat:.7f},{lon:.7f},21z/data=!3m1!1e3) "
              f"| {h['footprint_m2']} | {h['front_m']} | {levels} / {h['estimated']['levels_drawn']} "
              f"| {rgb} | {h['facade_colour_source']} | {' · '.join(links) or '—'} |")


if __name__ == "__main__":
    print("# Frentes por huella\n\n© colaboradores de OpenStreetMap, ODbL. [Licencia](https://www.openstreetmap.org/copyright). "
          "Las áreas y anchos se calculan en la proyección local. El punto del frente es estimado. "
          "RGB es la mediana de píxeles del techo, con posibles sombras o desplazamientos. "
          "Las fotos son candidatas por proyección, sin garantía de visibilidad. Un guion indica dato ausente. "
          "Las imágenes externas se consultan al abrir sus enlaces y pueden cambiar.")
    for arg in sys.argv[1:]:
        audit(Path(arg))
