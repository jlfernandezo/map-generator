"""Replay three OSM districts through mapgen generate with real DEM and neutral image fallback."""
import gzip
import io
import sys
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from mapgen import cli, scene
from mapgen.fetch import Fetcher

HERE = Path(__file__).resolve().parent
CENTRES = {"US": (41.88528139, -87.62154848), "GB": (51.50493494, -0.01952394), "CL": (-33.41311094, -70.60373267)}


def export(country, folder, extra, centre=None, radius=154, profile=True):
    raw = gzip.decompress((HERE / (country + ".json.gz")).read_bytes())
    neutral = io.BytesIO()
    Image.new("RGB", (256, 256), (158, 157, 152)).save(neutral, "JPEG")

    class District(Fetcher):
        def post_form(self, urls, data, **kwargs):
            return raw if "is_in(" in data["data"] else b'{"elements":[]}'

        def get(self, url, **kwargs):
            if "/terrarium/" in url:
                return super().get(url, **kwargs)
            return neutral.getvalue()

    folder.mkdir(exist_ok=True, parents=True)
    with patch.object(scene, "Fetcher", District):
        return cli.main(["generate", *map(str, centre or CENTRES[country]), "-r", str(radius), "--resolution", "1.2",
                         "--no-download-textures", "--no-ml-buildings", "--no-photos", "--no-landmarks",
                         "--traffic", "--parked-cars", "--pedestrians", *([] if "--tiles" in extra else ["--no-compact"]),
                         *(["--rules", str(HERE / "rules.json")] if profile else []), "-o", str(folder / (country + ".glb")), *extra])


if __name__ == "__main__":
    for key in CENTRES:
        if export(key, Path(sys.argv[1]), sys.argv[2:]):
            raise SystemExit(1)
