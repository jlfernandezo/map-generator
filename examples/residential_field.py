"""Run the same unannotated survey on example WGS84 extents, export best training fits via CLI."""

from pathlib import Path
import sys, json
from unittest.mock import patch
import requests
import numpy as np
from PIL import Image
from mapgen import cli
from mapgen.fetch import Fetcher
from mapgen.geo import Projection
from mapgen.residential_survey import compile_rules, rectify
from residential_sites import extract

areas = {
    "bordeaux": "-0.580,44.832,-0.574,44.836",
    "nantes": "-1.565,47.212,-1.558,47.216",
    "lille": "3.050,50.626,3.056,50.630",
    "grenoble": "5.722,45.184,5.728,45.188",
    "rennes": "-1.685,48.105,-1.679,48.109",
    "lyon": "4.860,45.763,4.866,45.767",
}


def download(url, path):
    if not path.exists():
        response = requests.get(url, timeout=60, allow_redirects=False)
        response.raise_for_status()
        if response.status_code != 200:
            raise ValueError(url)
        path.write_bytes(response.content)
    return path


def fetch(item, path):
    url = item["assets"]["sd"]["href"]
    if not url.startswith(
        "https://panoramax-storage-public-fast.s3.gra.perf.cloud.ovh.net/derivates/"
    ):
        raise OSError(url)
    download(url, path)


def run(root, city, b):
    w, s, e, n = map(float, b.split(","))
    proj = Projection((s + n) / 2, (w + e) / 2)
    raw = json.loads(extract(root / (city + ".xml"), b))
    cat = json.loads(
        download(
            "https://api.panoramax.xyz/api/search?bbox=" + b + "&limit=1000",
            root / (city + ".stac"),
        ).read_bytes()
    )
    geo = json.loads(
        download(
            "https://data.geopf.fr/wfs/ows?SERVICE=WFS&VERSION=2.0.0&REQUEST=GetFeature&TYPENAMES=BDTOPO_V3:batiment&OUTPUTFORMAT=application/json&SRSNAME=CRS:84&BBOX="
            + b
            + ",CRS:84",
            root / (city + ".ign"),
        ).read_bytes()
    )
    rules, audit = compile_rules(raw, proj, geo, cat, root, "hauteur", fetch=fetch)
    for name, data in [("rules", rules), ("audit", audit)]:
        (root / (city + "." + name)).write_text(json.dumps(data))
    fits = [
        (v["agreement"], key, v)
        for key, r in audit.items()
        for v in r["views"]
        if v["status"] == "fit"
    ]
    print(city, len(audit), len(fits), flush=True)
    if not fits:
        return
    _, key, v = max(fits, key=lambda x: x[0])
    spec = rules["buildings"]["volumes"][v["key"]]
    lat, lon = spec["center"]
    normal = np.array(spec["wall_normal"])
    u = np.array([-normal[1], normal[0]])
    a = proj.to_local(lat, lon) - u * spec["width"] / 2
    ident = v["images"][-1]["id"]
    item = next(it for it in cat["features"] if it["id"] == ident)
    x, y = item["geometry"]["coordinates"][:2]
    cam = (proj.to_local(y, x), item["properties"]["view:azimuth"])
    with Image.open(root / (ident + ".jpg")) as im:
        crop = rectify(
            np.asarray(im.convert("RGB")),
            (a, u, normal, spec["width"], spec["height"]),
            cam,
        )
        Image.fromarray(crop[:-44]).save(root / (city + "-control.png"))
    (root / (city + ".camera")).write_text(
        json.dumps(
            {k: spec[k] for k in ("wall_normal", "width", "height", "credits")}
            | {"control": v["images"][-1], "target": key}
        )
    )
    data = json.dumps(
        dict(
            elements=[el for el in raw["elements"] if f"{el['type']}/{el['id']}" == key]
        )
    ).encode()

    def query(self, urls, form, **kw):
        return data if "is_in(" in form["data"] else b'{"elements":[]}'

    for label in ("before", "after"):
        tags = rules["tags"][key].copy()
        if label == "before":
            tags.pop("mapgen:residential_views")
        path = root / (city + "-" + label + ".rules.json")
        path.write_text(
            json.dumps(dict(tags={key: tags}, buildings=rules["buildings"]))
        )
        with patch.object(Fetcher, "post_form", query):
            if cli.main(
                [
                    "generate",
                    str(lat),
                    str(lon),
                    "-r",
                    "55",
                    "--flat",
                    "--resolution",
                    "1",
                    "--texture-size",
                    "512",
                    "--no-landmarks",
                    "--no-photos",
                    "--no-ml-buildings",
                    "--offline",
                    "--no-download-textures",
                    "--no-clouds",
                    "--no-haze",
                    "--no-trees",
                    "--no-urban-details",
                    "--no-roads",
                    "--quiet",
                    "--rules",
                    str(path),
                    "-o",
                    str(root / (city + "-" + label + ".glb")),
                ]
            ):
                raise RuntimeError(city)


if __name__ == "__main__":
    root = Path(sys.argv[1])
    root.mkdir(exist_ok=True, parents=True)
    for city in sys.argv[2:] or areas:
        run(root, city, areas[city])
