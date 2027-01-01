"""Local, offline silhouette observations for mapgen volumes."""

import argparse
import base64
import hashlib
import io
import json
import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps


class Unresolved(ValueError):
    """The observation is insufficient to change map geometry."""


def segmenter(model):
    import cv2

    if (
        hashlib.sha256(Path(model).read_bytes()).hexdigest()
        != "309c8469258dda742793dce0ebea8e6dd393174f89934733ecc8b14c76f4ddd8"
    ):
        raise ValueError("Expected u2netp.onnx from rembg v0.0.0")
    net = cv2.dnn.readNetFromONNX(str(model))

    def segment(image):
        a = np.asarray(image.resize((320, 320)), dtype=float)
        x = (a / max(a.max(), 1) - [0.485, 0.456, 0.406]) / [0.229, 0.224, 0.225]
        net.setInput(x.transpose(2, 0, 1)[None].astype("f"))
        return net.forward(net.getUnconnectedOutLayersNames())[0].squeeze()

    return segment


def observe(image, probability):
    """Measure a dominant central silhouette; keep the mask for validation."""
    import cv2

    mask = (probability >= 0.65).astype("uint8")
    _, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
    if len(stats) < 2:
        raise Unresolved("No foreground")
    k = 1 + stats[1:, 4].argmax()
    x, y, w, h, area = stats[k].tolist()
    rows, cols = mask.shape
    if min(x, y, cols - x - w, rows - y - h) < 1 or h < rows * 0.42 or w < cols * 0.06:
        raise Unresolved("Clipped or too small")
    if area < 0.83 * mask.sum() or abs(x + w / 2 - cols / 2) > 0.19 * cols:
        raise Unresolved("Ambiguous subject")
    component = labels == k
    crop = component[y : y + h]
    left = crop.argmax(1)
    right = cols - crop[:, ::-1].argmax(1)
    widths = right - left
    mid = np.median((left + right) / 2)
    certainty = float(area / max(1, (probability > 0.35).sum()))
    if (
        certainty < 0.76
        or area < 0.90 * widths.sum()
        or np.median(abs(left + right - 2 * mid)) > 0.21 * w
    ):
        raise Unresolved("Unstable boundary, gaps or asymmetric subject")
    span = float(np.percentile(widths, 98))
    if w > span * 1.35:
        raise Unresolved("Possible foreground obstruction")
    # Straighten scan lines into UV space, without carrying the background.
    rgb = np.asarray(image.resize((cols, rows)))[y : y + h]
    u = np.linspace(0.025, 0.975, 128)[None, :]
    v = np.linspace(0, h - 1, 256)[:, None]
    sample = np.rint(v).astype(int)
    sx = (left[sample] + u * widths[sample]) * image.width / cols
    sy = np.broadcast_to((y + v + 0.5) * image.height / rows, sx.shape)
    tile = cv2.remap(
        np.asarray(image), sx.astype("f"), sy.astype("f"), cv2.INTER_LINEAR
    )
    colors = np.array(
        [np.median(line[inside], axis=0) for line, inside in zip(rgb, crop)]
    )
    return dict(
        tile=tile,
        aspect=image.width / image.height,
        mask=component,
        centre=float(mid),
        span=span,
        top=y,
        height=h,
        stability=certainty,
        widths=np.minimum(widths / span, 1),
        colors=colors,
    )


def read(path, segment):
    with Image.open(path) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")
    return observe(image, segment(image))


def profile(front, side=None):
    """Both inputs must span the same vertical interval; side is optional."""
    widths = np.ones((97, 2))
    atlas = np.empty((256, 384, 3), dtype=np.uint8)
    atlas[:] = np.median(front["colors"], axis=0)
    for axis, obs in enumerate((front, side)):
        if obs is None:
            continue
        values = obs["widths"]
        smooth = np.median(
            np.lib.stride_tricks.sliding_window_view(np.pad(values, 2, mode="edge"), 5),
            axis=1,
        )
        widths[:, axis] = np.interp(
            np.linspace(len(values) - 1, 0, 97), np.arange(len(values)), smooth
        )
        atlas[:, 128 * axis : 128 * (axis + 1)] = obs["tile"]
    data = io.BytesIO()
    Image.fromarray(atlas).save(data, "PNG")
    return {
        "envelope": widths.round(5).tolist(),
        "atlas": base64.b64encode(data.getvalue()).decode(),
    }


def ratio(obs):
    return obs["aspect"] * obs["span"] / obs["height"]


def export(folder, obs, spec):
    """Two isolated GLBs in common image units. Unobserved depth is illustrative."""
    from shapely.geometry import box
    from . import volumes, gltf

    folder.mkdir(parents=True, exist_ok=True)
    half = ratio(obs) * 0.5
    poly = box(-half, -half, half, half)
    for name, params in (("before", {"envelope": [[1, 1], [1, 1]]}), ("after", spec)):
        mesh = volumes.envelope(poly, 0, 1, params)
        mat = (
            gltf.Material(
                "Elevation", image=volumes.atlas(spec), image_mime="image/png"
            )
            if name == "after"
            else gltf.Material("Block", color=(0.26, 0.35, 0.43, 1))
        )
        gltf.write_glb(
            str(folder / (name + ".glb")),
            [gltf.Node(name, [(mesh, 0)])],
            [mat],
            compact=False,
        )


def process(path, segment, output, rectified=False):
    obs = read(path, segment)
    side_path = path.with_stem(path.stem + ".side")
    side = read(side_path, segment) if side_path.exists() else None
    spec = profile(obs, side)
    folder = output / path.stem
    export(folder, obs, spec)
    Image.fromarray(obs["mask"]).save(folder / "mask.png")
    report = dict(
        status="preview",
        centre=obs["centre"],
        top=obs["top"],
        span=obs["span"],
        height=obs["height"],
        stability=obs["stability"],
        depth="footprint",
        confidence="low",
        envelope=spec["envelope"],
    )
    if side is not None:
        report.update(depth="side", side_stability=side["stability"])
    match = re.fullmatch(r"(way|relation)_(\d+)", path.stem)
    if not rectified or not match:
        report["reason"] = "Requires rectified elevations and OSM id"
        return report, None
    if side is not None and ratio(side) > ratio(obs) * 1.05:
        report["reason"] = "Side wider than front"
        return report, None
    report.update(
        status="candidate", confidence="medium" if side is not None else "low"
    )
    spec["ratios"] = [ratio(obs), ratio(side) if side is not None else None]
    return report, ("/".join(match.groups()), spec)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("photos", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--rectified",
        action="store_true",
        help="Input is aligned elevation imagery; emit local rules",
    )
    args = parser.parse_args()
    segment = segmenter(args.model)
    args.output.mkdir(exist_ok=True, parents=True)
    report, volumes, tags = {}, {}, {}
    for path in sorted(args.photos.iterdir()):
        if path.suffix.lower() not in (
            ".jpg",
            ".jpeg",
            ".png",
            ".webp",
        ) or path.stem.endswith(".side"):
            continue
        if path.stem in report:
            raise ValueError("Duplicate image stem: " + path.stem)
        try:
            report[path.stem], result = process(
                path, segment, args.output, args.rectified
            )
        except (Unresolved, OSError) as exc:
            report[path.stem] = dict(
                status="fallback", confidence="none", reason=str(exc)
            )
            continue
        if result:
            feature, spec = result
            volumes[path.stem] = spec
            tags[feature] = {"mapgen:volume": path.stem}
    (args.output / "report.json").write_text(json.dumps(report, indent=2))
    (args.output / "rules.json").write_text(
        json.dumps(dict(tags=tags, buildings=dict(volumes=volumes)))
    )


if __name__ == "__main__":
    main()
