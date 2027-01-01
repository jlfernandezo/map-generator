"""Publish per-object coverage, source credits and matched scale comparisons."""

from pathlib import Path
import csv
import json
import sys

import numpy as np
from PIL import Image
from mapgen.residential_survey import alignment


def report(root, output):
    output.mkdir(parents=True, exist_ok=True)
    with (output / "survey.csv").open("w", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(
            "area osm height_m height_source height_confidence iou facade confidence candidates train control pitch_m openings rail_candidates door_candidates".split()
        )
        for path in sorted(root.glob("*.audit")):
            for key, row in json.loads(path.read_bytes()).items():
                views = row["views"]
                for view in [v for v in views if v["status"] == "fit"] or [{}]:
                    f = view.get("features", {})
                    writer.writerow(
                        [
                            path.stem,
                            key,
                            row["height_m"],
                            row["height_source"],
                            row["height_confidence"],
                            (row.get("external") or {}).get("iou"),
                            row["facade"],
                            row["facade_confidence"],
                            len(views),
                            view.get("agreement"),
                            view.get("control"),
                            f.get("pitch"),
                            *[
                                len(f[k]) if k in f else None
                                for k in (
                                    "openings",
                                    "rail_candidates",
                                    "door_candidates",
                                )
                            ],
                        ]
                    )
    with (output / "survey-credits.csv").open("w", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow("area osm role producer license date source".split())
        for path in sorted(root.glob("*.camera")):
            info = json.loads(path.read_bytes())
            city = path.stem
            for role, credit in zip(
                ["fit", "fit", "control"], info["credits"] + [info["control"]]
            ):
                assert credit["license"] == "etalab-2.0"
                writer.writerow(
                    [
                        city,
                        info["target"],
                        role,
                        credit["producer"],
                        credit["license"],
                        credit["date"],
                        f"https://api.panoramax.xyz/api/collections/{credit['collection']}/items/{credit['id']}",
                    ]
                )
            before, after, control = [
                Image.open(root / f"{city}-{kind}.png").convert("RGB")
                for kind in ("before", "after", "control")
            ]
            print(
                city,
                [
                    alignment(np.asarray(control), np.asarray(im.resize(control.size)))[
                        0
                    ]
                    for im in [before, after]
                ],
            )
            w, h = before.size
            result = Image.new("RGB", (w * 3 + 8, h), "white")
            for i, im in enumerate((before, after, control)):
                result.paste(im.resize((w, h)), ((w + 4) * i, 0))
            result.save(output / f"survey-{city}.jpg", quality=93)


if __name__ == "__main__":
    report(*map(Path, sys.argv[1:]))
