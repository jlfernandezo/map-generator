"""Material synthesis in metres, independent of the mesh and of geographic IDs."""
from __future__ import annotations

import functools
import io
import zlib

import numpy as np
from PIL import Image

from . import catalog, textures


def terminal_material(tags):
    """Infer hardstanding only for an explicit container yard. Surface wins."""
    container = tags.get("man_made") == "container_terminal" or (
        tags.get("industrial") == "port" and tags.get("cargo") in ("container", "containers"))
    if not container:
        return None
    surface = tags.get("surface")
    if not surface or surface in ("concrete", "concrete:plates"):
        return "concrete"
    from .osm import _SURFACES
    return _SURFACES.get(surface)


def lattice(x, y, seed):
    # Aperiodic integer-cell values. Overflow is the intended uint32 wrap.
    n = np.floor(x).astype("i4").astype("u4") * np.uint32(2654435761)
    n = n + np.floor(y).astype("i4").astype("u4") * np.uint32(2246822519) + np.uint32(seed)
    n ^= n >> 16
    n *= np.uint32(2246822519)
    n ^= n >> 13
    return (n & 65535).astype("f") / 32768 - 1


def field(x, y, seed):
    a = x - np.floor(x)
    b = y - np.floor(y)
    a, b = a*a*(3-2*a), b*b*(3-2*b)
    return ((1-b) * ((1-a)*lattice(x, y, seed) + a*lattice(x+1, y, seed))
            + b * ((1-a)*lattice(x, y+1, seed) + a*lattice(x+1, y+1, seed)))


# Physical repeats of the generated tiles. The library has its own dimensions.
SPANS = {"paved": 6., "concrete": 10.4, "rock": 9., "gravel": 4., "sidewalk": 2.}


def wear(tags):
    """Relative variation, using reported condition before dated resurfacing."""
    condition = {"excellent": .25, "good": .6, "intermediate": 1.1, "bad": 1.4,
                 "very_bad": 1.6}.get(tags.get("smoothness"))
    if condition is not None:
        return condition
    # Use elapsed time only when both endpoints are documented. The opening
    # date of a terminal is not the age of the slabs. Never use today's date.
    try:
        start = int(tags["surface:date"][:4])
        checked = int(tags["check_date"][:4])
    except (KeyError, TypeError, ValueError):
        return 1.
    return min(1.5, .35 + .06 * (checked-start)) if 1800 <= start <= checked <= 2200 else 1.


def panels(name, x, y, cloud, grit, rng):
    """Metric rows with offset pours, patchy joints and mineral inclusions."""
    concrete = name == "concrete"
    span = SPANS[name]
    rows = {"concrete": 2, "sidewalk": 4, "paved": 8}[name]
    pitch = span / rows
    row = (y * rows).astype(int)
    # Stagger varied courses by a fraction of a slab. Endpoints wrap at
    # the same material boundary, even when the column counts differ.
    count = np.full(rows, rows)
    if not concrete:
        count[1::3] -= 1
    offset = rng.uniform(-.09, .09, rows)
    offset[1::2] += .19 if concrete else .5
    u = x * count[row] + offset[row]
    v = y * rows
    col = np.floor(u).astype(int) % count[row]
    joint = np.minimum(abs(u - np.rint(u)) * span / count[row], abs(v - np.rint(v)) * pitch)
    width = (.025 if concrete else .005) * np.clip(.95 + cloud*.8 + grit*.1, .3, 1.7)
    aa = span / len(x)
    seam = np.clip((width + .63*aa - joint) / aa, 0., 1.)
    shade = rng.normal(0, 5, (rows, rows))[row, col]
    variation = textures._noise(rng, len(x), 1., 7)
    pores = np.maximum(0, grit + variation - 1.32)
    value = 152 + shade + 17*cloud + 10*variation + grit*4 - seam*48 - pores*17
    # Small worn shoulders. Avoid drawing regular tyre pairs in every tile.
    edge = np.clip(1 - joint / (.14 if concrete else .025), 0., 1.)
    chips = edge * np.maximum(0, variation + grit*.24 - .15)
    value -= chips*39
    relief = 123 + 4*variation - 33*seam - chips*25 - pores*13
    return value[..., None] * [1.03, 1., .95], relief


def mineral(x, y, pixel, detail=True, weathering=1.):
    """Uneven pours, saw cuts, aggregate, stains and broken wheel paths."""
    weather = field(x / 8, y / 8, 43)
    grit = lattice(x / pixel, y / pixel, 511)
    u, v = x / 5.6, y / 4.8
    age = lattice(u, v, 32)
    distance = np.minimum(abs(u - np.rint(u))*5.6, abs(v - np.rint(v))*4.8)
    joint = np.clip(1 - distance / max(.035, pixel), 0, 1)
    patches = field(x / 1.6, y / 1.6, 98)
    stain = np.maximum(0, patches + .6*weather + .21*grit - .39)
    shade = 139 + weather*15 + patches*9 + age*11 + grit*11 - joint*34 - stain*34
    if detail:
        # Broken pairs of rubber streaks. They are discolouration, never markings.
        offset = (y + .4 * np.sin(x / 8) + .14 * weather + 5) % 10 - 5
        tread = np.clip(1. - abs(abs(offset) - 1.25) / .55, 0, 1)
        shade -= tread * np.maximum(0., field(x/13, y/5, 313) + .3) * 26
        shade -= np.maximum(0., field(x/.7, y/.7, 214) + .32*grit - .58) * 50
    # Occasional resurfaced panels at yard scale, never a repeated decal.
    repair = (lattice(u, v, 109) > .87) * (10 + weather*5)
    shade = 140 + weather*9 + weathering*(shade - 139 - weather*9 + repair)
    return shade[..., None] * [1.035, 1.007, .965]


def yard(image, geom, bounds, detail, classes, pad, weathering=1.):
    """Paint at pixel centres in a frame shared across all affected chunks."""
    from .ground import Painter, INDEX
    painter = Painter(*bounds, image.width)
    painter.polygon(geom, 1, restore=0)
    # Respect smaller mapped surfaces and the sea inside the terminal.
    n = image.width + 2*pad
    mapping = ((np.arange(image.width)+pad+.5)*len(classes)/n).astype(int)
    valid = classes[np.ix_(mapping, mapping)] == INDEX["concrete"]
    rows, cols = np.nonzero(painter.array() & valid)
    if not len(rows):
        return
    ring = np.asarray(geom.minimum_rotated_rectangle.exterior.coords)
    edges = np.diff(ring, axis=0)
    axis = edges[np.argmax(np.linalg.norm(edges, axis=1))]
    dx, dy = axis / np.linalg.norm(axis)
    px = (bounds[2] - bounds[0]) / image.width
    data = np.asarray(image).copy()
    for k in range(0, len(rows), 131072):
        r, c = rows[k:k+131072], cols[k:k+131072]
        x, y = bounds[0] + (c+.5)*px, bounds[3] - (r+.5)*px
        tile = mineral(x*dx + y*dy, -x*dy + y*dx, px, detail, weathering)
        data[r, c] = np.clip(.22*data[r, c] + .78*tile, 0, 255)
    image.paste(Image.fromarray(data))


@functools.lru_cache(maxsize=24)
def fallback(name, size=512):
    """Tileable albedo and matching relief. No photographed detail."""
    rng = np.random.default_rng(zlib.crc32(name.encode()))
    y, x = np.indices((size, size), dtype="f") / size
    cloud = textures._noise(rng, size, 1., 6).astype("f")
    grit = rng.standard_normal((size, size)).astype("f")
    bump = 120 + 7*cloud + 3*grit
    if name == "asphalt":
        chips = np.maximum(0, grit - .95)
        shade = 64 + 21*cloud + grit*6 + chips*18
        rgb = shade[..., None] * [.99, .995, 1.02]
        bump += chips * 15
    elif name in ("concrete", "sidewalk", "paved"):
        rgb, bump = panels(name, x, y, cloud, grit, rng)
    else:
        rgb = textures.ground_tile(name, size).copy()
        if name in ("gravel", "rock", "dirt"):
            # Periodic Voronoi cells with recessed, irregular joints.
            count = {"rock": 15, "gravel": 95, "dirt": 120}[name]
            centres = rng.uniform(.08, .92, (count, count, 2)).astype("f")
            first, second = np.full_like(x, 9), np.full_like(x, 9)
            ux, uy = x*count, y*count
            for j in (-1, 0, 1):
                for i in (-1, 0, 1):
                    a, b = ux.astype(int)+i, uy.astype(int)+j
                    p = centres[b % count, a % count]
                    d = (ux-a-p[:,:,0])**2 + (uy-b-p[:,:,1])**2
                    second = np.minimum(second, np.maximum(first,d))
                    first = np.minimum(first,d)
            face = np.clip((second-first)*5, 0, 1) - .62
            factor = 12 if name == "dirt" else 44
            rgb += (face * factor)[...,None]
            bump += face * factor
        elif name in ("grass", "forest", "scrub"):
            blades = (grit + np.roll(grit, 1, axis=0) + np.roll(grit, (2,1), axis=(0,1))) * 4
            rgb += blades[...,None]
            # Short directional fibres at lawn scale.
            from PIL import ImageDraw
            fibres = Image.new("L", (size,size), 128)
            draw = ImageDraw.Draw(fibres)
            for _ in range(size*28):
                a, b = rng.integers(0, size, 2)
                draw.line((a,b,a+rng.integers(-2,3),b-rng.integers(1,5)), int(rng.integers(83,173)))
            rgb += (np.asarray(fibres, dtype="f") - 128)[...,None]
            bump += blades
    rough = np.clip(222 + cloud * 19 + grit * 4, 155, 252)
    orm = np.stack([np.clip(252 + (bump-120)*.55, 180, 255), rough, np.zeros_like(rough)], axis=2)
    # Roughness and occlusion vary slowly here. Preserve the detail budget
    # for full resolution albedo and normal. Never resample supplied PBR.
    if size > 128:
        small = max(128, size//4)
        orm = np.asarray(Image.fromarray(orm.astype("uint8")).resize((small, small), Image.Resampling.BOX))
    return dict(image=textures._encode(rgb, 93), normal_image=catalog.normal_from_height(bump, .95),
                orm_image=textures._encode(orm), repeat=True, roughness=1.0)


def catalog_tile(name, library, pixel):
    """Low-pass the real material before sampling the geographic colour map."""
    tex = library.get(name)
    if tex is None:
        return None
    side = max(2, min(1024, round(tex.size_m / pixel)))
    with Image.open(io.BytesIO(tex.color)) as image:
        return np.asarray(image.convert("RGB").resize((side, side), Image.Resampling.LANCZOS), dtype="f")


def detail_faces(mesh, base, classes, pad, image, get_material, enabled, feather):
    """Reuse the exact terrain triangles. Mixed edges retain the painted map."""
    from .ground import CLASSES
    from .gltf import MeshBuilder
    if mesh.empty:
        return [(mesh, base)]
    xyz, normal, uv, tint, indices = mesh.arrays()
    faces = indices.reshape(-1, 3)
    n = len(classes)
    ij = np.clip(((uv * image.width + pad) * n / (image.width+2*pad)).astype(int), 1, n-2)
    col, row = ij.T
    labels = classes[row, col]
    # Require a margin around each vertex and an interior sample. Avoid
    # converting sparse fragments or blending a detail map across an edge.
    clean = np.ones(len(xyz), bool)
    for dx, dy in ((0,-1), (0,1), (-1,0), (1,0)):
        clean &= classes[row+dy, col+dx] == labels
    cx, cy = ij[faces].mean(axis=1).astype(int).T
    middle = classes[cy,cx]
    keep = (clean[faces] & (labels[faces] == middle[:, None])).all(axis=1)
    left = np.ones(len(faces), bool)
    out = []
    pixels = np.asarray(image)
    for index in np.unique(middle[keep]):
        name = CLASSES[index]
        if name not in enabled:
            continue
        select = keep & (middle == index)
        if select.sum() < 12:
            continue
        mat, span, mean = get_material(name)
        if not span or span <= 0 or not np.isfinite(span):
            continue
        # Only feather *inside* the natural patch. Keep opaque terrain and
        # collision intact beneath the translucent outer ring. No spill onto
        # adjacent mapped surfaces or water.
        if name in ("grass", "gravel", "dirt", "rock"):
            inner = np.ones(len(xyz), bool)
            inner[faces[~select]] = False
            ring = select & ~inner[faces].all(axis=1) & inner[faces].any(axis=1)
            if ring.any():
                ids, remap = np.unique(faces[ring].ravel(), return_inverse=True)
                uu, vv = np.clip((uv[ids] * image.width).astype(int), 0, image.width-1).T
                tone = np.clip((pixels[vv,uu] / np.maximum(1, mean))**1.8, .45, 1.)
                rgba = np.column_stack((tint[ids]*tone, inner[ids]))
                fringe = MeshBuilder()
                fringe.add(xyz[ids] + [0., 0., .006], normal[ids], remap, xyz[ids,:2]/span, rgba)
                feather(fringe, name)
            select &= inner[faces].all(axis=1)
            if not select.any():
                continue
        chosen, local = np.unique(faces[select].ravel(), return_inverse=True)
        uu, vv = np.clip((uv[chosen] * image.width).astype(int), 0, image.width-1).T
        tone = np.clip((pixels[vv,uu] / np.maximum(1, mean))**1.8, .45, 1.)
        part = MeshBuilder()
        part.add(xyz[chosen], normal[chosen], local, xyz[chosen,:2]/span, tint[chosen]*tone)
        out.append((part, mat))
        left[select] = False
    if left.all():
        return [(mesh, base)]
    if left.any():
        chosen, local = np.unique(faces[left].ravel(), return_inverse=True)
        part = MeshBuilder()
        part.add(xyz[chosen], normal[chosen], local, uv[chosen], tint[chosen])
        out.insert(0, (part, base))
    return out



def batch(prims, base, groups, cx, cy, block):
    """Keep the colour map local. Group repeating opaque surfaces spatially."""
    from .gltf import MeshBuilder
    local = []
    for mesh, mat in prims:
        # Preserve frustum and shadow culling for large uninterrupted patches.
        if mat == base or mesh.triangle_count > 4096:
            local.append((mesh, mat))
            continue
        key = (cx // block, cy // block, mat)
        if key not in groups:
            groups[key] = MeshBuilder()
        xyz, normals, uv, tint, faces = mesh.arrays()
        groups[key].add(xyz, normals, faces, uv, tint)
    return local
