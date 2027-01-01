"""Exporta por la CLI y compara dos revisiones sin cambiar la rama activa."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
CASES = {"val": (-33.04311111, -71.6279, "CL"), "jpn": (35.723643, 139.77024, "JP"),
         "sf": (37.761846, -122.410037, "US"), "nz": (-41.2998932, 174.7707023, "NZ")}


def run(source, output, cache, stage, offline, render):
    output.mkdir(exist_ok=True, parents=True)
    rules = json.loads((HERE / "observaciones.json").read_text(encoding="utf-8"))
    if stage == "antes":
        del rules["overhead_lines"]["observed_only"]  # la versión anterior desconoce esta opción
    for case, (lat, lon, _) in CASES.items():
        name = f"{case}_{stage}"
        profile = output / f"reglas_{name}.json"
        # El control y la cuarta zona no reciben anotaciones por objeto.
        pure = {"overhead_lines": {"enabled": False} if stage == "antes" else {"observed_only": True}}
        inputs = pure if stage == "control" or case == "nz" else rules
        profile.write_text(json.dumps(inputs), encoding="utf-8")
        cmd = [sys.executable, "-m", "mapgen", "generate", str(lat), str(lon), "-r", "76",
               "--cache-dir", str(cache), "--no-download-textures", "--no-photos",
               "--texture-size", "768", "--resolution", "0.5", "--parked-cars", "--traffic",
               "--visual", "high", "--rules", str(profile), "-o", str(output / f"{name}.glb")]
        if offline:
            cmd.append("--offline")
        subprocess.run(cmd, check=True, cwd=source)
        if render:
            shutil.copyfile(HERE / "vistas.gd", output / "vistas.gd")
            if not (output / "project.godot").exists():
                shutil.copyfile(HERE / "proyecto.txt", output / "project.godot")
            subprocess.run(["godot", "--audio-driver", "Dummy", "--path", str(output),
                            "--script", "vistas.gd", "--", name], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("antes", "despues", "control"))
    parser.add_argument("--source", type=Path, required=True, help="Checkout usado para la exportación")
    parser.add_argument("--output", type=Path, required=True, help="Proyecto temporal de captura")
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--render", action="store_true", help="Requiere Godot 4 y pantalla")
    args = parser.parse_args()
    run(args.source.resolve(), args.output.resolve(), args.cache.resolve(), args.stage, args.offline, args.render)
