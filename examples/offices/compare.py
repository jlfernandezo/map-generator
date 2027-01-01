"""Reproduce the office comparison via the CLI, replacing only network input."""
import json
import sys
from pathlib import Path
from unittest.mock import patch

from mapgen import cli, scene
from tests.test_mapgen import FakeFetcher

HERE = Path(__file__).resolve().parent


def export(way, path, rules, options=("--no-compact",)):
    class Local(FakeFetcher):
        def post_form(self, *args, **kwargs):
            return json.dumps({"elements": [way]}).encode()

    points = way["geometry"][:-1]
    centre = [str((min(p[k] for p in points) + max(p[k] for p in points)) / 2) for k in ("lat", "lon")]
    with patch.object(scene, "Fetcher", Local):
        return cli.main(["generate", *centre, "-r", "75", "--resolution", "2", "--flat",
                         "--no-download-textures", "--no-ml-buildings", "--no-photos", "--no-landmarks",
                         "--no-trees", "--no-roads", *options, "--offline",
                         "--rules", str(rules), "-o", str(path)])


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    folder.mkdir(exist_ok=True, parents=True)
    options = sys.argv[2:] or ["--no-compact"]
    for source in sorted(HERE.glob("[0-9]*.json")):
        if export(json.loads(source.read_text()), folder / (source.stem + ".glb"), HERE / "rules.json", options):
            raise SystemExit(1)
