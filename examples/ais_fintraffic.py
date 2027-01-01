"""Normaliza descargas oficiales de Digitraffic sin publicar MMSI ni datos personales.

El tercer fichero contiene un MMSI por línea, revisado localmente para excluir
barcos privados, militares y sensibles. No incluir este fichero en las salidas.
"""

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

CREDIT = (
    "Source: Fintraffic / https://www.digitraffic.fi/en/marine-traffic/ais/ — "
    "CC BY 4.0 https://creativecommons.org/licenses/by/4.0/ · Civilian subset, joined "
    "and anonymised, units converted. As is. Not for navigation."
)


def snapshot(positions, vessels, approved):
    metadata = {v["mmsi"]: v for v in vessels if v["mmsi"] in approved and v["shipType"] in (52, 60, 70, 80)}
    reports = []
    tracks = {}
    for feature in positions["features"]:
        p = feature["properties"]
        m = metadata.get(p["mmsi"])
        if not m or feature["geometry"]["type"] != "Point":
            continue
        lon, lat = feature["geometry"]["coordinates"][:2]
        offsets = {key: m["referencePoint" + key] for key in "ABCD"}
        if not all(offsets.values()):
            continue
        instant = datetime.fromtimestamp(p["timestampExternal"] / 1000, timezone.utc)
        if abs(m["timestamp"] - p["timestampExternal"]) > 3600000:
            continue
        draft = m.get("draught")
        reports.append(
            {
                "track": tracks.setdefault(p["mmsi"], f"P{len(tracks) + 1}"),
                "lat": lat,
                "lon": lon,
                "civil": True,
                "sensitive": False,
                "observed_at": instant.isoformat(),
                "antenna_m": offsets,
                "type": m["shipType"],
                "sog_kn": p["sog"],
                "heading_deg": p.get("heading"),
                "length_m": offsets["A"] + offsets["B"],
                "beam_m": offsets["C"] + offsets["D"],
                "draft_m": draft / 10 if draft and 0 < draft < 255 else None,
            }
        )
    return {"schema": "mapgen-ais-1", "attribution": CREDIT, "synthetic": False, "reports": reports}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("locations", "vessels", "approved", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    data = snapshot(
        json.loads(args.locations.read_bytes()),
        json.loads(args.vessels.read_bytes()),
        {int(v) for v in args.approved.read_text().split()},
    )
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(data, out, indent=2, ensure_ascii=False)
        out.write("\n")
