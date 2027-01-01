"""Reuse #47's fixed Forward+ protocol on CLI districts exported by landmark_districts."""

import argparse
import os
from pathlib import Path
import sys
import time

import numpy as np

from mapgen.geo import Projection

sys.path.insert(0, str(Path(__file__).resolve().parent / "qa"))
import run


def plan(model, reports):
    # Positions are fixture cameras, in Godot metres relative to the CLI origin.
    site = model.stem
    if site == "cl":
        pairs = [([-13, 2.7, 242], [-17, 14, 125]), ([-17, 3, 178], [-17, 15, 136]), ([196, 190, 120], [0, 10, 0])]
    elif site == "rio":
        pairs = [([-99, 4.7, -203], [-48, 15, -99]), ([-76, 4.7, -158], [-48, 14, -99]), ([190, 225, -160], [0, 10, 0])]
    elif site == "ber":
        pairs = [([76, 2.7, -10], [0, 10, 0]), ([32, 2.7, -5], [0, 12, 0])]
    else:
        origin = run.read(model.with_suffix(".json"))["origin"]
        info = next(v for v in run.read(reports / (site + "-report.json")).values() if "normal" in v)
        x, y = Projection(origin["lat"], origin["lon"]).to_local(*info["anchor"])
        c = np.array([x, 0.0, -y])
        a, b = info["normal"]
        n = np.array([a, 0.0, -b])
        w, d = info["size"]
        h = info["height"]
        pairs = [
            (c + n * max(w, h) * 1.48 + [0, 2.7, 0], c + [0, h * 0.42, 0]),
            (c + n * (d / 2 + h * 0.56) + [0, 3, 0], c + [0, h * 0.51, 0]),
            (c + (n + [b, 0, a]) * w + [0, h * 1.9, 0], c + [0, h * 0.45, 0]),
        ]
    views = [dict(id=k, eye=list(p), target=list(t)) for k, (p, t) in zip(("cab", "close", "roof"), pairs)]
    return dict(
        seed=1,
        sun=[-50, 30, 0],
        grounded={},
        textures=[],
        views=views,
        probes=[dict(id=v["id"], mesh="*", **{"from": v["eye"], "to": v["target"]}) for v in views],
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan-only", action="store_true")
    parser.add_argument("reports", type=Path)
    parser.add_argument("models", type=Path, nargs="+")
    args = parser.parse_args()
    for model in args.models:
        out = model.resolve().with_suffix(".qa")
        out.mkdir(exist_ok=True)
        if args.plan_only:
            run.save(out / "plan.json", plan(model, args.reports))
            continue
        start = time.monotonic()
        state = run.inspect(os.environ["GODOT"], model.resolve(), out, plan(model, args.reports), "render")
        print(model, state["frames"], time.monotonic() - start, flush=True)
