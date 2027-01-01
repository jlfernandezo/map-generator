"""Compile reviewed photo correspondences into local --rules. No image downloads in mapgen."""

import base64
import hashlib
import json
from pathlib import Path
import numpy as np
import requests


def intervals(gray, rect, axis):
    import cv2

    x, y, r, b = rect
    profile = np.median(gray[y:b, x:r], axis=axis).astype("uint8")
    _, mask = cv2.threshold(profile, 0, 255, cv2.THRESH_OTSU | cv2.THRESH_BINARY_INV)
    edges = np.flatnonzero(np.diff(np.r_[0, mask.ravel(), 0].astype(int)))
    return [[int(a), int(b)] for a, b in edges.reshape(-1, 2) if b - a >= 2]


def measure(image, spec):
    import cv2

    frame = cv2.resize(image, tuple(spec["frame"]), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    result = {k: spec[k] for k in ("object", "anchor", "size", "wikidata", "credit", "url", "sha256")}
    result["credit"] += " " + spec["url"]
    if "roof_subject" in spec:
        result["roof_subject"] = spec["roof_subject"]
    if "facade" in spec:
        f = spec["facade"]
        slots = intervals(gray, f["tower_scan"], 1)
        lights = intervals(gray, f["gallery_scan"], 0)
        if len(slots) < 2 or len(lights) < 3:
            raise ValueError("Insufficient contrast for a reliable spacing")
        result.update(
            tower=f["tower"],
            rim=(f["base"] - f["rim"]) / (f["base"] - f["top"]),
            slots=[[(f["base"] - f["tower_scan"][1] - v) / (f["base"] - f["top"]) for v in (b, a)] for a, b in slots],
            spacing=float(np.median(np.diff(np.mean(lights, axis=1)))) / np.ptp(f["width"]),
            opening=float(np.median(np.diff(lights, axis=1))) / np.ptp(f["width"]),
        )
    if "samples" in spec:
        original_gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        tiles = []
        result["panels"] = {}
        for key, points in spec["samples"].items():
            corners = np.float32(points) * np.array([image.shape[1], image.shape[0]]) / spec["frame"]
            homography = cv2.getPerspectiveTransform(
                corners.astype("float32"), np.float32([[0, 0], [511, 0], [511, 255], [0, 255]])
            )
            patch = cv2.warpPerspective(original_gray, homography, (512, 256))
            lo, hi = np.percentile(patch, [3, 96])
            if hi - lo < 8:
                raise ValueError("No visible relief")
            # Retain fine sculpted detail while removing the photograph's exposure and hue.
            patch = np.clip((patch - lo) / (hi - lo) * 133 + 125, 65, 255).astype("uint8")
            result["panels"][key] = len(tiles)
            tiles.append(patch)
        ok, jpg = cv2.imencode(".jpg", np.vstack(tiles), [cv2.IMWRITE_JPEG_QUALITY, 94])
        if not ok:
            raise ValueError("Failed to encode atlas")
        result["atlas"] = base64.b64encode(jpg).decode()
    return result


def compile_rules(cache, elements=None):
    import cv2

    tags = {}
    objects = {f"{e['type']}/{e['id']}": e.get("tags", {}).get("wikidata") for e in elements or []}
    for spec in json.loads(Path(__file__).with_name("landmark_observations.json").read_text()):
        if elements is not None and objects.get(spec["object"]) != spec["wikidata"]:
            continue
        path = cache / spec["sha256"]
        if not path.exists():
            r = requests.get(
                spec["url"],
                headers={"User-Agent": "MapgenLandmarks/1.0 (https://github.com/jlfernandezo/map-generator)"},
                timeout=60,
            )
            r.raise_for_status()
            if hashlib.sha256(r.content).hexdigest() != spec["sha256"]:
                raise ValueError("Changed reference; review calibration before using it")
            path.write_bytes(r.content)
        if hashlib.sha256(path.read_bytes()).hexdigest() != spec["sha256"]:
            raise ValueError("Changed reference; review calibration before using it")
        measured = measure(cv2.imread(str(path)), spec)
        tags[spec["object"]] = {"mapgen:survey": json.dumps(measured), **spec.get("annotations", {})}
        for key in spec.get("wings", []):
            tags[key] = {
                "mapgen:wing": spec["wikidata"],
                "mapgen:pediment": "yes" if key in spec.get("pediments", []) else "no",
            }
        for key in spec.get("covered", []):
            tags[key] = {"covered": "yes"}
    return {"tags": tags}
