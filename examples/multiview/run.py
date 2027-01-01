"""One-shot blind transfer benchmark for public SD panoramas. Install mapgen[fusion]."""
import argparse
import hashlib
import json
import time
from pathlib import Path

import cv2
import numpy as np
import shapely

from mapgen import photo_multiview as mv, photos
from mapgen.fetch import Fetcher, is_image
from mapgen.geo import Projection

ROOT = Path(__file__).parent


def features(frame, blob):
    image = cv2.imdecode(np.frombuffer(blob, np.uint8), cv2.IMREAD_GRAYSCALE)
    h, w = image.shape
    if frame.fov != 360 or frame.reject(w, h):
        raise ValueError("Expected a calibrated spherical asset")
    mask = np.zeros_like(image)
    mask[h//4:3*h//4] = 255
    keys, descriptors = cv2.SIFT_create().detectAndCompute(image, mask)
    uv = np.array([key.pt for key in keys]).reshape(-1, 2)
    return descriptors, mv.bearings(uv, w, h, frame.heading), uv[:, 0]


def mutual(first, second):
    if first is None or second is None or min(len(first), len(second)) < 2:
        return {}

    def match(a, b):
        pairs = cv2.BFMatcher().knnMatch(a, b, k=2)
        return {p.queryIdx: p.trainIdx for p, q in pairs if p.distance < .75 * q.distance}

    reverse = match(second, first)
    return {i: j for i, j in match(first, second).items() if reverse.get(j) == i}


def centre(frame):
    return np.array([frame.x, frame.y, frame.height])


def transfer(points, valid, observer, rays):
    predicted = mv._unit(points - observer)
    error = np.arccos(np.clip(np.sum(predicted * rays, axis=1), -1, 1)) * mv.PX
    error[~valid] = np.pi * mv.PX
    return round(float(np.median(error)), 3) if len(error) else None


def map_control(raw, adjusted, valid, polygons):
    # Use the same held-out points. Missing or changed associations cannot count as gains.
    before = {i: (j, abs(d)) for i, j, _, d in mv.map_matches(raw, polygons) if valid[i]}
    after = {i: (j, abs(d)) for i, j, _, d in mv.map_matches(adjusted, polygons) if valid[i]}
    common = before.keys() & after.keys()
    return dict(before=len(before), after=len(after), common=len(common), lost=len(before.keys() - common),
                changed=sum(before[i][0] != after[i][0] for i in common),
                median_m=[round(float(np.median([data[i][1] for i in common])), 3)
                          for data in (before, after)] if common else None)


def run(path, cache):
    data = json.loads(path.with_suffix(".json").read_text())
    polygons = [shapely.Polygon(b["rings"][0], b["rings"][1:]) for b in data["buildings"]]
    projection = Projection(data["lat"], data["lon"])
    a, c, b = [photos._panoramax(f, projection) for f in json.loads(path.read_text())["features"]]
    if len({a.id, b.id, c.id}) != 3 or not all(f.license for f in (a, b, c)):
        raise ValueError("Three distinct, licensed images required")
    fetch = Fetcher(cache)
    blobs = fetch.get_many([f.image_url for f in (a, b, c)], check=is_image)
    started = time.perf_counter()
    da, ra, u = features(a, blobs[0])
    db, rb, _ = features(b, blobs[1])
    ab = mutual(da, db)
    train = [(i, j) for i, j in ab.items() if int(u[i] // 64) % 4 != 0]
    ia, ib = np.array(train, dtype=int).reshape(-1, 2).T
    baseline = centre(b) - centre(a)
    sigma = np.hypot(a.accuracy_m or 4, b.accuracy_m or 4)
    solution, report = mv.solve_pair(ra[ia], rb[ib], baseline, sigma)
    report.update(pair_matches=len(ab), baseline_prior_m=baseline.tolist(), horizontal_sigma_m=float(sigma))
    shift = None
    if solution is not None:
        rotation, translation, landmarks = solution
        shift, report["map"] = mv.align_map(landmarks + centre(a), polygons)

    # Only now detect features in C. No optimisation, inlier filtering or retries on C.
    dc, rc, _ = features(c, blobs[2])
    ac, bc = mutual(da, dc), mutual(db, dc)
    cycles = [(i, j, ac[i]) for i, j in ab.items()
              if int(u[i] // 64) % 4 == 0 and i in ac and ac[i] == bc.get(j)]
    i, j, k = np.array(cycles, dtype=int).reshape(-1, 3).T
    raw, ok = mv.triangulate(ra[i], rb[j], baseline)
    raw += centre(a)
    report.update(cycles=len(i), valid_before=int(ok.sum()), nominal_px=transfer(raw, ok, centre(c), rc[k]))
    # Post-mortem only. Do not pass rejected hypotheses into the map fit or the generator.
    if solution is None and "rotation_enu_deg" in report:
        from scipy.spatial.transform import Rotation

        rejected = Rotation.from_euler("xyz", report["rotation_enu_deg"], degrees=True)
        trial, eligible = mv.triangulate(ra[i], rejected.apply(rb[j]), np.asarray(report["baseline_m"]))
        report["rejected_diagnostic"] = dict(
            trial_px=transfer(trial + centre(a), eligible, centre(c), rc[k]),
            valid=int(eligible.sum()),
            nominal_parallax_below_3_deg=int((np.sum(ra[i] * rb[j], axis=1) > np.cos(np.radians(3))).sum()),
            cycle_sectors=len(set((u[i] // 256).astype(int))),
            unique_image_locations=len(np.unique(np.round(ra[i], 5), axis=0)))
    if solution is not None:
        adjusted, good = mv.triangulate(ra[i], rotation.apply(rb[j]), translation)
        adjusted += centre(a)
        if shift is not None:
            adjusted += shift
        report.update(valid_after=int(good.sum()), trial_px=transfer(adjusted, good, centre(c), rc[k]),
                      map_control=map_control(raw, adjusted, ok & good, polygons))
        report["transfer_pass"] = (len(i) >= 12 and report["trial_px"] <= 5 and
                                   report["trial_px"] <= .8 * report["nominal_px"])
    report.update(bytes=sum(map(len, blobs)), sha256_acb=[hashlib.sha256(blobs[t]).hexdigest() for t in (0, 2, 1)],
                  geometry="abstain: no independent face certification")
    print(path.stem, fetch.stats, round(time.perf_counter() - started, 3), "s excluding fetch")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    cv2.setNumThreads(1)
    result = {p.stem: run(p, args.cache) for p in sorted(ROOT.glob("*.geojson"))}
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
