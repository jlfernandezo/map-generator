"""Offline multi-photo fitting. Outputs are review models, never automatic map overrides."""

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps
from shapely.geometry import box

from . import gltf, recognize, volumes


def project(points, camera):
    """Z-up pinhole. Camera position is constrained to a street-level orbit."""
    az, el, dist, f, cx, cy, eye = camera
    x, y, z = np.asarray(points).T
    hor = np.cos(az) * x + np.sin(az) * y
    d = dist - np.sin(az) * x + np.cos(az) * y
    z = z - eye
    depth = np.cos(el) * d + np.sin(el) * z
    return np.column_stack(
        (
            cx + f * hor / depth,
            cy + f * (np.sin(el) * d - np.cos(el) * z) / depth,
            depth,
        )
    )


def corners(w, z):
    return np.array([[-w, -w, z], [w, -w, z], [w, w, z]])


def observations(path, corner):
    """Find long diagonal segments below the first visible slab."""
    import cv2

    with Image.open(path) as source:
        image = ImageOps.exif_transpose(source).convert("L")
    q = np.array(corner["quads_px"]) * 800 / image.width
    xy = np.vstack([q[0, 0], q[0, 1], q[1, 1], q[0, 3], q[0, 2], q[1, 2]])
    x, y = q[0, 3, 0], q[0, 2, 1]
    scale = 800 / (q[1, 2, 0] - x)
    factor = scale * 800 / image.width
    g = cv2.warpAffine(
        np.asarray(image),
        np.array([[factor, 0, -scale * x], [0, factor, -scale * y]]),
        (800, 230),
        borderMode=cv2.BORDER_REPLICATE,
    )
    lines = cv2.createLineSegmentDetector().detect(g)[0]
    if lines is None:
        return xy, np.empty((0, 2, 2))
    lines = lines.reshape(-1, 2, 2)
    lines[lines[:, 0, 1] > lines[:, 1, 1]] = lines[
        lines[:, 0, 1] > lines[:, 1, 1], ::-1
    ]
    dx, dy = (lines[:, 1] - lines[:, 0]).T
    take = (
        (dy > 65)
        & (abs(dx) > 0.2 * dy)
        & (abs(dx) < 1.85 * dy)
        & (lines[:, 0, 1] < 90)
        & (lines[:, 1, 1] > 110)
    )
    return xy, lines[take] / scale + [x, y]


def camera_fit(xy, points, height, width):
    from scipy.optimize import least_squares

    eye = 1.7

    def err(p):
        return (project(points, [*p, eye])[:, :2] - xy).ravel()

    minimum = max(0.48 * height, 0.76 * width)
    result = least_squares(
        err,
        [0.8, 0.35, max(1.2 * height, 1.2 * width), 900, 400, 600],
        bounds=(
            [0.1, -0.1, minimum, 200, 50, -200],
            [1.47, 1, 6 * max(width, height), 5000, 750, 1800],
        ),
    )
    return [*result.x, eye], float(np.sqrt(np.mean(result.fun**2)))


def support_fit(views, base, width, bays, recess):
    """Share the support geometry across cameras, with unknown line assignments."""
    from scipy.optimize import least_squares

    active = [(camera, lines) for camera, lines in views if len(lines) >= 5]
    if len(active) < 2:
        raise recognize.Unresolved("Insufficient repeated diagonals")
    # Match the fan topology and attachment fractions in volumes.build.
    u = np.arange(1, bays) / bays

    def endpoints(w, t, z):
        x = (t - 0.5) * w
        y = np.full_like(x, (recess - w) / 2)
        return np.column_stack([np.r_[x, -y], np.r_[y, x], np.full(2 * len(t), z)])

    upper = endpoints(width, u, base)

    def residual(p):
        core, stem = p
        lower = endpoints(core, np.where(u <= 0.5, 0.12, 0.88), stem)
        errors = []
        for camera, lines in active:
            ends = project(lower, camera)[:, :2]
            span = project(upper, camera)[:, :2] - ends
            offset = lines[:, :, None, :] - ends
            t = (offset * span).sum(-1) / np.maximum((span * span).sum(-1), 1e-8)
            delta = offset - np.clip(t, 0, 1)[..., None] * span
            errors.extend(np.sqrt((delta**2).sum((1, 3)).min(1) / 2))
        return np.asarray(errors)

    fits = [
        least_squares(
            residual,
            [max(width * s, 3, 2 * recess), base * 0.33],
            bounds=([max(3, 2 * recess, width * 0.2), 0], [width * 0.85, base * 0.75]),
            loss="soft_l1",
            f_scale=3,
        )
        for s in (0.33, 0.52, 0.72)
    ]
    best = min(fits, key=lambda fit: fit.cost)
    inliers = int(np.sum(best.fun < 6))
    if inliers < 10 or np.median(best.fun) > 7:
        raise recognize.Unresolved("No consistent support fit")
    return best.x, {
        "segments": len(best.fun),
        "within_6px": inliers,
        "median_px": float(np.median(best.fun)),
    }


def tower(entries, folder, height, width, recess):
    if not (height > 0 and width > 0 and 0 < recess < width / 4):
        raise recognize.Unresolved("Provide scale and a measured window recess")
    levels = [v["intervals"] for _, v in entries]
    if len(set(levels)) != 1:
        raise recognize.Unresolved("Disagreeing slab counts")
    ratios = [v["base_to_roof"] for _, v in entries]
    ratio = float(np.median(ratios))
    bays = int(np.ceil(np.median([v["horizontal_cycles"] for _, v in entries])))
    if not 0.5 < ratio <= 1 or np.ptp(ratios) > 0.18 or not 4 <= bays <= 64:
        raise recognize.Unresolved("Inconsistent taper or grid")
    if (
        width * ratio * 0.85 <= max(3, 2 * recess)
        or recess >= 0.84 * width * ratio / bays
        or not np.isfinite([width, height, recess]).all()
    ):
        raise recognize.Unresolved("Incompatible scale and window recess")
    captures = [observations(path, v) for path, v in entries]
    if sum(len(lines) >= 5 for _, lines in captures) < 2:
        raise recognize.Unresolved("Supports not observed across views")
    # Joint one-dimensional search over the first slab's elevation. The
    # nuisance camera parameters are re-fitted for every proposed elevation.
    from scipy.optimize import minimize_scalar

    def solve(base):
        points = np.vstack(
            [corners(width / 2, height), corners(width * ratio / 2, base)]
        )
        return [camera_fit(xy, points, height, width) for xy, _ in captures]

    def score(base):
        return np.mean([e**2 for _, e in solve(base)])

    base = minimize_scalar(
        score,
        bounds=(height * 0.05, height * 0.35),
        method="bounded",
        options={"xatol": 0.02},
    ).x
    cameras = solve(base)
    if max(e for _, e in cameras) > 10:
        raise recognize.Unresolved("Camera residual too large")
    if np.ptp([cam[0] for cam, _ in cameras]) < np.deg2rad(4):
        raise recognize.Unresolved("Camera angles too similar")
    views = [(cam, lines) for (cam, _), (_, lines) in zip(cameras, captures)]
    (core, stem), support = support_fit(views, base, width * ratio, bays, recess)
    # Aggregate photometric samples. Member thicknesses are proportional priors.
    samples = []
    for path, _ in entries:
        with Image.open(folder / path.stem / "walls.png") as atlas:
            pixels = np.asarray(atlas, dtype=float) / 255
        samples.append(np.percentile(pixels, [30, 85], axis=(0, 1)))
    glass, stone = np.median(samples, axis=0) ** 2.2
    spec = {
        "bays": [bays, bays],
        "recess": recess,
        "stem": stem,
        "transfer": base - stem,
        "core": [core, core],
        "sections": [{"size": [ratio, ratio]}, {"size": [1, 1], "floors": levels[0]}],
        "slab": (height - base) / levels[0] * 0.11,
        "column": width * ratio / bays * 0.16,
    }
    half = width / 2
    solid, glazing = volumes.build(
        box(-half, -half, half, half), 0, height, spec, palette=(stone, glass)
    )
    mats = [
        gltf.Material("Frame"),
        gltf.Material("RecessedGlass", roughness=0.23, metallic=0.18),
    ]
    gltf.write_glb(
        str(folder / "model.glb"),
        [gltf.Node("Tower", [(solid, 0), (glazing, 1)])],
        mats,
    )
    return {
        "mode": "regular_grid",
        "spec": spec,
        "support_fit": support,
        "width": width,
        "height": height,
        "cameras": {
            path.name: {"parameters": cam, "rmse_px": err}
            for (path, _), (cam, err) in zip(entries, cameras)
        },
        "assumptions": [
            "square plan",
            "same grid on unseen sides",
            "symmetric fan on each side",
            "estimated frame thickness",
            "input scale and glass recess",
            "street camera height 1.7 m",
        ],
    }


def consensus(profiles):
    """Combine normalized widths; reject inconsistent views and clipped tails."""
    values = np.asarray(profiles)
    if len(values) < 2:
        raise recognize.Unresolved("Need two independent observations")
    median = np.median(values, axis=0)
    keep = np.mean(abs(values - median), axis=1) < 0.17
    if keep.sum() < 2:
        raise recognize.Unresolved("No compatible silhouettes")
    widths = np.median(values[keep], axis=0)
    # A pointed lower end caused by foreground occlusion is not a support.
    # Terminate the observed envelope above the obstruction.
    first = 0
    threshold = 0.85 * np.median(widths[10:18])
    while first < 15 and widths[first] < threshold:
        first += 1
    if first == 15:
        raise recognize.Unresolved("Cannot locate lower envelope")
    return widths[first:], first, keep


def shell(folder, entries, sides, axis_ratio):
    """Non-metric regular-plan preview, with pooled per-height appearances."""
    import io

    profiles = [np.array(e["envelope"])[:, 0] for _, e in entries]
    widths, start, keep = consensus(profiles)
    selected = [item for item, ok in zip(entries, keep) if ok]
    ratios = []
    samples = []
    for path, info in selected:
        with Image.open(path) as src:
            oriented = ImageOps.exif_transpose(src)
            ratios.append(
                info["span"] * oriented.width / (info["height"] * oriented.height)
            )
        # These tiles are normalized horizontally by observed mask width.
        _mesh, mat = gltf.load_glb(str(folder / path.stem / "after.glb"))[0]
        tile = np.array(Image.open(io.BytesIO(mat.image)))[
            : round(256 * (1 - start / 96)), 16:112
        ]
        samples.append(tile)
    # Transfer the most central view's detail with a robust multi-view tone.
    tiles = np.array(samples, dtype=float)
    tone = np.median(tiles, axis=(0, 2))[:, None, :]
    distances = np.mean(abs(tiles.mean(axis=2, keepdims=True) - tone), axis=(1, 2, 3))
    ref = tiles[distances.argmin()]
    texture = np.clip(ref * 0.78 + tone * 0.22, 0, 255).astype("uint8")
    buf = io.BytesIO()
    Image.fromarray(texture).save(buf, "PNG")
    size = np.median(ratios) / (1 - start / 96)
    side_count = 32 if sides == 0 else sides
    # Align the front face with -Y. Repeat the appearance by quadrant.
    theta = (np.arange(side_count) + 0.5) * 2 * np.pi / side_count
    plan = np.column_stack([np.sin(theta), -np.cos(theta) * axis_ratio])
    plan *= size / np.ptp(plan[:, 0])
    indices = volumes._breakpoints(widths[:, None], 0.009)
    levels = np.array(indices) / (len(widths) - 1)
    rings = np.array(
        [
            np.column_stack([plan * widths[i], np.full(side_count, z)])
            for i, z in zip(indices, levels)
        ]
    )
    result = gltf.MeshBuilder()

    def face(p, uv):
        normal = np.cross(p[1] - p[0], p[2] - p[0])
        result.add(
            p,
            normal / np.linalg.norm(normal),
            [0, 1, 2, 0, 2, 3] if len(p) == 4 else [0, 1, 2],
            uv,
        )

    for k in range(side_count):
        u0 = k * 4 / side_count
        u1 = (k + 1) * 4 / side_count
        # Mirrored repeats avoid hard colour seams.
        u0, u1 = abs(u0 % 2 - 1), abs(u1 % 2 - 1)
        for i in range(len(rings) - 1):
            a, b = rings[i : i + 2]
            v, t = 1 - levels[i], 1 - levels[i + 1]
            face(
                np.array([a[k - 1], a[k], b[k], b[k - 1]]),
                [(u0, v), (u1, v), (u1, t), (u0, t)],
            )
        for ring, sign in [(rings[0], -1), (rings[-1], 1)]:
            face(
                np.array([ring.mean(axis=0), ring[k - 1], ring[k]])[::sign],
                [(0.5, 0.5)] * 3,
            )
    mat = gltf.Material("Appearance", image=buf.getvalue(), image_mime="image/png")
    gltf.write_glb(
        str(folder / "model.glb"), [gltf.Node("Envelope", [(result, 0)])], [mat]
    )
    return {
        "mode": "envelope",
        "included": [p.name for p, _ in selected],
        "sides": sides,
        "axis_ratio": axis_ratio,
        "height": 1,
        "width": float(size),
        "trimmed_fraction": start / 96,
        "appearance_source": selected[distances.argmin()][0].name,
        "assumptions": [
            "normalized height",
            "regularized footprint",
            "mirrored facade appearance",
            "no measured depth, supports or glazing",
        ],
    }


def fuse(
    photos, folder, report, height=None, width=None, recess=None, sides=4, axis_ratio=1
):
    entries = []
    seen = set()
    for path in sorted(photos.iterdir()):
        if path.suffix.lower() not in {
            ".jpg",
            ".jpeg",
            ".webp",
            ".png",
        } or path.stem.endswith(".side"):
            continue
        item = report.get(path.stem, {})
        if "envelope" in item:
            with Image.open(path) as src:
                preview = (
                    ImageOps.exif_transpose(src).convert("L").resize((48, 48)).tobytes()
                )
            if preview not in seen:
                entries.append((path, item))
                seen.add(preview)
    if len(entries) < 2:
        raise recognize.Unresolved("Need two distinct views")
    grid = [(path, item["corner"]) for path, item in entries if "corner" in item]
    if len(grid) >= 2 and len(grid) * 2 > len(entries):
        if None in (height, width, recess):
            raise recognize.Unresolved("Grid present but scale or recess missing")
        return tower(grid, folder, height, width, recess)
    if len(grid):
        raise recognize.Unresolved("Ambiguous corner evidence")
    return shell(folder, entries, sides, axis_ratio)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("photos", type=Path)
    parser.add_argument("output", type=Path)
    for key in ("height", "width", "recess"):
        parser.add_argument("--" + key, type=float)
    parser.add_argument(
        "--sides", type=int, choices=[0, 4, 8], default=4, help="0 for ellipse"
    )
    parser.add_argument("--axis-ratio", type=float, default=1)
    args = parser.parse_args()
    if not 0.1 <= args.axis_ratio <= 1:
        parser.error("axis-ratio must be between .1 and 1")
    if args.output.exists() and any(args.output.iterdir()):
        parser.error("Use a new output directory to avoid stale results")
    recognize.main([str(args.model), str(args.photos), str(args.output)])
    report = json.loads((args.output / "report.json").read_text())
    try:
        result = fuse(
            args.photos,
            args.output,
            report,
            args.height,
            args.width,
            args.recess,
            args.sides,
            args.axis_ratio,
        )
    except recognize.Unresolved as exc:
        result = {"mode": "review", "reason": str(exc)}
    if result["mode"] != "review":
        parts = gltf.load_glb(str(args.output / "model.glb"))
        result.update(
            triangles=sum(m.triangle_count for m, _ in parts), surfaces=len(parts)
        )
    (args.output / "fusion.json").write_text(json.dumps(result, indent=2))
    print(result["mode"])


if __name__ == "__main__":
    main()
