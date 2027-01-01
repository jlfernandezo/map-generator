"""Run mapgen generate with a frozen map and neutral imagery."""
import io
import json
import sys
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from mapgen import cli, scene
from mapgen.fetch import Fetcher

HERE = Path(__file__).parent
CASES = {"berlin": (52.50900646, 13.37484698), "plaza": (40.75797988, -73.97890196),
         "interchem": (40.756008691,-73.983823725), "salesforce": (40.754662625,-73.984799965),
         "apparel": (40.754211254,-73.987564343),
         "mstreet": (47.60772503, -122.327850997), "columbia": (47.607011061, -122.327135217),
         "cyrene": (47.60644561, -122.339879136), "park": (47.609074377, -122.332032988),
         "arctic": (47.603842316, -122.331938676), "dexter": (47.603478169, -122.332818392),
         "alden": (47.6092461, -122.32705365), "swiss": (45.76291, 4.8584)}


def export(key, folder, extra=(), *, landmarks=False):
    raw = (HERE / (key + ".json")).read_bytes()
    tile = io.BytesIO()
    Image.new("RGB", (256, 256), (172, 170, 169)).save(tile, "JPEG")

    class Local(Fetcher):
        def post_form(self, urls, data, **kwargs):
            return raw if "is_in(" in data["data"] else b'{"elements":[]}'

        def get(self, url, **kwargs):
            return tile.getvalue()

    folder.mkdir(exist_ok=True, parents=True)
    with patch.object(scene, "Fetcher", Local):
        status = cli.main(["generate", *map(str, CASES[key]), "-r", "70", "--flat", "--resolution", "1",
                           "--no-download-textures", "--no-photos", *([] if landmarks else ["--no-landmarks"]), "--no-ml-buildings",
                           "--no-compact", "--no-trees", "--no-graph", "-o", str(folder / (key + ".glb")), *extra])
    if status:
        raise RuntimeError(key)
    return json.loads((folder / (key + ".json")).read_text())


if __name__ == "__main__":
    for name in CASES:
        export(name, Path(sys.argv[1]), sys.argv[2:])
