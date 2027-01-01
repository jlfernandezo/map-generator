"""Multi-view surveys of freestanding monumental gates. Uses public_views for camera selection and verification."""

import numpy as np
import shapely
from . import layers, osm
from .fetch import FetchError


def gates(features):
    parts_all = [g for g in features if g.kind == "building_part"]
    if not parts_all:
        return
    tree = shapely.STRtree([g.geom for g in parts_all])
    for f in features:
        if (
            f.kind != "building"
            or not f.tags.get("wikidata")
            or not (
                f.tags.get("historic") in ("yes", "monument", "city_gate")
                or f.tags.get("building") == "triumphal_arch"
            )
        ):
            continue
        h = osm.parse_length(f.tags.get("height"))
        if not h or not 6 < h < 65:
            continue
        c, u, v, w, d = layers._rectangle_axes(f.geom)
        if w < 1.45 * d or w < 4 or not 0.18 < h / (2 * w) < 3:
            continue
        parts = [parts_all[i] for i in tree.query(f.geom.buffer(0.65), predicate="covers")]
        supports = []
        for g in parts:
            if g.tags.get("min_height", "0") in ("0", "0.0") and (osm.parse_length(g.tags.get("height")) or 0) > 2:
                x = (np.asarray(g.geom.exterior.coords) - c) @ u
                supports.append((x.min(), x.max()))
        supports.sort()
        merged = []
        for left, right in supports:
            if merged and merged[-1][1] >= left:
                merged[-1] = (merged[-1][0], max(right, merged[-1][1]))
            else:
                merged.append((left, right))
        supports = merged
        gaps = []
        for (_, l), (r, _) in zip(supports, supports[1:]):
            if r - l < 1.2:
                continue
            pt = shapely.Point(c + u * (l + r) * 0.5)
            heights = [osm.parse_length(g.tags.get("min_height")) or h for g in parts if g.geom.covers(pt)]
            if heights and max(2, (r - l) / 2) < min(heights) < h:
                gaps.append((l, r, min(heights)))
        if gaps and len(gaps) <= 8:
            yield f, (c, u, v, w, d, h), gaps


def candidates(features, f, frame, catalog, views, proj):
    c, u, v, w, d, h = frame
    tree = shapely.STRtree(
        [
            g.geom
            for g in features
            if g.kind in ("building", "building_part") and g is not f and not f.geom.buffer(2).covers(g.geom)
        ]
    )
    result = []
    seen = set()
    for row in catalog["features"]:
        props = row.get("properties") or {}
        if not row.get("id") or row["id"] in seen or not (row.get("assets", {}).get("sd") or {}).get("href"):
            continue
        seen.add(row["id"])
        if (
            props.get("license") not in views.LICENSES
            or (props.get("pers:interior_orientation") or {}).get("field_of_view") != 360
            or not props.get("geovisio:producer")
            or not props.get("datetime")
        ):
            continue
        coords = (row.get("geometry") or {}).get("coordinates") or []
        if len(coords) < 2 or not all(
            isinstance(k, (float, int)) and np.isfinite(k)
            for k in [*coords[:2], props.get("view:azimuth"), props.get("quality:horizontal_accuracy")]
        ):
            continue
        if not 0 <= props["quality:horizontal_accuracy"] <= 4:
            continue
        lon, lat = coords[:2]
        xy = np.asarray(proj.to_local(lat, lon))
        normal = v * np.sign((xy - c) @ v)
        dist = (xy - c) @ normal - d
        offset = abs((xy - c) @ u)
        if not 6 < dist < max(50, 2 * h) or offset > dist * 0.92:
            continue
        right = np.array([-normal[1], normal[0]])
        a = c + normal * d - right * w
        if any(
            len(tree.query(shapely.LineString([xy, a + right * s * w + normal * 0.15]), predicate="intersects"))
            for s in np.linspace(0.06, 1.94, 11)
        ):
            continue
        result.append((offset / dist + 0.35 * abs(dist / h - 1.1), f, (a, right, normal, 2 * w, False), xy, row))
    return views.select(sorted(result, key=lambda t: t[0]), limit=8)


def register(image, wall, xy, row, frame, views, grids=None):
    import cv2

    a, right, normal, length, _ = wall
    height = frame[-1]
    expanded = length * 1.85 / (1 - 2 * views.MARGIN)
    samples = views.rectify(
        image,
        (a - right * (expanded - length) / 2, right, normal, expanded, False),
        xy,
        row["properties"]["view:azimuth"],
        height * 1.45,
    )
    rect = cv2.resize(samples, (480, round(480 * height * 1.45 / (length * 1.85))))
    gray = cv2.cvtColor(rect, cv2.COLOR_RGB2GRAY)
    # Long horizontal skyline over a relatively smooth background. Reject partial edges.
    lines = cv2.HoughLinesP(cv2.Canny(gray, 35, 80), 1, np.pi / 360, 52, minLineLength=118, maxLineGap=15)
    if lines is None:
        return
    scores = []
    for x, y, X, Y in lines.reshape(-1, 4):
        if x > X:
            x, y, X, Y = X, Y, x, y
        if X - x < 126 or X - x > 380 or abs(Y - y) > 0.46 * (X - x) or max(Y, y) > 0.69 * len(gray) or min(Y, y) < 7:
            continue
        xi = np.linspace(x, X, 80).astype(int)
        yi = np.linspace(y, Y, 80).astype(int)
        sky = rect[yi - 6, xi].astype(float)
        edge = np.linalg.norm(sky - rect[yi + 5, xi], axis=1)
        score = (
            (X - x) * min(1, np.median(edge) / 65)
            - np.std(sky, axis=0).mean() * 1.3
            - 0.18 * abs(x + X - 480)
            - 0.25 * (Y + y)
        )
        scores.append((score, x, y, X, Y))
    if not scores:
        return
    score, x, y, X, Y = max(scores)
    if score < 5:
        return
    # Deskew on roof, then project equal horizontal and vertical scales.
    start = np.array([x, y])
    u = np.array([X - x, Y - y])
    down = np.array([-u[1], u[0]]) * height / length
    coords = start + np.linspace(0, 1, 320)[:, None] * u + np.linspace(0, 1, 320)[:, None, None] * down
    crop = cv2.remap(rect, coords.astype("float32"), None, cv2.INTER_LINEAR)
    # Gate plans are symmetric. Estimate residual shear from mirror agreement, never mirror the image.
    gray = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY).astype(float)
    yy, xx = np.mgrid[10:180:2, 22:154:2]
    best = (-1, None)
    for slope in np.arange(-0.46, 0.47, 0.02):
        shift = np.round(yy * slope).astype(int)
        left = gray[yy, np.clip(xx + shift, 0, 319)]
        right = gray[yy, np.clip(319 - xx + shift, 0, 319)]
        valid = (left > 1) & (right > 1) & (xx > abs(shift))
        if valid.mean() < 0.75 or min(left[valid].std(), right[valid].std()) < 9:
            continue
        corr = np.corrcoef(left[valid], right[valid])[0, 1] - 0.12 * abs(slope)
        if corr > best[0]:
            best = (corr, slope)
    if best[0] < 0.32:
        return
    coords += np.linspace(0, 1, 320)[:, None, None] * u * best[1]
    if grids is not None:
        grids[row["id"]] = (coords, rect.shape, wall, xy)
    return cv2.remap(rect, coords.astype("float32"), None, cv2.INTER_LINEAR)


def original(fetcher, row, grid, height, views):
    """Reproject a verified pose at native resolution, without upscaling the search thumbnail."""
    import cv2
    import io
    from PIL import Image
    from . import photos

    url = photos.sd_url(row).replace("/derivates/", "/main-pictures/").replace("/sd.jpg", ".jpg")
    if url != (row.get("assets", {}).get("hd") or {}).get("href"):
        return
    coords, shape, (a, right, _, length, _), xy = grid
    # The rectified search window has margins outside the measured facade.
    x = coords[:, :, 0].ravel() / (shape[1] - 1)
    y = coords[:, :, 1].ravel() / (shape[0] - 1)
    rays = a - xy + ((x - 0.5) * 1.85 + 0.5)[:, None] * length * right
    z = height * 1.45 * (1 - y) + views.LOW * y - photos.CAMERA_HEIGHT
    with Image.open(io.BytesIO(fetcher.get(url, retries=1)), formats=["JPEG"]) as im:
        if im.width != im.height * 2 or not 4096 <= im.width <= 13000:
            return
        u, v = photos.panorama_pixels((im.height, im.width), rays, row["properties"]["view:azimuth"], z)
        uv = np.stack((u, v), axis=-1).reshape(coords.shape).astype("float32")
        return cv2.remap(np.asarray(im.convert("RGB")), uv, None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP), url


def detail_patch(fetcher, pair, grids, frame, oriented, views, valid, coarse):
    """Abstain when the full-resolution pair contradicts the search image or one another."""
    import cv2

    try:
        hd = [original(fetcher, row, grids[row["id"]], frame[-1], views) for row in pair]
    except (FetchError, OSError, ValueError, KeyError):
        return
    if not all(hd):
        return
    one, two = [v[0] for v in hd]
    result = consensus(one, two, frame, oriented, views)
    if result is None:
        return
    score, _, mask, patch = result
    mask &= valid
    if score < 0.7 or mask.mean() < 0.3:
        return
    smooth = cv2.GaussianBlur(one, (7, 7), 1.5)
    corr = np.corrcoef(smooth[mask].mean(1), coarse[mask].mean(1))[0, 1]
    if not np.isfinite(corr) or corr < 0.65:
        return
    # Do not transfer an unsupported pixel. Feather inwards to avoid a hard rectangular crop.
    weight = np.clip(cv2.distanceTransform(mask.astype("uint8"), cv2.DIST_L2, 5) / 4.0, 0, 1)
    base = np.median(patch[mask], axis=0)
    patch = np.uint8(base + (patch.astype(float) - base) * weight[:, :, None])
    return one, two, mask, patch, [v[1] for v in hd], round(score, 3)


def bands(photo):
    """Strong horizontal transitions spanning the stonework, in fractions below the roof."""
    grey = photo.mean(2)
    d = np.abs(grey[4:, 32:-32] - grey[:-4, 32:-32])
    strength = np.mean(d > max(10, grey[:100].std() * 0.45), axis=1)
    peaks = []
    for y in np.argsort(-strength):
        if strength[y] < 0.43:
            break
        if 6 < y < 98 and all(abs(y + 2 - p) > 10 for p in peaks):
            peaks.append(int(y + 2))
    return peaks


def consensus(one, two, frame, gaps, views):
    """Only transfer pixels on masonry with local support in both registered views."""
    import cv2

    if np.array_equal(one, two):
        return
    c, u, v, w, d, h = frame
    a, b = [im[:103, 25:-25] for im in (one, two)]
    if min(np.mean(np.any(im > 0, axis=2)) for im in (a, b)) < 0.97:
        return
    score = views.agreement(a.transpose(1, 0, 2), b.transpose(1, 0, 2))
    if not np.isfinite(score) or score < 0.62:
        return
    second_bands = bands(two)
    ridges = [
        round((y + min(second_bands, key=lambda p: abs(y - p))) / 640, 4)
        for y in bands(one)
        if any(abs(y - z) <= 9 for z in second_bands)
    ]
    if not ridges:
        return
    # Exclude streets, sky, gaps through the arch, and conflicting regions including moving objects.
    y, x = np.mgrid[:320, :320] / 320
    mask = (y > 0.018) & (y < 0.74) & (x > 0.055) & (x < 0.945)
    for l, r, z in gaps:
        mask &= ~((x > (l / w + 1) * 0.5 - 0.04) & (x < (r / w + 1) * 0.5 + 0.04) & (y > 1 - z / h - 0.03))

    def normalize(im):
        f = im.astype("float32")
        return (f - np.median(f[:100], axis=(0, 1))) / max(f[:100].std(), 15)

    norm = normalize(one)
    err = cv2.blur(np.abs(norm - normalize(two)).mean(2), (9, 9))
    valid = mask & (err < 0.94)
    for image in (one, two):
        rgb = image.astype(float)
        valid &= (rgb.mean(2) > 18) & (rgb[:, :, 2] - rgb[:, :, 0] < 16) & (rgb[:, :, 1] - rgb[:, :, 0] < 18)
    if valid.mean() < 0.17:
        return
    # Compress exposure extremes and use untextured stone for unsupported pixels.
    colour = np.median(one[valid], axis=0)
    base = np.clip(colour / colour.mean() * 187, 95, 235)
    patch = base + norm * 42 * cv2.GaussianBlur(valid.astype(float), (7, 7), 1.4)[:, :, None]
    return score, ridges, valid, np.uint8(np.clip(patch, 24, 250))


def rings(one, two, valid):
    """Repeatable circular borders supported by stone in both registered views."""
    import cv2

    def circles(rgb):
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        found = cv2.HoughCircles(
            cv2.GaussianBlur(gray, (5, 5), 1.35),
            cv2.HOUGH_GRADIENT,
            1,
            32,
            param1=90,
            param2=40,
            minRadius=12,
            maxRadius=42,
        )
        return found[0] if found is not None else []

    y, x = np.indices(valid.shape)
    found = []
    second = circles(two)
    for a in circles(one):
        for b in second:
            if np.linalg.norm(a[:2] - b[:2]) > 8 or abs(a[2] - b[2]) > 0.28 * max(a[2], b[2]):
                continue
            u, v, radius = (a + b) / 2
            support = np.hypot(x - u, y - v) <= radius
            if valid[support].mean() >= 0.75 and support.sum() > 2.9 * radius**2:
                found.append([round(float(value), 2) for value in (u, v, radius)])
                break
    return found


def relief_support(one, two, valid, circles=()):
    """Density of repeated ornamental edges, never a depth from a single image."""
    import cv2
    import base64

    def detail(rgb):
        layer = rgb.mean(2).astype("float32")
        residual = np.abs(layer - cv2.GaussianBlur(layer, (0, 0), 4))
        return cv2.blur(residual, (7, 7))

    strength = np.minimum(detail(one), detail(two))
    profile = np.clip((strength - 4) / 22, 0, 1) * valid
    if circles:
        y, x = np.indices(valid.shape)
        for u, v, radius in circles:
            r = np.hypot(x - u, y - v) / radius
            border = np.clip(1 - np.abs(r - 1) / 0.28, 0, 1)
            profile = np.maximum(profile * np.where(r < 1.25, 0.42, 1), border * valid)
    profile = cv2.resize(profile, (64, 64), interpolation=cv2.INTER_AREA)
    if np.count_nonzero(profile > 0.12) < 48:
        return None
    return base64.b64encode(np.uint8(profile * 255).tobytes()).decode()


def relief_mesh(data, points, uv, normal):
    """Refine the visible triangles only, keeping every triangle boundary fixed."""
    import base64

    if not data.get("relief") or data.get("agreement", 0) < 0.65:
        return False
    density = np.frombuffer(base64.b64decode(data["relief"], validate=True), dtype=np.uint8).reshape(64, 64)
    # Limit the additional triangles for the entire monument, across all its parts.
    budget = 4608 - data.get("estimated_relief_triangles", 0)
    refined = False
    for xyz, st in zip(points.reshape(-1, 3, 3), uv.reshape(-1, 3, 2)):
        size = np.linalg.norm(np.cross(xyz[1] - xyz[0], xyz[2] - xyz[0])) / 2
        steps = min(28, int(np.sqrt(size * 9)), int(np.sqrt(max(0, budget))))
        if steps >= 4:
            i, j = np.triu_indices(steps + 1)
            weights = np.stack([i, j - i, steps - j], axis=1) / steps
            coords = weights @ st
            x, y = np.clip((coords * 64).astype(int), 0, 63).T
            strength = density[y, x].astype(float) / 255
            strength[np.min(weights, axis=1) == 0] = 0
            if strength.max() > 0.1:
                surface = weights @ xyz + strength[:, None] * 0.115 * normal
                lookup = np.zeros((steps + 1, steps + 1), dtype=int)
                lookup[i, j] = np.arange(len(i))
                a, b = np.triu_indices(steps)
                first = np.stack([lookup[a, b], lookup[a + 1, b + 1], lookup[a, b + 1]], axis=1)
                a, b = np.triu_indices(steps, 1)
                second = np.stack([lookup[a, b], lookup[a + 1, b], lookup[a + 1, b + 1]], axis=1)
                faces = np.vstack([first, second])
                triangles = surface[faces]
                normals = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
                if np.all(normals @ normal > 1e-9):
                    smooth = np.zeros_like(surface)
                    np.add.at(smooth, faces.ravel(), np.repeat(normals, 3, axis=0))
                    smooth /= np.linalg.norm(smooth, axis=1)[:, None]
                    # Both sides of a shared, undisplaced edge need the same tangent normal.
                    edge = np.min(weights, axis=1) == 0
                    smooth[edge] = normal
                    data["mesh"].add(surface, smooth, faces.ravel(), coords)
                    budget -= len(faces) - 1
                    refined = True
                    continue
        data["mesh"].add(xyz, normal, [0, 1, 2], st)
    data["estimated_relief_triangles"] = 4608 - budget
    return refined


def survey(data, proj, catalog, fetcher, views, images=None, review=None):
    import base64, io, json, itertools
    from PIL import Image

    features = osm.parse_osm(data, proj)
    rules = {"tags": {}}
    report = {
        str(el["type"])
        + "/"
        + str(el["id"]): dict(status="approximation", reason="missing or incompatible mapped dimensions and parts")
        for el in data["elements"]
        if el.get("tags", {}).get("building") in ("city_gate", "triumphal_arch")
    }
    for f, frame, gaps in gates(features):
        c, u, v, w, d, h = frame
        identities = {
            str(el["type"]) + "/" + str(f.osm_id)
            for el in data["elements"]
            if el["id"] == f.osm_id
            and el["type"] in ("way", "relation")
            and el.get("tags", {}).get("wikidata") == f.tags["wikidata"]
        }
        if len(identities) != 1:
            continue
        key = identities.pop()
        report[key] = {"status": "approximation", "reason": "insufficient matching views"}
        best = 0
        grouped, grids = {}, {}
        for _, wall, xy, row in candidates(features, f, frame, catalog, views, proj):
            try:
                image = views.read_view(fetcher, row, images)
                scan = register(image, wall, xy, row, frame, views, grids)
            except (FetchError, ValueError, OSError, KeyError):
                continue
            grouped.setdefault(tuple(wall[2]), []).append((scan, xy, row))
        for normal, frames in grouped.items():
            # Reserve the last spatially distinct view even when registration fails.
            held = frames.pop() if len(frames) >= 3 else None
            # The rectified image runs left-to-right from the camera's point of view.
            right = np.array([-normal[1], normal[0]])
            oriented = gaps if u @ right > 0 else [(-r, -l, z) for l, r, z in gaps]
            samples = [s for s in frames if s[0] is not None]
            for (one, xy, row), (two, other, second) in itertools.combinations(samples, 2):
                if row["id"] == second["id"]:
                    continue
                result = consensus(one, two, frame, oriented, views)
                if result is None:
                    continue
                score, ridges, valid, patch = result
                rank = score + valid.mean() * 0.6
                if rank <= best:
                    continue
                best = rank
                sources = [
                    dict(
                        id=r["id"],
                        producer=r["properties"]["geovisio:producer"],
                        date=r["properties"]["datetime"],
                        license=r["properties"]["license"],
                        url=r["assets"]["sd"]["href"],
                    )
                    for r in (row, second)
                ]
                info = dict(
                    object=key,
                    wikidata=f.tags["wikidata"],
                    anchor=proj.to_geo(*c),
                    size=[2 * w, 2 * d],
                    height=h,
                    normal=normal,
                    sources=sources,
                    agreement=round(score, 3),
                    covered_fraction=round(float(valid.mean()), 3),
                    cornices_from_top=ridges,
                    panels={"registered": 0},
                    remainder="approximation",
                    credit="Panoramax — " + " | ".join(" ".join(s.values()) for s in sources),
                )
                validation = 0
                if held:
                    check = held[0]
                    validation = (
                        views.agreement(one[:103, 25:-25].transpose(1, 0, 2), check[:103, 25:-25].transpose(1, 0, 2))
                        if check is not None
                        else 0
                    )
                    info["holdout"] = dict(
                        id=held[2]["id"], agreement=round(validation, 3), registered=check is not None
                    )
                info["confidence"] = "moderate" if validation >= 0.65 and score >= 0.75 else "low"
                fine = None
                if info["confidence"] == "moderate" and images is None:
                    fine = detail_patch(fetcher, (row, second), grids, frame, oriented, views, valid, one)
                front, other_front = one, two
                if fine:
                    front, other_front, valid, patch, urls, hd_score = fine
                    info["circular_edges_px"] = rings(front, other_front, valid)
                    info.update(
                        detail_urls=urls, detail_agreement=hd_score, covered_fraction=round(float(valid.mean()), 3)
                    )
                stream = io.BytesIO()
                Image.fromarray(patch).resize((512, 256)).save(stream, "JPEG", quality=95)
                report[key] = info
                if not fine:
                    # A supported gate can still use measured OSM parts without a blurry photo overlay.
                    rules["tags"].pop(key, None)
                    info["transfer"] = "abstain"
                    if review is not None:
                        review(key, one, two, valid, patch, info)
                    continue
                info["transfer"] = "verified_pair"
                rules["tags"][key] = {
                    "mapgen:survey": json.dumps(
                        dict(
                            info,
                            relief=(
                                relief_support(front, other_front, valid, info["circular_edges_px"]) if fine else None
                            ),
                            atlas=base64.b64encode(stream.getvalue()).decode(),
                        )
                    )
                }
                if review is not None:
                    review(key, front, other_front, valid, patch, info)
    return rules, report


def validate(data, feature):
    """Check a registered atlas again against the exact current footprint."""
    import base64

    if data.get("relief") and len(base64.b64decode(data["relief"], validate=True)) != 4096:
        return False
    _, _, v, _, _ = layers._rectangle_axes(feature.geom)
    n = np.array(data["normal"], dtype=float)
    return (
        data["panels"] == {"registered": 0}
        and n.shape == (2,)
        and np.isclose(np.linalg.norm(n), 1)
        and abs(n @ v) > 0.999
        and data["height"] == osm.parse_length(feature.tags.get("height"))
        and 6 < data["height"] < 65
        and len(data["sources"]) == 2
        and len({s["id"] for s in data["sources"]}) == 2
        and all(s.get("license") in ("etalab-2.0", "CC0-1.0") for s in data["sources"])
        and 0.62 <= data["agreement"] <= 1
        and 0.17 <= data["covered_fraction"] <= 1
        and 0 < len(data["cornices_from_top"]) <= 10
        and all(0.01 < y < 0.34 for y in data["cornices_from_top"])
    )


def vaults(p, owner, ref, gaps, shade):
    """A mapped interval is geometric evidence even when a photo cannot be used."""
    from . import landmark_forms

    c, u, v, w, d = layers._rectangle_axes(owner.geom)
    for l, r, z in gaps:
        landmark_forms._vault(p, owner.geom, ref + z, z, shade, (c + u * (l + r) * 0.5, v, u, d, (r - l) / 2))


def decorate(p, owner, ref, data, gaps, first, coarse=False):
    """Project one accepted elevation on real front-facing triangles only. Other faces remain estimated."""
    c, u, v, w, d = layers._rectangle_axes(owner.geom)
    normal = np.asarray(data["normal"])
    right = np.array([-normal[1], normal[0]])
    h = data["height"]
    shade = np.asarray([0.62, 0.53, 0.4])
    if first:
        if owner.tags.get("building") != "triumphal_arch":
            vaults(p, owner, ref, gaps, shade)
        for frac in data["cornices_from_top"]:
            z = ref + h * (1 - frac)
            layers.add_oriented_box(
                p.trim, c + normal * (d + 0.075), right, w, 0.17, z - 0.08, z + 0.08, shade, bottom=True
            )
            p.count("detected_cornices")
    if p.solid.empty:
        return
    pos, nrm, _, _, idx = p.solid.arrays()
    tri = idx.reshape(-1, 3)
    ids = tri[(nrm[tri[:, 0], :2] @ normal) > 0.88].ravel()
    if len(ids):
        points = pos[ids].copy()
        points[:, :2] += 0.025 * normal
        uv = np.column_stack([0.5 + ((points[:, :2] - c) @ right) / (2 * w), 1 - (points[:, 2] - ref) / h])
        uv = np.clip(uv, 0.002, 0.998)
        if not coarse and data.get("relief") and data.get("agreement", 0) >= 0.65:
            if relief_mesh(data, points, uv, np.r_[normal, 0.0]):
                p.count("estimated_relief_surfaces")
        else:
            data["mesh"].add(points, nrm[ids], np.arange(len(ids)), uv)
        p.count("registered_gate_faces")
