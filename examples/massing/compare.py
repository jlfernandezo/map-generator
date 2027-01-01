"""Compare against separately downloaded municipal GeoJSON. No data enters mapgen generate."""
import json
import sys
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import shape

from mapgen import geo, massing, osm
from examples.massing.export import CASES, HERE


def compare(key, path, surveys=()):
    proj = geo.Projection(*CASES[key])
    fs = osm.parse_osm(json.loads((HERE / (key + ".json")).read_text()), proj)
    kept, plans = massing.collect(fs, shapely.box(-70, -70, 70, 70), surveys)
    outline = kept[0].geom
    model = plans[id(kept[0].geom)]
    refs = []
    for feature in json.loads(path.read_text())["features"]:
        poly = shapely.transform(shape(feature["geometry"]), lambda x, y: proj.to_local(y, x), interleaved=False)
        if poly.intersection(outline).area < .5 * poly.area:
            continue
        t = feature["properties"]
        z = {"berlin": t.get("hoehe"), "plaza": float(t.get("height_roof", 0)) * .3048, "alden": None}[key]
        refs.append((poly, z))
    measured = shapely.union_all([p for p, _ in refs])
    result = {"municipal_parts": len(refs), "footprint_m2": outline.area, "reference_m2": measured.area,
              "footprint_iou": measured.intersection(outline).area / measured.union(outline).area,
              "volume_m3": model.report(0)["volume_m3"], "top_m": model.bands[-1].top}
    if key != "alden":
        result["reference_top_m"] = max(z for _, z in refs)
    if key == "berlin":
        zs = sorted({0, *(z for _, z in refs), *(b.top for b in model.bands)})
        common, total = 0., 0.
        profiles = []
        for lo, hi in zip(zs, zs[1:]):
            ref = shapely.union_all([p for p, z in refs if z >= hi])
            pred = next((b.footprint for b in model.bands if b.bottom <= lo < b.top), shapely.Polygon())
            common += ref.intersection(pred).area * (hi - lo)
            total += ref.area * (hi - lo)
            profiles.append((ref, pred, hi))
        result["reference_volume_m3"] = total
        result["volume_iou"] = common / (result["volume_m3"] + total - common)
        # Same horizontal and vertical scales. Project each band onto the east axis.
        svg = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 530 374">',
               '<rect width="530" height="374" fill="white"/>']
        for j, title in enumerate(("Láser municipal", "OSM + cotas de cubierta" if surveys else "OSM y niveles")):
            svg.append(f'<text x="{25+265*j}" y="20" font-family="sans-serif" font-size="14">{title}</text>')
            lo = 0
            for row in profiles:
                for geom in shapely.get_parts(row[j]):
                    if geom.is_empty:
                        continue
                    x, _, right, _ = geom.bounds
                    svg.append(f'<rect x="{135+265*j+x*2.6}" y="{340-row[2]*2.6}" width="{(right-x)*2.6}" '
                               f'height="{(row[2]-lo)*2.6+.15}" fill="{("#19766B", "#2E507C")[j]}"/>')
                lo = row[2]
        svg.append('</svg>')
        (HERE / ('berlin_calibrated.svg' if surveys else 'berlin.svg')).write_text('\n'.join(svg) + '\n')
    return result


if __name__ == "__main__":
    print(json.dumps({key: compare(key, Path(path)) for key, path in
                      zip(("berlin", "plaza", "alden"), sys.argv[1:], strict=True)}, indent=2))
