"""CLI replay with neighbouring blocks and Terrarium elevation. Never modifies the normal mapgen cache."""

import json
import subprocess
import sys
from pathlib import Path

from mapgen.fetch import Fetcher, is_image
from mapgen.geo import Projection
from mapgen.osm import QUERY
from mapgen.photos import PANORAMAX_URL
from mapgen.terrain import fetch_heightfield


def held_out(path, out, cache, proj, data, meta):
    """Compare predictions against independent camera poses. No images are stored in git."""
    import io

    import numpy as np
    import shapely
    from PIL import Image

    from mapgen import fuel_evidence, osm, photos
    from mapgen.fetch import Fetcher, is_image

    fetcher = Fetcher(cache)
    mapped = {r["osm_id"]: r for r in meta["stats"]["fuel_evidence"]}
    buildings = [f for f in osm.parse_osm(data, proj) if f.kind == "building"]
    polys = [f.geom for f in buildings]
    tree = shapely.STRtree(polys)
    used = {r["id"] for r in meta["photos"]}
    for j, feature in enumerate(json.loads(path.read_text())["features"]):
        assert feature["id"] not in used
        attrs = feature["properties"]
        lon, lat = feature["geometry"]["coordinates"]
        x, y = proj.to_local(lat, lon)
        url = feature["assets"]["sd"]["href"]
        photo = photos.Photo(
            "panoramax",
            feature["id"],
            x,
            y,
            attrs["view:azimuth"],
            attrs["pers:interior_orientation"]["field_of_view"],
            url,
        )
        raw = fetcher._read_cache(url, is_image) or fetcher.get(url)
        if j == 0:
            (out / (path.name.split(".")[0] + ".jpg")).write_bytes(raw)
        image = np.asarray(Image.open(io.BytesIO(raw)).convert("RGB"))
        visible = {
            i: fuel_evidence.Strip({"poly": f.geom, "height": 5.5, "min_height": 5.1})
            for i, f in enumerate(buildings)
            if f.osm_id in mapped
        }
        photos.sample_photo(photo, image, polys, [5.5] * len(polys), tree, visible=visible)
        for i, reader in visible.items():
            spans = [v for v in reader.scans.values() if len(v) >= 10]
            measured = fuel_evidence.boundary_pair(np.asarray(max(spans, key=len), dtype=float)) if spans else None
            print(
                photo.id,
                buildings[i].osm_id,
                "independent estimate",
                None if measured is None else [round(float(z), 2) for z in measured[:2]],
                "fit",
                mapped[buildings[i].osm_id].get("edge_fit"),
            )


def export(name, out, cache, reduced=False, mode="all", illustrative=False):
    here = Path(__file__).parent
    path = here / "context" / (name + ".json")
    data = json.loads(path.read_text())
    lat, lon = data["lat"], data["lon"]
    proj = Projection(lat, lon)
    s, w = proj.to_geo(-95, -95)
    n, e = proj.to_geo(95, 95)
    query = QUERY.format(s=f"{s:.6f}", w=f"{w:.6f}", n=f"{n:.6f}", e=f"{e:.6f}", lat=f"{lat:.6f}", lon=f"{lon:.6f}")
    fetcher = Fetcher(cache)
    fetch_heightfield(fetcher, proj, -95, -95, 49, 49, 190 / 48, 190 / 48)
    fetcher._write_cache("overpass:" + query, path.read_bytes())
    rules = Path("examples/forecourts/photo") / path.name
    cmd = [
        sys.executable,
        "-m",
        "mapgen",
        "generate",
        str(lat),
        str(lon),
        "-r",
        "95",
        "--cache-dir",
        cache,
        "--offline",
        "--no-photos",
        "--no-ml-buildings",
        "--no-download-textures",
        "--traffic",
        "--parked-cars",
        "--pedestrians",
        "--ground",
        "tiled",
        "--quiet",
        "-o",
        str(out / (name + ".glb")),
    ]
    catalog = Path("examples/forecourts/photo") / (name + ".geojson")
    if catalog.exists() and mode != "none":
        # The fixture is metadata only. Keep derivatives out of the repository.
        url = PANORAMAX_URL.format(w=w, s=s, e=e, n=n, limit=1000)
        manifest = json.loads(catalog.read_text())
        if mode == "one":
            manifest["features"] = manifest["features"][:1]
        fetcher._write_cache(url, json.dumps(manifest).encode())
        urls = [ft["assets"]["sd"]["href"] for ft in manifest["features"]]
        for href in urls:
            if not fetcher._read_cache(href, is_image):
                fetcher.get(href)
        cmd.remove("--no-photos")
    if illustrative:
        cmd += ["--fuel-mode", "illustrative"]
    if reduced:
        cmd += ["--no-facade-details"]
    if rules.exists():
        cmd += ["--rules", str(rules)]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)
    meta = json.loads((out / (name + ".json")).read_text())
    check = catalog.with_suffix(".check.geojson")
    if catalog.exists():
        evidence = meta["stats"]["fuel_evidence"]
        print(mode, evidence, flush=True)
        if mode != "all":
            assert not any(row["photo_ids"] or row["edge_fit"] for row in evidence)
    if check.exists() and not reduced and mode == "all":
        held_out(check, out, cache, proj, data, meta)
    assert not any("salió plano" in note for note in meta.get("notes", []))
    print(
        name,
        meta["terrain"],
        {k: v for k, v in meta["stats"]["building_details"].items() if k.startswith("fuel_")},
        flush=True,
    )


if __name__ == "__main__":
    root = Path(sys.argv[1])
    root.mkdir(parents=True, exist_ok=True)
    mode = "none" if "--without-images" in sys.argv else "one" if "--single-image" in sys.argv else "all"
    for code in [arg for arg in sys.argv[3:] if not arg.startswith("--")] or ["scl", "lon", "rio", "uk"]:
        export(code, root, sys.argv[2], "--reduced" in sys.argv[3:], mode, "--illustrative" in sys.argv[3:])
