"""Exterior-only hospital details. Never locate a door from roads or emergency=yes."""

import io
import math
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw
from shapely.geometry import Polygon

from . import civic, iconic, layers, textures


def module(tags, height, estimated):
    levels = layers.parse_length(tags.get("building:levels"))
    known = levels and 1 <= levels <= 100 and levels == int(levels)
    floors = int(levels) if known else estimated
    if not 2.3 <= height / floors <= 6:
        return None
    pattern = tags.get("mapgen:ward_windows")
    if pattern not in ("ribbon", "paired"):
        clinic = "clinic" in (tags.get("building"), tags.get("amenity"), tags.get("healthcare"))
        pattern = "paired" if clinic or floors <= 4 else "ribbon"
    return pattern, height / floors, "mapped" if known else "estimated"


@lru_cache(maxsize=2)
def sheet(pattern):
    """Shared 4×4 facade atlas for layers.add_walls (also handles courtyard rings)."""
    image = Image.new("RGB", (128 * textures.FACADE_BAYS, 128 * textures.FACADE_FLOORS), "#f6f5f1")
    draw = ImageDraw.Draw(image)
    paired = pattern == "paired"
    inset = 23 if paired else 10
    for row in range(textures.FACADE_FLOORS):
        for column in range(textures.FACADE_BAYS):
            x, y = column * 128, row * 128
            draw.line((x, y, x, y + 127), "#dedbd5")
            draw.rectangle((x, y + 11, x + 127, y + 14), "#c4c2bd")
            if not paired:
                draw.rectangle((x, y + 28, x + 127, y + 97), "#607881")
                draw.rectangle((x, y + 99, x + 127, y + 105), "#b3c5c9")
            left, right = x + inset, x + 127 - inset
            draw.rectangle((left - 3, y + 27, right + 3, y + 98), "#35424d")
            for k, (a, b) in enumerate(((left, x + 62), (x + 66, right))):
                draw.rectangle((a, y + 30, b, y + 94), "#638493")
                draw.rectangle((a, y + 68, b, y + 94), "#445e70")
                shade = (row * 7 + column * 3 + k) % 6
                if shade < 3:
                    draw.rectangle((a, y + 30, b, y + 40 + 13 * shade), "#bbc6c4")
            draw.line((x + 64, y + 29, x + 64, y + 96), "#d7dedf", 2)
            draw.line((left, y + 50, right, y + 50), "#d7dedf", 2)
            draw.line((left - 4, y + 100, right + 4, y + 100), "#ffffff", 3)
    data = io.BytesIO()
    image.save(data, "PNG")
    return data.getvalue()


def exterior(tags, poly, ref, top, blind, vacant):
    """Match an explicitly documented public exterior to one unambiguous wall."""
    pieces = iconic.Pieces()
    atrium(pieces, tags, poly, ref, top, blind)
    occupied = []
    for role in ("public", "ambulance"):
        value = tags.get("mapgen:canopy:" + role)
        if not value:
            continue
        try:
            bearing, offset, width, depth, clearance = map(float, value.split(","))
        except (AttributeError, ValueError):
            continue
        if not (0 <= bearing < 360 and 0 < offset < 1 and 3 <= width <= 15
                and 1 <= depth <= 7 and 2.6 <= clearance <= min(5, top - ref - .4)):
            continue
        direction = np.array([math.sin(math.radians(bearing)), math.cos(math.radians(bearing))])
        matches = [face for face in civic.faces(poly) if face[3] @ direction > .996
                   and min(offset, 1 - offset) * face[4] >= width / 2 + .1]
        if len(matches) != 1:
            continue
        a, b, axis, normal, length = matches[0]
        if blind and blind(a, b):
            continue
        mid = a + axis * length * offset
        side = axis * width / 2
        footprint = Polygon([mid + sign * side + d * normal for sign, d in
                             ((-1, .01), (1, .01), (1, depth), (-1, depth))])
        if poly.intersects(footprint) or not vacant(footprint) or any(footprint.intersects(p) for p in occupied):
            continue
        occupied.append(footprint)
        z = ref + clearance
        layers.add_oriented_box(pieces.trim, mid + normal * depth / 2, axis,
                                width / 2, depth / 2, z, z + .25, iconic.STONE, bottom=True)
        for sign in (-1, 1):
            post = mid + sign * side * .88 + normal * (depth - .25)
            layers.add_oriented_box(pieces.trim, post, axis, .09, .09, ref, z, iconic.STEEL)
        if role == "public":
            for sign in (-1, 1):
                l = mid + axis * sign * .04 + normal * .06
                r = l + axis * sign * 1.08
                if sign < 0:
                    l, r = r, l
                iconic.quad(pieces.glass, [[*l, ref], [*r, ref], [*r, ref + 2.4], [*l, ref + 2.4]],
                            [.07, .16, .22])
        colour = layers.parse_colour(tags.get("mapgen:fascia:" + role))
        if colour is not None:
            l, r = mid - side + normal * (depth + .02), mid + side + normal * (depth + .02)
            iconic.quad(pieces.trim, [[*l, z], [*r, z], [*r, z + .25], [*l, z + .25]], colour)
        pieces.count("hospital_canopy_" + role)
    return pieces


def atrium(pieces, tags, poly, ref, top, blind):
    """Approximate the visible glazing only. Never cut into the building."""
    try:
        bearing, upper = map(int, tags["mapgen:atrium"].split(","))
        levels = int(tags["building:levels"])
    except (KeyError, ValueError, AttributeError, TypeError):
        return
    if not (0 <= bearing < 360 and 1 <= upper <= min(10, levels) and 2.3 <= (top - ref) / levels <= 6):
        return
    direction = np.array([math.sin(math.radians(bearing)), math.cos(math.radians(bearing))])
    matches = [face for face in civic.faces(poly) if face[3] @ direction > .996 and face[4] >= 8]
    if len(matches) != 1:
        return
    a, b, axis, normal, length = matches[0]
    if blind and blind(a, b):
        return
    low = top - upper * (top - ref) / levels
    high = top - .2
    left, right = a + .08 * normal, b + .08 * normal
    iconic.quad(pieces.glass, [[*left, low], [*right, low], [*right, high], [*left, high]],
                [.065, .18, .24])
    for distance in np.linspace(.1, length - .1, min(40, round(length / 2.6) + 1)):
        layers.add_oriented_box(pieces.trim, a + distance * axis + .14 * normal, axis,
                                .065, .06, low, high, iconic.STEEL)
    for z in np.linspace(low, high - .09, 2 * upper + 1):
        layers.add_oriented_box(pieces.trim, (a + b) / 2 + .11 * normal, axis,
                                length / 2, .03, z, z + .09, iconic.STEEL)
    pieces.count("hospital_atrium")


@lru_cache(maxsize=4)
def finish(pattern, night):
    image = sheet(pattern)
    kwargs = dict(image=image, image_mime="image/png", repeat=True)
    if night:
        kwargs.update(emissive=(1., 1., 1.), emissive_image=textures.window_glow(image, light="cool"))
    return kwargs


def can_estimate(tags):
    """Avoid overwriting a distinctive mapped cladding or an explicit window absence."""
    material = tags.get("building:facade:material") or tags.get("building:material")
    return material in (None, "plaster", "stucco", "concrete") and tags.get("window") != "no"
