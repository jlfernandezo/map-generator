"""Rectificación de frentes reales. Los indicios de huecos no identifican puertas ni ventanas."""
from collections import defaultdict
from io import BytesIO

import numpy as np
from PIL import Image
import shapely

from . import photos


def eligible(front, camera, *, prior=False):
    delta = np.array([camera.x, camera.y]) - front.centre
    distance = np.linalg.norm(delta)
    return 3 <= distance <= 30 and delta @ front.out >= (.56 if prior else np.cos(np.radians(45))) * distance


def exposure(image):
    """Gris medio del anillo inferior de calle, sin cielo, nadir ni extremos radiométricos."""
    h = len(image)
    ring = image[int(h*.55):int(h*.72):8, ::8].reshape(-1, 3).astype(float)
    neutral = ring[(np.ptp(ring, axis=1) <= 24) & (ring.min(axis=1) > 24) & (ring.max(axis=1) < 230)]
    if len(neutral) < len(ring) * .1:
        return 1.
    # Gris lineal 18 %. Corrección parcial y límite de un paso de exposición.
    level = np.median(neutral @ [.30, .59, .11]) / 255
    gain = np.clip(np.sqrt(.18 / level**2.2), .5, 2.)
    return float(gain ** (1 / 2.2))


def _project(front, height, camera, image, obstacles):
    """Muestrear la misma rejilla métrica desde cada posición, sin cruzar otra huella."""
    h, w = image.shape[:2]
    if not eligible(front, camera, prior=True) or camera.fov < 359 or abs(w - 2*h) > 2 or height < 2.45:
        return None
    eye = np.array([camera.x, camera.y])
    offsets = np.linspace(-.41, .41, 31) * front.width
    targets = front.centre + offsets[:, None] * front.axis + .13 * front.out
    delta = targets - eye
    lines = shapely.linestrings(np.stack([np.broadcast_to(eye, targets.shape), targets], axis=1))
    valid = np.ones(len(lines), bool)
    valid[obstacles.query(lines, predicate="intersects")[0]] = False
    angle = np.arctan2(delta[:, 0], delta[:, 1]) - np.radians(camera.heading)
    cols = (((angle / (2*np.pi) + .5) % 1) * w).astype(int) % w
    if valid.mean() < .8 or len(set(cols[valid])) < 18:
        return None
    distance = np.linalg.norm(delta, axis=1)
    z = np.linspace(1.05, min(height - .38, 5.6), 21)
    rows = ((.5 - np.arctan2(z[:, None] - photos.CAMERA_HEIGHT, distance) / np.pi) * h).astype(int)
    rgb = image[rows, cols].astype(float)
    keep = photos._useful(rgb.reshape(-1, 3)).reshape(rows.shape) & valid
    return rgb, keep, valid


def _sample(camera, grid, gain, *, prior=False):
    rgb, keep, valid = grid
    if not prior:
        keep = keep & (rgb.max(axis=2) < 248)
        if min(keep[:, :15].mean(), keep[:, 16:].mean()) < .3:
            return None
    if keep.mean() < .44:
        return None
    luma = rgb @ [.30, .59, .11]
    wall = np.percentile(luma[keep], 70)
    colour = np.median(rgb[keep & (luma >= wall)], axis=0)
    if not prior and np.max(colour * gain) >= 255:
        return None
    shadow = (luma < wall * .64) & (keep | (rgb.max(axis=2) < 45)) & valid
    return dict(id=camera.id, sequence=camera.collection, centre_clear=float(keep[:, 10:21].mean()),
                xy=np.array([camera.x, camera.y]), raw=colour, gain=gain, rgb=colour * gain, dark=shadow, coverage=float(keep.mean()))


def rectify(front, height, camera, image, obstacles, gain=1.):
    grid = _project(front, height, camera, image, obstacles)
    if grid is not None and eligible(front, camera):
        return _sample(camera, grid, gain)


def consensus(views, width, *, prior=False, prior_luma=None):
    report = dict(status="estimated_fallback", usable_views=len(views), support=[], score=0.)
    if len(views) < 2:
        return report
    # Una secuencia estacionaria no proporciona paralaje. Requerir acuerdo por pares.
    groups = []
    for seed in views:
        group = [seed]
        for other in views:
            if all(np.linalg.norm(v["xy"] - other["xy"]) >= 2.5 and
                   np.max(abs(v["rgb"] - other["rgb"])) <= 38 for v in group):
                group.append(other)
        groups.append(group)
    group = max(groups, key=lambda g: (len(g), sum(v["coverage"] for v in g)))
    required = len(views)//2 + 1 if prior else (2*len(views) + 2)//3
    if len(group) < required:
        report["status"] = "inconsistent_fallback"
        return report
    rgb = np.stack([v["rgb"] for v in group])
    quality = np.mean([v["coverage"] for v in group])
    score = len(group)/len(views) * min(1, len(group)/3) * quality * (1 - np.mean(rgb.std(axis=0))/64)
    common = np.mean([v["dark"] for v in group], axis=0) >= .66
    # Clústeres de sombra persistente en planta baja, en metros sobre el eje del frente.
    mask = common[:6].mean(axis=0) >= .66
    edges = np.flatnonzero(np.diff(np.r_[False, mask, False])).reshape(-1, 2)
    pitch = .82 * width / 30
    spans = [[round(((a+b-1)/2-15)*pitch, 2), round((b-a)*pitch, 2)]
             for a, b in edges if a and b < len(mask) and .55 <= (b-a)*pitch <= 2.55]
    colour = np.median(rgb, axis=0)
    report["raw_srgb"] = np.median([v["raw"] for v in group], axis=0).round().astype(int).tolist()
    report["exposure_gains"] = [round(v["gain"], 3) for v in group]
    report["luma_source"] = "street_normalized" if any(v["gain"] != 1. for v in group) else "wall_only"
    if prior and prior_luma is not None and np.ptp(np.stack([v["rgb"] for v in views]) @ [.30, .59, .11]) > 38:
        # Conservar la hipótesis de partida de 7c60439 solo si no se justifica sustituirla.
        colour *= 255 * prior_luma / max(1., colour @ [.30, .59, .11])
        report["luma_source"] = "building_samples_fallback"
    report["sequences"] = sorted({v["sequence"] for v in group if v["sequence"]})
    report.update(status="multi_view_estimate", support=[v["id"] for v in group], score=round(float(score), 3),
                  srgb=np.clip(colour, 0, 255).round().astype(int).tolist(), dark_spans_m=spans)
    return report


def choose(previous, candidate):
    """La continuidad de un recorrido no equivale a una segunda captura independiente."""
    sequences = candidate.get("sequences", [])
    if len(candidate["support"]) < 3:
        reason = "insufficient_positions"
    elif len(sequences) < 2:
        reason = "single_or_unknown_sequence"
    elif not set(candidate["support"]).difference(previous["support"]):
        reason = "no_additional_view"
    else:
        reason = "independent_sequences"
    replace = reason == "independent_sequences"
    chosen = (candidate if replace else previous).copy()
    chosen["decision"] = "updated" if replace else ("prior_retained" if previous["support"] else "fallback")
    chosen["reason"] = reason
    chosen["prior_support"] = previous["support"]
    chosen["candidate_support"] = candidate["support"]
    chosen["candidate_sequences"] = sequences
    chosen["candidate_score"] = candidate["score"]
    if not replace and previous["support"]:
        chosen["status"] = "prior_estimate"
    # Una banda oscura por sí sola no identifica una ventana. Mantener el trazado de partida.
    chosen["layout_spans_m"] = previous.get("dark_spans_m", [])
    return chosen


def collect(fronts, obstacles, cameras, fetcher, *, priors=None):
    """Una descarga por cámara útil, en lotes acotados. No se guardan píxeles en el informe."""
    views = defaultdict(list)
    if not cameras or not fronts:
        return views
    tree = shapely.STRtree([shapely.Point(f.centre) for f, _ in fronts])
    jobs = []
    for cam in cameras:
        if cam.fov < 359 or not cam.panorama_url:
            continue
        nearby = tree.query(shapely.Point(cam.x, cam.y), predicate="dwithin", distance=30)
        targets = [i for i in nearby if eligible(fronts[i][0], cam, prior=priors is not None)]
        if targets:
            jobs.append((cam, targets))
    for start in range(0, len(jobs), 6):
        batch = jobs[start:start+6]
        blobs = fetcher.get_many([cam.panorama_url for cam, _ in batch], skip_errors=True, retries=1)
        for (cam, targets), blob in zip(batch, blobs):
            if not blob:
                continue
            try:
                image = np.asarray(Image.open(BytesIO(blob)).convert("RGB"))
            except OSError:
                continue
            gain = exposure(image)
            for i in targets:
                front, height = fronts[i]
                grid = _project(front, height, cam, image, obstacles)
                if grid is None:
                    continue
                if priors is not None:
                    previous = _sample(cam, grid, 1., prior=True)
                    if previous:
                        priors.setdefault(i, []).append(previous)
                if eligible(front, cam):
                    sample = _sample(cam, grid, gain)
                    if sample:
                        views[i].append(sample)
    return views
