"""Build a pinned railway sample with the MapGen checkout on PYTHONPATH."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
from unittest.mock import patch

import numpy as np

from mapgen import cli, rails, terrain
from mapgen.fetch import Fetcher

SITES = {
    "port": (-33.0345, -71.6274, 1166205018, "4932/9786",
             "848cbc7359f8c7a5d8897db30bfd0984619280920b97db4bfa1e4b88e8f72279"),
    "val": (-33.0404, -71.60535, 482978771, "4933/9786",
            "a5c41ca434dae4fefa66be0bda6847e3080a4f65f3f764996331bfbaba0f7862"),
    "scl": (-33.4632, -70.6793, 482594426, "4975/9809",
            "59e9fdf604673f8d0589b7e2a3f5ba943ceebd8e39021017a6ad046884cfb37a"),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site", choices=SITES)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True)
    lat, lon, way, tile, checksum = SITES[args.site]
    osm = json.loads(gzip.decompress((Path(__file__).parent / "sites" / f"{args.site}.json.gz").read_bytes()))
    cache = out.parent / "dem"
    url = terrain.TERRARIUM_URL.format(z=14, x=tile.split("/")[0], y=tile.split("/")[1])
    if hashlib.sha256(Fetcher(cache).get(url)).hexdigest() != checksum:
        raise ValueError("Elevation tile changed")
    build = rails.build

    def record(tracks, *params, **kwargs):
        result = build(tracks, *params, **kwargs)
        track = next(t for t in tracks if t.osm_id == way)
        xyz = np.column_stack([track.xy[:, 0], track.rail_top, -track.xy[:, 1]])
        np.savetxt(out / "track.csv", np.column_stack([track.s, xyz]), delimiter=",", fmt="%.6f")
        return result

    with patch("mapgen.scene.fetch_osm", return_value=osm), patch.object(rails, "build", record):
        return cli.main(["generate", str(lat), str(lon), "--radius", "195" if args.site == "port" else "155", "--offline",
                         "--visual", "high", "--traffic", "--instancing", "--no-photos",
                         "--no-ml-buildings", "--no-landmarks", "--no-download-textures",
                         "--texture-size", "256", "--cache-dir", str(cache), "-o", str(out / "map.glb")])


if __name__ == "__main__":
    raise SystemExit(main())
