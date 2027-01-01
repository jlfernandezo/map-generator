import json
import resource
import subprocess
import sys
from pathlib import Path

s, r, version = sys.argv[1:]
name = s + version
cmd = [
    "mapgen",
    "generate",
    *Path(s + ".pos").read_text().split(),
    "--radius",
    r,
    "--offline",
    "--cache-dir",
    s + "-cache",
    "--no-download-textures",
    "--date",
    "2025-07-01",
    "-o",
    name + ".glb",
]
if s not in ["cl", "li"]:
    cmd += ["--agriculture", s + ".json"]
if s == "li":
    cmd += ["--flat"]
subprocess.run(cmd, check=True)
u = resource.getrusage(resource.RUSAGE_CHILDREN)
stats = json.loads(Path(name + ".json").read_text())["stats"]
Path(name + ".metrics").write_text(
    json.dumps(
        {
            "cpu": round(u.ru_utime + u.ru_stime, 2),
            "rss": u.ru_maxrss,
            "tri": stats["triangles"],
            "mb": stats["file_mb"],
            "fields": stats.get("agriculture", []),
        },
        indent=2,
    )
)
