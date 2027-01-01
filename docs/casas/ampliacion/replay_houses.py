"""Replay the four reserved areas from a disposable #41 copy with bridge.patch applied."""
import json
import os
from pathlib import Path
import subprocess
import sys

from replay import SITES, download, run
import validate
from mapgen.geo import Projection

HERE = Path(__file__).resolve().parents[3] / "examples"


def fetch(path, url):
    if not path.exists():
        path.write_bytes(download(url))


def sample(folder, cohort, name, centre, provider):
    root = folder / cohort
    root.mkdir(exist_ok=True, parents=True)
    terrain = None
    lat, lon = centre
    if provider == "gwr":
        key = "2020_2685-1246" if cohort == "ch" else "2019_2683-1247"
        dtm = f"https://data.geo.admin.ch/ch.swisstopo.swissalti3d/swissalti3d_{key}/swissalti3d_{key}_0.5_2056_5728.tif"
        fetch(root / "terrain.tif", dtm)
        terrain = dict(file="terrain.tif", url=dtm, source="Federal Office of Topography swisstopo",
                       license="LicenseRef-swisstopo-OGD", vertical_crs="EPSG:5728")
        fetch(root / "ch5.laz", validate.LAS.replace("2683-1247", key[5:]))
    elif provider == "bag":
        SITES[name] = (lat, lon, SITES[name][2],
                       "https://api.3dbag.nl/collections/pand/items?bbox=83236,447344,83386,447494&limit=100",
                       ".city.json")
        for kind in ("pand", "verblijfsobject"):
            url = (f"https://api.pdok.nl/kadaster/bag/ogc/v2/collections/{kind}/items?"
                   "bbox=4.3408,52.009,4.3452,52.012&f=json&limit=1000")
            fetch(root / (kind + ".json"), url)
        for kind in ("dsm", "dtm"):
            url = ("https://service.pdok.nl/rws/ahn/wcs/v1_0?service=WCS&version=1.0.0&request=GetCoverage"
                   f"&coverage={kind}_05m&crs=EPSG:28992&bbox=83186,447294,83436,447544&width=500&height=500&format=GEOTIFF")
            fetch(root / (kind + ".tif"), url)
    else:
        if name == "munich":
            SITES[name] = (lat, lon, SITES["augsburg"][2], "https://download1.bayernwolke.de/a/lod2/citygml/698_5332.gml", ".gml")
        proj = Projection(lat, lon)
        s, w = proj.to_geo(-140, -140)
        n, e = proj.to_geo(140, 140)
        fetch(root / (name + ".full.json"),
              f"https://api.openstreetmap.org/api/0.6/map.json?bbox={w:.6f},{s:.6f},{e:.6f},{n:.6f}")
    run(root, name, centre=centre, terrain=terrain)
    if provider == "gwr":
        (root / "control.json").write_text(json.dumps(validate.validate(root, compare=True)))
    subprocess.run([sys.executable, HERE / "casas_registro.py", root, name, provider], check=True)
    subprocess.run([sys.executable, "-m", "mapgen", "generate", str(lat), str(lon), "-r", "85", "--cache-dir",
                    root / "city-cache", "--offline", "--no-photos", "--flat", "--no-ml-buildings",
                    "--no-download-textures", "--ground", "tiled", "--quiet", "-o", root / (name + "selected.glb"),
                    "--city-model", root / (name + "-residential-source.json")], check=True)
    with (root / "results.csv").open("w") as out:
        subprocess.run([sys.executable, HERE / "casas_registro_control.py", root, name], check=True, stdout=out)
    if os.environ.get("RENDER"):
        subprocess.run([sys.executable, HERE / "casas_cabina.py", root / name], check=True)
        subprocess.run(["blender", "-b", "-P", HERE / "casas_cabina.py", "--", root / name], check=True)


if __name__ == "__main__":
    for args in [("ch", "zurich", (47.3665, 8.566), "gwr"), ("nl", "delft", (52.0105, 4.343), "bag"),
                 ("mu", "munich", (48.1192, 11.6776), "adv"), ("de", "augsburg", (48.3605, 10.8725), "adv"),
                 ("old", "zurich", (47.3735, 8.5415), "gwr")]:
        sample(Path(sys.argv[1]).resolve(), *args)
