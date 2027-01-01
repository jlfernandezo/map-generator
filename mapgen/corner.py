"""Two visible walls of an oblique, repetitive facade. Review only."""

import io

import numpy as np
from PIL import Image, ImageOps

from . import gltf


def roof(obs):
    """Find two straight descending roof edges meeting near the top."""
    mask = obs["mask"]
    y, h = obs["top"], obs["height"]
    region = mask[y + int(0.35 * h) : y + int(0.68 * h)]
    edges = [np.median(region.argmax(1)), 319 - np.median(region[:, ::-1].argmax(1))]
    centre = np.median(np.nonzero(mask[y : y + 4])[1])
    lines = []
    for edge in edges:
        if abs(edge - centre) < max(24, 0.2 * obs["span"]):
            return None
        xs = np.linspace(centre, edge, 150)[10:-15]
        ys = mask[:, xs.astype(int)].argmax(0)
        slope, offset = np.polyfit(xs, ys, 1)
        if (
            slope * (edge - centre) < 0.095 * h
            or slope * (edge - centre) > 0.39 * h
            or abs(slope * centre + offset - y) > 0.03 * h
            or np.std(ys - slope * xs) > 0.012 * h
        ):
            return None
        lines.append((edge, slope, slope * centre + offset))
    return centre, lines


def scan(gray, top, height, centre, line):
    """Search a pencil of scanlines for coherent slab contrast."""
    import cv2

    edge, slope, peak = line
    xs = np.linspace(centre, edge, 150)
    ys = np.arange(top, top + height, 0.25)[:, None]
    xmap = np.broadcast_to(xs * 4, (len(ys), len(xs))).astype("f")
    best = 0
    result = None
    for horizon in top + height * np.arange(0.75, 1.65, 0.01):
        v = ys + (xs - centre) * slope * (horizon - ys) / (horizon - peak)
        values = cv2.remap(gray, xmap, (4 * v).astype("f"), cv2.INTER_LINEAR).mean(1)
        score = np.std(values[int(height * 0.6) : int(height * 2.95)])
        if score > best:
            result = (values, horizon)
            best = score
    return result if best >= 8 else None


def intervals(curves, h):
    """Fit a 1-D projective image of equally spaced horizontal bands."""
    import cv2

    f = cv2.GaussianBlur(np.mean(curves, axis=0)[:, None], (1, 13), 2).ravel()
    p = np.where(
        (f > np.roll(f, 1)) & (f >= np.roll(f, -1)) & (f > np.median(f) + 0.5 * f.std())
    )[0]
    peaks = []
    for k in p[np.argsort(-f[p])]:
        if all(abs(k - i) > h * 0.127 for i in peaks):
            peaks.append(k)
    stops = np.r_[0, np.sort([p for p in peaks if p > h * 0.09])] / 4
    if len(stops) < 8 or stops[-1] < 0.68 * h:
        return None
    # y(t) = a*t/(1+b*t), hence relative camera distance 1+b*t.
    t = np.linspace(0, 1, len(stops))
    a, b = np.linalg.lstsq(np.column_stack([t, -stops * t]), stops, rcond=None)[0]
    if abs(b) > 0.45:
        return None
    residual = np.max(abs(a * t / (1 + b * t) - stops)) / np.median(np.diff(stops))
    if residual > 0.25:
        return None
    return stops, 1 + b, residual


def fit(image, obs):
    import cv2

    found = roof(obs)
    if not found:
        return None
    centre, lines = found
    gray = cv2.resize(
        np.asarray(image.convert("L")), (1280, 1280), interpolation=cv2.INTER_AREA
    )
    top, h = obs["top"], obs["height"]
    scans = [scan(gray, top, h, centre, line) for line in lines]
    if None in scans or abs(scans[0][1] - scans[1][1]) > 0.17 * h:
        return None
    bands = intervals([s[0] for s in scans], h)
    if not bands:
        return None
    stops, ratio, error = bands
    # Only nearly vertical boundaries. With large lateral drift a single
    # distance correction cannot distinguish camera tilt from taper.
    region = obs["mask"][top + int(0.4 * h) : top + int(0.73 * h)]
    for x in (region.argmax(1), region[:, ::-1].argmax(1)):
        if np.ptp(np.percentile(x, [10, 90])) > 0.065 * obs["span"]:
            return None
    quads = []
    for (edge, slope, peak), (_, horizon) in zip(lines, scans):
        ys = np.array([top, top + stops[-1]])
        outside = ys + (edge - centre) * slope * (horizon - ys) / (horizon - peak)
        points = np.array(
            [[edge, outside[0]], [centre, ys[0]], [centre, ys[1]], [edge, outside[1]]]
        )
        if edge > centre:
            points = points[[1, 0, 3, 2]]
        quads.append((points * np.array(image.size) / 320).round(2).tolist())
    return {
        "quads_px": quads,
        "intervals": len(stops) - 1,
        "base_to_roof": round(float(ratio), 3),
        "max_error_in_intervals": round(float(error), 3),
        "scope": "visible walls only",
    }


def repeats(tile):
    """Report a frequency, not an integer bay count. Corners may clip bays."""
    gray = tile.mean(axis=2)
    window = np.hanning(gray.shape[1])
    spectrum = np.abs(
        np.fft.rfft((gray - gray.mean(axis=1, keepdims=True)) * window, n=2048, axis=1)
    )
    power = np.median(spectrum, axis=0)[16:161]
    peak = power.argmax()
    if power[peak] < max(250, 5 * np.median(power)):
        return None
    return float((peak + 16) / 4)


def export(path, obs, folder):
    """Independent preview of the observed upper block, never a map rule."""
    if not roof(obs):
        return None
    import cv2

    with Image.open(path) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")
    fit_result = fit(image, obs)
    if not fit_result:
        return None
    tiles = []
    quads = np.array(fit_result["quads_px"])
    rgb = np.asarray(image)
    for quad in quads:
        transform = cv2.getPerspectiveTransform(
            quad.astype("f"), np.float32([[0, 0], [511, 0], [511, 767], [0, 767]])
        )
        tiles.append(cv2.warpPerspective(rgb, transform, (512, 768)))
    frequencies = [repeats(tile) for tile in tiles]
    if None in frequencies:
        return None
    fit_result["horizontal_cycles"] = frequencies
    atlas = Image.fromarray(np.hstack(tiles))
    atlas.save(folder / "walls.png")
    buf = io.BytesIO()
    atlas.save(buf, "PNG")
    # Scale-free square-plan hypothesis, two visible faces only.
    span = np.linalg.norm(quads[:, 1, 0] - quads[:, 0, 0])
    half = 0.5 * span / (quads[0, 2, 1] - quads[0, 1, 1])
    mesh = gltf.MeshBuilder()

    def ring(r, z):
        return np.array([[-r, -r, z], [r, -r, z], [r, r, z]])

    # Interpolate UVs in short strips to limit diagonal stretching on a taper.
    count = fit_result["intervals"]

    def section(v):
        return ring(half * (1 + v * (fit_result["base_to_roof"] - 1)), 1 - v)

    for k in range(count):
        v, t = (k + 1) / count, k / count
        low, high = section(v), section(t)
        for j in range(2):
            points = np.array([low[j], low[j + 1], high[j + 1], high[j]])
            n = np.cross(points[1] - points[0], points[2] - points[0])
            l, r = (j + 0.002) / 2, (j + 0.998) / 2
            mesh.add(
                points,
                n / np.linalg.norm(n),
                [0, 1, 2, 0, 2, 3],
                [(l, v), (r, v), (r, t), (l, t)],
            )
    fit_result["triangles"] = mesh.triangle_count
    mat = gltf.Material("Walls", image=buf.getvalue(), image_mime="image/png")
    gltf.write_glb(
        str(folder / "walls.glb"),
        [gltf.Node("VisibleWalls", [(mesh, 0)])],
        [mat],
        compact=False,
    )
    from .elevation_review import render

    scale = min(0.9, 0.9 / (2 * half * max(1, fit_result["base_to_roof"]) * np.sqrt(2)))
    frame = {"centre": 160, "height": 320 * scale, "top": 160 * (1 - scale)}
    view, _, _ = render(folder / "walls.glb", frame, (800, 800), azimuth=45)
    view.save(folder / "corner.png")
    return fit_result
