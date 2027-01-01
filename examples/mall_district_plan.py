"""Planos de contraste de OSM para los recortes de generate.sh, sin imágenes de terceros."""
import json
from pathlib import Path
import sys

from shapely import box, get_parts

from mapgen.fetch import Fetcher
from mapgen.geo import Projection
from mapgen.mall_access import collect
from mapgen.osm import fetch_osm, parse_osm


def plan(cache, model, name, osm_id, entrance):
    meta = json.loads((model / (name + ".json")).read_text())
    p = Projection(meta["origin"]["lat"], meta["origin"]["lon"])
    r = meta["size_m"] / 2
    extent = box(-r, -r, r, r)
    bounds = (*p.to_geo(-r, -r), *p.to_geo(r, r))
    fetcher = Fetcher(cache / name, offline=True)
    osm = fetch_osm(fetcher, *bounds)
    features = parse_osm(osm, p)
    door = collect(fetcher, osm, bounds, p)[entrance][0]
    footprint = next(f.geom for f in features if f.kind == "building" and f.osm_id == osm_id
                     and f.geom.exterior.distance(door) < .05)
    lines = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{-r} {-r} {2*r} {2*r}">',
             f'<rect x="{-r}" y="{-r}" width="{2*r}" height="{2*r}" fill="#f7f5f0"/>']

    def path(coords):
        return "M" + " ".join(f"{x:.1f},{-y:.1f}" for x, y in coords)

    for f in sorted(features, key=lambda f: f.kind in ("building", "building_part")):
        if f.kind == "road":
            walk = f.tags.get("highway") in ("footway", "pedestrian", "path", "steps")
            if f.tags.get("indoor") == "yes":
                continue
            for part in get_parts(f.geom.intersection(extent)):
                if part.geom_type == "LineString" and not part.is_empty:
                    color = "#a17948" if walk else "#b7c2c9"
                    lines.append(f'<path d="{path(part.simplify(.4).coords)}" fill="none" stroke="{color}" stroke-width="{1 if walk else 3}"/>')
        elif f.kind in ("building", "building_part") or f.tags.get("amenity") == "parking":
            fill = "#ffc870" if f.tags.get("amenity") == "parking" else "#dddeda"
            if f.geom is footprint or (f.kind == "building_part" and footprint.covers(f.geom.representative_point())):
                fill = "#55baa6"
            for part in get_parts(f.geom.intersection(extent)):
                if part.geom_type == "Polygon" and not part.is_empty:
                    d = " ".join(path(r.coords) + "Z" for r in [part.exterior, *part.interiors])
                    lines.append(f'<path d="{d}" fill="{fill}" fill-rule="evenodd" stroke="#45606c" stroke-width=".65"/>')
    lines.append(f'<circle cx="{door.x:.1f}" cy="{-door.y:.1f}" r="5" stroke="white" stroke-width="2" fill="#c92e29"/>')
    lines.append("</svg>")
    (model / (name + ".svg")).write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    cache, model = map(Path, sys.argv[1:])
    for row in json.loads(Path(__file__).with_name("mall-district").joinpath("observations.json").read_text()):
        plan(cache, model, Path(row["image"]).stem, int(row["osm"].split("/")[1]), row["entrance"])
