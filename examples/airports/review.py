"""Ejecutar desde la raíz del checkout que se quiere medir, con PYTHONPATH=."""
import argparse
import gzip
from pathlib import Path
import subprocess
import sys
import tempfile

from mapgen.fetch import Fetcher
from mapgen.geo import Projection
from mapgen.osm import fetch_osm
from mapgen.terrain import fetch_heightfield

SITES = [("SCEL", -33.391, -70.794, 2150), ("EGKA", 50.8355, -.296, 800), ("EETN", 59.4133, 24.8365, 2400)]


class Snapshot(Fetcher):
    """Caché privada de la prueba, nunca escribe en la caché habitual del usuario."""
    def post_form(self, *args, cache_key, **kwargs):
        self._write_cache(cache_key, self.raw)
        return self.raw


def review(folder, terrain, instancing):
    folder.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory() as temp:
        for site, lat, lon, r in SITES:
            p = Projection(lat, lon)
            seed = Snapshot(temp)
            seed.raw = gzip.decompress(Path(__file__).with_name(site + ".json.gz").read_bytes())
            fetch_osm(seed, *p.to_geo(-r, -r), *p.to_geo(r, r))
            if terrain:
                cells = round(2 * r / 20)
                field = fetch_heightfield(seed, p, -r, -r, cells + 1, cells + 1, 20, 20)
                assert not field.missing_tiles
            flags = ["--tiles", "1000"] if terrain else ["--flat"]
            if instancing:
                flags.append("--instancing")
            dest = folder / (site if terrain else site + ".glb")
            subprocess.run([sys.executable, "-m", "mapgen", "generate", str(lat), str(lon), "-r", str(r),
                            "-o", str(dest), "--cache-dir", temp, *flags, "--ground", "satellite",
                            "--chunk-size", "5000", "--offline", "--visual", "high", "--terrain-step", "20",
                            "--resolution", "4", "--no-photos", "--no-ml-buildings", "--no-download-textures",
                            "--no-trees", "--no-clouds", "--no-haze", "--no-front-yards", "--no-furniture",
                            "--no-urban-details"], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--terrain", action="store_true")
    parser.add_argument("--instancing", action="store_true")
    opts = parser.parse_args()
    review(opts.folder, opts.terrain, opts.instancing)
