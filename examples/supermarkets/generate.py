"""Run from repo root with PYTHONPATH=. and a target directory."""

import json
import sys
from pathlib import Path
from unittest.mock import patch

from mapgen import cli, scene

out = Path(sys.argv[1])
out.mkdir(exist_ok=True, parents=True)
for path in sorted(Path(__file__).parent.glob("*.json")):
    data = json.loads(path.read_text())
    ring = data["elements"][0]["geometry"]
    centre = [str((max(p[k] for p in ring) + min(p[k] for p in ring)) / 2) for k in ("lat", "lon")]
    with patch.object(scene, "fetch_osm", return_value=data):
        result = cli.main(
            [
                "generate",
                *centre,
                "--flat",
                "--no-photos",
                "--offline",
                "--no-download-textures",
                "--no-ml-buildings",
                "--no-clouds",
                "--no-haze",
                "--quiet",
                "-r",
                "75",
                "-o",
                str(out / (path.stem + ".glb")),
            ]
        )
        if result:
            raise SystemExit(result)
