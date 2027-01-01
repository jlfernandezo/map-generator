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
    return {
        "tile": tile,
        "aspect": image.width / image.height,
        "mask": component,
        "centre": float(mid),
        "span": span,
        "top": y,
        "height": h,
        "stability": certainty,
        "widths": np.minimum(widths / span, 1),
        "colors": colors,
    }


def read(path, segment):
    with Image.open(path) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")
    if not 0.1 <= image.width / image.height <= 4:
        raise Unresolved("Unsupported aspect ratio")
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


def export(folder, obs, spec, side=None):
    """Two isolated GLBs in common image units. Unobserved depth is illustrative."""
    from shapely.geometry import box

    from . import gltf, volumes

    folder.mkdir(parents=True, exist_ok=True)
    half = ratio(obs) * 0.5
    depth = min(half, ratio(side) / 2) if side is not None else half
    poly = box(-half, -depth, half, depth)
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


def camera(path):
    """Only true north is usable without a magnetic declination model."""
    with Image.open(path) as photo:
        gps = photo.getexif().get_ifd(34853)
    try:

        def degrees(key, positive, negative):
            d, m, s = gps[key]
            return {positive: 1, negative: -1}[gps[key - 1]] * (
                float(d) + float(m) / 60 + float(s) / 3600
            )

        if gps.get(16) == "T":
            return degrees(2, "N", "S"), degrees(4, "E", "W"), float(gps[17])
    except (KeyError, ValueError, TypeError, ZeroDivisionError):
        return None
    return None


def sightline(pose, features):
    """Require a unique polygon across a +/- 3 degree heading uncertainty."""
    from shapely.geometry import LineString, Polygon

    from .geo import Projection

    lat, lon, heading = pose
    proj = Projection(lat, lon)
    angles = np.radians(heading + np.array([-3, 0, 3]))
    rays = [LineString([(0, 0), (500 * np.sin(a), 500 * np.cos(a))]) for a in angles]
    hits = []
    for feature in features:
        geom = feature["geometry"]
        if geom["type"] != "Polygon":
            continue
        ring = geom["coordinates"][0]
        poly = Polygon([proj.to_local(y, x) for x, y, *_ in ring])
        if any(poly.intersects(ray) for ray in rays):
            hits.append((feature, poly))
    if len(hits) != 1:
        return None
    feature, poly = hits[0]
    key = feature.get("id", "")
    if not (
        re.fullmatch(r"(way|relation)/[0-9]+", str(key))
        and poly.is_valid
        and all(poly.intersects(ray) for ray in rays)
    ):
        return None
    if poly.covers(rays[0].boundary.geoms[0]):
        return None
    return feature, poly


def associate(pose, features):
    from .volumes import frame

    target = sightline(pose, features)
    if not target:
        return None
    feature, poly = target
    key = feature["id"]
    if len(feature["geometry"]["coordinates"]) != 1:
        return None
    try:
        origin, axes, _ = frame(poly)
    except ValueError:
        return None
    if np.linalg.norm(origin) < 1:
        return None
    # The first texture strip faces the local negative Y axis.
    if abs(origin @ axes[1]) / np.linalg.norm(origin) < 0.98:
        return None
    from .layers import parse_length

    props = feature.get("properties") or {}
    height = parse_length(str(props.get("height", "")))
    return key, bool(origin @ axes[1] < 0), height


def rhythm(tile, height):
    """Use the existing street photo estimator on a calibrated elevation."""
    from .photos import facade_rhythm

    if not (0 < height <= 1000) or height / len(tile) > 0.65:
        return {}
    z = np.linspace(0, height, len(tile))
    columns = [(z, tile[::-1, x].astype(float)) for x in range(8, 128, 12)]
    info = facade_rhythm({0: columns}).get(0, {})
    return {key: info[key] for key in ("level_height", "window_ratio") if key in info}


def wall_texture(image, obs):
    """Keep the original rectified pixels at up to 1024 px, without EXIF or background."""
    mask = Image.fromarray(obs["mask"])
    bounds = mask.getbbox()
    scale = np.array(image.size * 2) / np.array(mask.size * 2)
    crop = image.crop(tuple(np.rint(np.array(bounds) * scale).astype(int)))
    crop.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
    fill = tuple(np.median(obs["colors"], axis=0).astype(int).tolist())
    wall = Image.new("RGB", crop.size, fill)
    wall.paste(crop, mask=mask.crop(bounds).resize(crop.size, Image.Resampling.NEAREST))
    data = io.BytesIO()
    wall.save(data, "PNG")
    return base64.b64encode(data.getvalue()).decode()


def mapped_observation(path, segment, features, rectified):
    """Use IDs for review only. Writing a metric module requires a camera match."""
    from dataclasses import asdict

    from shapely.geometry import shape

    from .architecture import classify

    match = re.fullmatch(r"(way|relation)_(\d+)", path.stem)
    key = "/".join(match.groups()) if match else None
    pose = camera(path)
    target = sightline(pose, features) if pose else None
    if target:
        item = target[0]
        if key and key != item["id"]:
            raise Unresolved("Image id and camera disagree")
    elif key:
        matches = [f for f in features if f.get("id") == key]
        if len(matches) != 1:
            raise Unresolved("Missing or ambiguous footprint id")
        item = matches[0]
    else:
        return None
    poly = shape(item["geometry"])
    if poly.geom_type != "Polygon" or poly.is_empty or not poly.is_valid:
        raise Unresolved("Unsupported footprint")
    tags = item.get("properties") or {}
    route = classify(tags, poly)
    if not route.preserve:
        return None
    report = {
        "status": "footprint",
        "feature": item["id"],
        "architecture": asdict(route),
        "association": "camera" if target else "id_only",
        "confidence": "none",
        "reason": "Preserve mapped geometry",
    }
    with Image.open(path) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")
    probability = segment(image)
    mask = probability >= 0.65
    report["foreground_fraction"] = round(float(mask.mean()), 4)
    try:
        obs = observe(image, probability)
    except Unresolved as exc:
        report["photo_rejection"] = str(exc)
        return report
    report["stability"] = obs["stability"]
    report["foreground_rgb"] = np.median(obs["colors"], axis=0).astype(int).tolist()
    if target and rectified and route.kind in ("school", "hospital", "church"):
        from . import civic
        from .layers import parse_length

        height = parse_length(str(tags.get("height", "")))
        angle = np.radians(pose[2])
        normal = -np.array([np.sin(angle), np.cos(angle)])
        face = civic.match(target[1], normal, ratio(obs), height or 0)
        if (
            face is not None
            and not poly.interiors
            and not tags.get("min_height")
            and tags.get("roof:shape", "flat" if route.kind != "church" else None)
            == "flat"
            and not tags.get("tower:height")
            and obs["stability"] >= 0.9
            and obs["widths"].min() >= 0.93
            and obs["mask"].sum() >= 0.96 * obs["span"] * obs["height"]
        ):
            report.update(
                status="wall_candidate",
                confidence="medium",
                reason="Rectified face matches mapped direction, width and height",
                normal=face[3].tolist(),
                aspect=ratio(obs),
            )
            report["_wall"] = wall_texture(image, obs)
    if target and rectified and route.kind in ("residential", "residential_balconies"):
        hit = associate(pose, features)
        if hit and hit[2]:
            estimates = report["facade_estimates"] = rhythm(obs["tile"], hit[2])
            floor = estimates.get("level_height")
            if (
                floor
                and 2.4 <= floor <= 4.5
                and hit[2] >= 4 * floor
                and not any(
                    k in tags
                    for k in (
                        "building:levels",
                        "mapgen:floor_height",
                        "min_height",
                        "building:min_level",
                    )
                )
            ):
                report.update(
                    status="facade_candidate",
                    confidence="medium",
                    facade_tags={"mapgen:floor_height": str(floor)},
                )
    return report


def process(path, segment, output, rectified=False, features=None):
    if features is not None:
        mapped = mapped_observation(path, segment, features, rectified)
        if mapped:
            return mapped, None
    obs = read(path, segment)
    side_path = path.with_stem(path.stem + ".side")
    side = read(side_path, segment) if side_path.exists() else None
    spec = profile(obs, side)
    folder = output / path.stem
    export(folder, obs, spec, side)
    Image.fromarray(obs["mask"]).save(folder / "mask.png")
    report = {
        "status": "preview",
        "centre": obs["centre"],
        "top": obs["top"],
        "span": obs["span"],
        "height": obs["height"],
        "stability": obs["stability"],
        "depth": "unknown",
        "confidence": "low",
        "envelope": spec["envelope"],
    }
    if side is not None:
        report.update(depth="side", side_stability=side["stability"])
    from .elevation_review import compare, iou, render

    for name in ("before", "after"):
        size = (round(640 * obs["aspect"]), 640)
        view, triangles, primitives = render(folder / (name + ".glb"), report, size)
        mask = Image.fromarray(obs["mask"]).resize(size, Image.Resampling.NEAREST)
        report[name] = {
            "triangles": triangles,
            "primitives": primitives,
            "mask_iou": iou(np.asarray(view)[:, :, 3] > 0, np.asarray(mask)),
        }
        view.save(folder / (name + ".png"))
    compare(folder, path)
    from . import corner

    walls = corner.export(path, obs, folder)
    if walls:
        report["corner"] = walls
        report["reason"] = "Oblique view, partial walls only"
        return report, None
    for measurement in (obs, side):
        if measurement is None:
            continue
        widths = measurement["widths"]
        if np.median(widths[-3:]) < 0.55 * np.median(widths[-30:-10]):
            report["reason"] = "Uncertain base or occlusion"
            return report, None
    if report["after"]["mask_iou"] < 0.82:
        report["reason"] = "Poor centred fit"
        return report, None
    match = re.fullmatch(r"(way|relation)_(\d+)", path.stem)
    feature = "/".join(match.groups()) if match else None
    if features is not None:
        pose = camera(path)
        hit = associate(pose, features) if pose else None
        if not hit or (feature and feature != hit[0]):
            report["reason"] = "Unresolved camera position, orientation or footprint"
            return report, None
        feature, spec["reverse"], height = hit
        if height and rectified:
            report["facade_estimates"] = rhythm(obs["tile"], height)
        report["feature"] = feature
    if not rectified or not feature:
        report["reason"] = "Requires rectified elevations and OSM id"
        return report, None
    if side is not None and ratio(side) > ratio(obs) * 1.05:
        report["reason"] = "Side wider than front"
        return report, None
    report.update(
        status="candidate", confidence="medium" if side is not None else "low"
    )
    spec["ratios"] = [ratio(obs), ratio(side) if side is not None else None]
    return report, (feature, spec)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("photos", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--rectified",
        action="store_true",
        help="Input is aligned elevation imagery; emit local rules",
    )
    parser.add_argument("--footprints", type=Path)
    args = parser.parse_args(argv)
    features = (
        json.loads(args.footprints.read_text())["features"] if args.footprints else None
    )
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
                path, segment, args.output, args.rectified, features
            )
        except (Unresolved, OSError) as exc:
            report[path.stem] = {
                "status": "fallback",
                "confidence": "none",
                "reason": str(exc),
            }
            continue
        row = report[path.stem]
        if "_wall" in row:
            key = row["feature"]
            texture = row.pop("_wall")
            selected = tags.setdefault(key, {})
            views = selected.get("mapgen:elevations", "").split(",") if selected else []
            previous = next(
                (
                    v
                    for v in views
                    if np.dot(volumes[v]["wall_normal"], row["normal"]) > 0.985
                ),
                None,
            )
            if previous:
                if report[previous]["stability"] >= row["stability"]:
                    row["status"] = "alternate"
                    continue
                report[previous]["status"] = "alternate"
                del volumes[previous]
                views.remove(previous)
            volumes[path.stem] = {
                "wall_normal": row["normal"],
                "aspect": row["aspect"],
                "wall_png": texture,
            }
            selected["mapgen:elevations"] = ",".join(views + [path.stem])
        if result:
            feature, spec = result
            if feature in tags:
                old = tags[feature]["mapgen:volume"]
                if (
                    report[old]["after"]["mask_iou"]
                    >= report[path.stem]["after"]["mask_iou"]
                ):
                    report[path.stem]["status"] = "alternate"
                    continue
                report[old]["status"] = "alternate"
                del volumes[old]
            volumes[path.stem] = spec
            tags[feature] = {"mapgen:volume": path.stem}
    # Disagreeing views cannot select a floor height by input order.
    modules = {}
    for row in report.values():
        if "facade_tags" in row:
            modules.setdefault(row["feature"], set()).add(
                row["facade_tags"]["mapgen:floor_height"]
            )
    for key, values in modules.items():
        heights = list(map(float, values))
        if max(heights) - min(heights) <= 0.25:
            tags[key] = {
                "mapgen:floor_height": str(round(float(np.median(heights)), 2))
            }
        else:
            for row in report.values():
                if row.get("feature") == key:
                    row.update(
                        status="footprint",
                        reason="Conflicting floor estimates",
                        confidence="none",
                    )
    (args.output / "report.json").write_text(json.dumps(report, indent=2))
    (args.output / "rules.json").write_text(
        json.dumps({"tags": tags, "buildings": {"volumes": volumes}})
    )


if __name__ == "__main__":
    main()
