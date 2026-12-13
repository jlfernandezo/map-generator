"""Genera cada lugar de ``places.json`` y resume lo que salió.

    python tests/world/snapshot.py            # muestra la tabla
    python tests/world/snapshot.py --update   # además guarda ``expected.json`` como nueva referencia

Usa la red (OpenStreetMap, relieve, imagen satelital). No guarda imágenes ni modelos en el repositorio.
"""

from __future__ import annotations

import json
import sys
import tempfile
import time
from pathlib import Path

from mapgen import scene

HERE = Path(__file__).parent
STATS = ("buildings", "buildings_from_ml", "roads", "trees", "furniture", "bridges", "barriers", "triangles")


def summarise(place: dict, cache_dir: str, out_dir: str) -> dict:
    """Los datos de un lugar que la batería vigila."""
    opts = scene.Options(lat=place["lat"], lon=place["lon"], radius=place["radius"], output=str(Path(out_dir) / (place["name"] + ".glb")),
                         cache_dir=cache_dir, photos=False, landmarks=False, visual=place.get("visual"),
                         traffic=place.get("traffic", False), parked_cars=place.get("parked_cars", False), instancing=place.get("instancing", False))  # fmt: skip
    last = None
    for attempt in range(3):  # los servidores públicos fallan de a ratos
        try:
            meta = scene.generate(opts)
            break
        except AssertionError:
            raise
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(15 * (attempt + 1))
    else:
        raise last
    surfaces = meta["ground"].get("surfaces", {})
    row = {
        "country": meta["country"],
        "driving_side": meta["driving_side"],
        "context": meta["context"],
        "relief_m": round(meta["terrain"]["max_y"] - meta["terrain"]["min_y"], 1),
        "file_mb": meta["stats"]["file_mb"],
        "stats": {key: meta["stats"].get(key, 0) for key in STATS},
        "surfaces": {key: round(float(value), 3) for key, value in surfaces.items()},
        "notes": meta.get("notes", []),
    }
    if place.get("mixed_relief"):
        row["mean_y"] = meta["terrain"]["mean_y"]
    if place.get("check_steps"):
        row["slope_buildings"] = meta["stats"]["slope_buildings"]
    if place.get("terminal"):
        row["terminal"] = {k: meta["stats"].get(k, 0) for k in ("ships", "container_stacks", "port_cranes")}
        for k in ("ship_kinds", "yard_gear", "water_m2"):
            row["terminal"][k] = meta["stats"].get(k, {})
    return row


def main() -> None:
    places = json.loads((HERE / "places.json").read_text())
    cache = str(Path(sys.argv[sys.argv.index("--cache") + 1]) if "--cache" in sys.argv else Path(tempfile.gettempdir()) / "mapgen-world-cache")
    result = {}
    with tempfile.TemporaryDirectory() as out:
        for place in places:
            started = time.time()
            try:
                row = summarise(place, cache, out)
            except Exception as exc:  # noqa: BLE001
                print(f"{place['name']:28s} ERROR {exc}")
                continue
            result[place["name"]] = row
            top = sorted(row["surfaces"].items(), key=lambda kv: -kv[1])[:3]
            print(f"{place['name']:28s} {row['country']:2s} {row['driving_side']:5s} {row['context']:5s} relieve {row['relief_m']:6.1f} m  "
                  f"edif {row['stats']['buildings']:4d} calles {row['stats']['roads']:4d} árboles {row['stats']['trees']:5d} puentes {row['stats']['bridges']:2d} "
                  f"cierres {row['stats']['barriers']:3d}  {row['file_mb']:5.1f} MB  {time.time() - started:4.0f} s  "
                  + " ".join(f"{k} {v:.0%}" for k, v in top))  # fmt: skip
            for note in row["notes"]:
                print("    aviso:", note)
    if "--update" in sys.argv:
        if len(result) != len(places):
            raise SystemExit("Referencia sin cambios: faltan lugares")
        (HERE / "expected.json").write_text(json.dumps(result, indent=1, ensure_ascii=False, sort_keys=True) + "\n")
        print("Referencia guardada en", HERE / "expected.json")


if __name__ == "__main__":
    main()
