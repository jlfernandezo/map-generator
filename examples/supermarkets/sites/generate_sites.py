"""Populate a dedicated test cache and invoke python -m mapgen generate."""

import base64
import gzip
import json
import os
import subprocess
import sys
from pathlib import Path

from mapgen import osm, terrain
from mapgen.fetch import Fetcher
from mapgen.geo import Projection

root = Path(__file__).parent
out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
cache = out / "cache"
for city, latitude, longitude in [
    ("kreuz", 52.4898153, 13.3748695),
    ("nunoa", -33.45372515, -70.574873),
    ("clapham", 51.46207115, -0.1359266),
    ("brixton", 51.45924, -0.12389),
    ("caluire", 45.792202, 4.8615166),
]:
    if len(sys.argv) > 2 and city not in sys.argv[2:]:
        continue
    proj = Projection(latitude, longitude)
    data = gzip.decompress((root / (city + ".json.gz")).read_bytes())
    # Test-only branch catalog. Keep the project-wide catalog unchanged.
    rules = json.loads(Path(os.environ.get("STORE_RULES", root / "observations.json")).read_text())
    if "--bare" in sys.argv:
        rules = {"tags": {}}
    elements = json.loads(data)["elements"]
    country = next(e["tags"]["ISO3166-1"] for e in elements if e["type"] == "area")
    catalog = []
    for item in json.loads((root / "sources.json").read_text()):
        brand = next(
            (
                e["tags"].get("brand")
                for e in elements
                if e.get("tags", {}).get("brand:wikidata") == item["qid"] and e["type"] == "way"
            ),
            None,
        )
        if brand:
            catalog.append(
                {
                    "qid": item["qid"],
                    "brand": brand,
                    "country": country,
                    "shop": "supermarket",
                    "credit": item["logo_credit"],
                    "png": base64.b64encode((root / (item["qid"] + ".png")).read_bytes()).decode(),
                }
            )
    rules["shop_signs"] = {"catalog": catalog}
    settings = out / (city + ".rules.json")
    settings.write_text(json.dumps(rules))

    class Fixture(Fetcher):
        def post_form(self, urls, form, *, cache_key, data=data, **kw):
            self._write_cache(cache_key, data)
            return data

    osm.fetch_osm(Fixture(cache), *proj.to_geo(-140, -140), *proj.to_geo(140, 140))
    hf = terrain.fetch_heightfield(Fetcher(cache), proj, -140, -140, 71, 71, 4, 4)
    if hf.missing_tiles:
        raise RuntimeError("DEM missing")
    subprocess.run(
        [
            sys.executable,
            "-m",
            "mapgen",
            "generate",
            str(latitude),
            str(longitude),
            "-r",
            "140",
            "--cache-dir",
            str(cache),
            "--rules",
            str(settings),
            "--offline",
            *([] if "--bare" in sys.argv else ["--no-photos"]),
            "--no-ml-buildings",
            "--no-download-textures",
            "--parked-cars",
            "--pedestrians",
            "--traffic",
            "--quiet",
            "-o",
            str(out / (city + ".glb")),
        ],
        check=True,
    )
