"""Surface evidence and transitions between existing street layers."""
from collections import defaultdict

import numpy as np
import shapely
from shapely.geometry import Polygon
from shapely.ops import unary_union

from . import catalog, textures


def paving(stone):
    """Seamless staggered setts or cast slabs. Separate height from colour."""
    rng = np.random.default_rng(381)
    y, x = np.indices((512, 512))
    w, h = (64, 32) if stone else (256, 256)
    if stone:
        # Each course has a slight offset. Keep the staggering periodic.
        shift = rng.integers(-4, 5, 512 // h)
        x = x + (y // h % 2) * (w // 2) + shift[y // h]
    sx = np.abs(x % w - w / 2)
    sy = np.abs(y % h - h / 2)
    edge = np.minimum(w / 2 - sx, h / 2 - sy)
    if stone:
        edge = np.minimum(edge, (w + h) / 2 - sx - sy - 3)
    grain = rng.normal(size=x.shape)
    face = np.clip((edge + grain * .4) / (4 if stone else 2), 0., 1.)
    shade = rng.normal(0, 13 if stone else 4, (512 // h, 512 // w))
    shade = shade[y // h, (x // w) % (512 // w)]
    value = (92 if stone else 152) + shade + grain * 6 - (1 - face) * 45
    color = value[..., None] * [1.035, 1., .94]
    height = 60 + face * (75 if stone else 34) + grain * 3
    if stone:
        # Worn edges lose small fragments. Mineral flecks, dust in joints
        # and discolouration across several courses have separate scales.
        mottling = textures._noise(rng, 512, 1., 6)
        pits = np.maximum(0., grain + 1.3 * mottling - 1.55) * (1.1 - face)
        flecks = np.clip(grain - .95, 0., 2.)
        dust = np.clip(.42 + mottling - .65 * face, 0., 1.)
        color += (mottling * 27 + flecks * 11 - pits * 16)[..., None]
        color += dust[..., None] * [23., 16., 7.]
        height += mottling * 10 + flecks * 4 - pits * 31
    return dict(image=textures._encode(color), normal_image=catalog.normal_from_height(height, .85),
                repeat=True, roughness=.89)


def partitions(roads, paved, urban):
    """Allocate each face once. Primary carriage wins at a driveway mouth."""
    stone, concrete, accesses = [], [], []
    links = defaultdict(list)
    for w in roads:
        if w.highway != "service":
            for xy in w.line.coords:
                links[xy].append(w)
        surface = w.feature.tags.get("surface")
        if surface in ("sett", "cobblestone", "paving_stones"):
            stone.append(w.line.buffer(w.width / 2, cap_style="flat", quad_segs=3))
        elif surface in ("concrete", "concrete:plates", "concrete:lanes"):
            concrete.append(w.line.buffer(w.width / 2, cap_style="flat", quad_segs=3))
    for w in roads:
        if w.highway != "service" or w.feature.tags.get("service") not in ("driveway", "parking_aisle"):
            continue
        if w.feature.tags.get("surface") or w.feature.tags.get("layer", "0") != "0":
            continue
        for endpoint in (0, -1):
            hosts = links.get(w.line.coords[endpoint], ())
            if len(hosts) != 1 or not urban:
                continue
            host = hosts[0]
            if host.unpaved or host.feature.tags.get("layer", "0") != "0":
                continue
            side = w.line.coords[1 if endpoint == 0 else -2]
            point = shapely.Point(side)
            # Limit the apron to the actual mapped approach and kerb strip.
            if host.line.distance(point) < host.width / 2:
                continue
            access = shapely.LineString([w.line.coords[endpoint], side])
            for sign, width in ((1, host.sidewalk_left), (-1, host.sidewalk_right)):
                if width > 0:
                    outer = host.line.buffer(sign * (host.edge(sign) + width), single_sided=True)
                    inner = host.line.buffer(sign * host.edge(sign), single_sided=True)
                    apron = access.buffer(w.width / 2, cap_style="flat") & (outer - inner)
                    if apron.area > .5:
                        accesses.append(apron)
    for group in (stone, concrete + accesses):
        region = paved.intersection(unary_union(group)) if group else Polygon()
        yield region
        if not region.is_empty:
            paved = paved.difference(region)
    yield paved


def cycle_refuges(roads, paths, walks, urban):
    """Fill a narrow gap only when a separate walk actually runs inside it."""
    if not urban or not walks:
        return []
    cycles = [p for p in paths if p.highway == "cycleway" and not p.unpaved]
    if not cycles:
        return []
    tree = shapely.STRtree([p.line for p in cycles])
    walk_tree = shapely.STRtree([p.line for p in walks])
    strips = []
    for w in roads:
        tags = w.feature.tags
        if w.unpaved or tags.get("layer", "0") != "0":
            continue
        for name, sign in (("left", 1), ("right", -1)):
            if tags.get("cycleway:" + name, tags.get("cycleway")) != "separate":
                continue
            edge = w.edge(sign)
            band = w.line.buffer(sign * (edge + 5), single_sided=True)
            for i in tree.query(band.buffer(4)):
                p = cycles[i]
                if p.feature.tags.get("layer", "0") != "0":
                    continue
                near = (band - w.line.buffer(edge)) & p.line.buffer(p.width / 2 + 5)
                for j in walk_tree.query(near):
                    walk = walks[j]
                    if walk.line.intersection(near).length < 8:
                        continue
                    strips.append((walk.line.buffer(2.5) & near) - p.line.buffer(p.width / 2))
    return strips
