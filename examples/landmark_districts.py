"""Reproducible neighbourhood inputs for the standard CLI (public OSM + Terrarium)."""

import json
from importlib.util import find_spec
import sys
import subprocess
from pathlib import Path
import requests
from mapgen import extras, osm, terrain
from mapgen.geo import Projection
from mapgen.fetch import Fetcher

SITES = {
    "par": (48.8737782, 2.2950354, 200, "2.2919,48.8717,2.2982,48.8759", "FR"),
    "ber": (52.5162749, 13.37770245, 190, "13.3744,52.5142,13.3810,52.5183", "DE"),
    "cl": (-33.4644748, -70.6106323, 250, "-70.6139,-33.4672,-70.6074,-33.4617", "CL"),
}

WINDOWS = {
    "mtp": (43.61104, 3.87278, "FR"),
    "den": (48.86977, 2.35266, "FR"),
    "mart": (48.8689, 2.35555, "FR"),
    "ny": (40.73123, -73.9971, "US"),
}


def window(lat, lon, code):
    bbox = f"{lon-.00145:.6f},{lat-.0011:.6f},{lon+.00145:.6f},{lat+.0011:.6f}"
    return (lat, lon, 85, bbox, code)


# Independent checks without any survey, local overrides or photo calibration.
CHECKS = {
    "rio": (-22.9121, -43.2302, 245, "-43.233,-22.9146,-43.2274,-22.9096", "BR"),
    "rom": (44.4672, 26.0780, 85, "26.0761,44.4660,26.0799,44.4684", "RO"),
    "bcn": (41.3911, 2.1806, 85, "2.1789,41.3898,2.1823,41.3924", "ES"),
    "ny": (40.73123, -73.9971, 85, "-73.9987,40.7301,-73.9956,40.7324", "US"),
}


def neighbourhood(cache, site):
    lat, lon, radius, bbox, country = (SITES | CHECKS)[site]
    path = cache / site
    if not path.is_file():
        result = requests.get(
            "https://api.openstreetmap.org/api/0.6/map.json?bbox=" + bbox,
            headers={"User-Agent": "MapgenLandmarks/1.0 (https://github.com/jlfernandezo/map-generator)"},
            timeout=120,
        )
        result.raise_for_status()
        path.write_bytes(result.content)
    items = json.loads(path.read_bytes())["elements"]
    nodes = {e["id"]: {k: e[k] for k in ("lat", "lon")} for e in items if e["type"] == "node"}
    ways = {e["id"]: [nodes[n] for n in e["nodes"]] for e in items if e["type"] == "way"}
    elements = [{"type": "area", "id": 1, "tags": {"ISO3166-1": country}}]
    for e in items:
        t = e.get("tags")
        if not t:
            continue
        if e["type"] == "way":
            e["geometry"] = ways[e["id"]]
        if e["type"] == "relation":
            if t.get("type") != "multipolygon" or any(
                m["ref"] not in ways for m in e["members"] if m["type"] == "way"
            ):
                continue
            for m in e["members"]:
                m["geometry"] = ways.get(m["ref"], [])
        if e["type"] == "node" and not (
            osm._classify(t, True) or extras.detail_kind(t) or t.get("entrance") or t.get("name")
        ):
            continue
        elements.append(e)
    return elements


def generate(site, out, cache, baseline=False, overrides=None):
    lat, lon, radius, bbox, country = (SITES | CHECKS)[site]
    proj = Projection(lat, lon)
    s, w = proj.to_geo(-radius, -radius)
    n, e = proj.to_geo(radius, radius)
    fmt = {k: f"{v:.6f}" for k, v in dict(s=s, w=w, n=n, e=e, lat=lat, lon=lon).items()}
    store = Fetcher(cache / "tiles")
    elements = neighbourhood(cache, site)
    for query in (osm.QUERY, extras.DETAILS_QUERY):
        store._write_cache("overpass:" + query.format(**fmt), json.dumps({"elements": elements}).encode())
    if (
        not baseline
        and find_spec("mapgen.landmark_context")
        and any(e.get("tags", {}).get("location") == "roof" for e in elements)
    ):
        # Warm the exact same public claims cache as the interactive generator before offline replay.
        from mapgen import landmark_context

        for f in extras.fetch_details(store, s, w, n, e, proj):
            if f.kind == "monument" and f.geom.geom_type == "Point" and f.tags.get("location") == "roof":
                landmark_context.depiction(f, proj, store)
    cells = round(radius * 2 / 4)
    step = radius * 2 / cells
    field = terrain.fetch_heightfield(store, proj, -radius, -radius, cells + 1, cells + 1, step, step)
    if field.missing_tiles:
        raise RuntimeError("Incomplete elevation coverage")
    from measure_landmarks import compile_rules

    rules = out / (site + ".rules.json")
    if overrides is not None:
        rules.write_text(json.dumps(overrides))
    elif site in CHECKS:
        rules.write_text("{}")
    elif baseline:
        rules = Path(__file__).with_name("landmark_reference.json")
    else:
        rules.write_text(json.dumps(compile_rules(cache, elements)))
    subprocess.run(
        [
            sys.executable,
            "-m",
            "mapgen",
            "generate",
            str(lat),
            str(lon),
            "-r",
            str(radius),
            "-o",
            str(out / (site + ".glb")),
            "--cache-dir",
            str(cache / "tiles"),
            "--offline",
            "--no-photos",
            "--no-ml-buildings",
            "--no-download-textures",
            "--resolution",
            "1",
            "--traffic",
            "--pedestrians",
            "--visual",
            "high",
            "--rules",
            str(rules),
        ],
        check=True,
    )


if __name__ == "__main__":
    out, cache = map(Path, sys.argv[1:3])
    for path in [out, cache]:
        path.mkdir(parents=True, exist_ok=True)
    reports = next((Path(arg.split("=", 1)[1]) for arg in sys.argv[3:] if arg.startswith("--reports=")), None)
    for site in [arg for arg in sys.argv[3:] if not arg.startswith("--")] or list(SITES):
        assisted = "--assisted" in sys.argv[3:] or "--baseline" in sys.argv[3:]
        overrides = None if assisted else {}
        if site in WINDOWS:
            SITES[site] = window(*WINDOWS[site])
            overrides = json.loads((reports / (site + ".rules.json")).read_text()) if reports else {}
        generate(site, out, cache, "--baseline" in sys.argv[3:], overrides=overrides)
