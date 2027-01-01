"""Ritmo de oficinas sobre los tramos de fachada que deja libres el mapa."""

from dataclasses import dataclass
from math import atan2, degrees, isfinite

import numpy as np

from . import layers

MAX_PIERS = 80
MAX_RAILS = 48


def eligible(tags):
    kind = tags.get("building:part") or tags.get("building")
    return (kind in ("office", "offices") or
            kind in ("yes", "commercial", "skyscraper") and tags.get("building:use") == "office")


def finish(tags, photo):
    """Un paño de hormigón sin ventanas no representa la retícula de una oficina."""
    if not eligible(tags) or tags.get("mapgen:facade"):
        return None
    material = tags.get("building:facade:material") or tags.get("building:material")
    if material == "glass":
        return 0
    if material in ("concrete", "reinforced_concrete") and not (photo and photo.get("glass")):
        return 2
    return None


def tint(tags, colour):
    # COLOR_0 es lineal y modula un vidrio que ya es oscuro, no una superficie blanca.
    if layers.parse_colour(tags.get("building:colour") or tags.get("building:color")) is None:
        return colour
    return glass_multiplier(colour)


def glass_multiplier(colour):
    return np.minimum(1, colour / (np.array([100, 117, 127], dtype=np.float32) / 255) ** 2.2)


def _meters(tags, key, limit):
    try:
        value = float(tags.get("mapgen:office_" + key, 0))
    except (TypeError, ValueError):
        return 0
    return value if 0 < value <= limit else 0


def views(tags):
    """Normal exterior en grados desde el norte, longitud del frente y vanos."""
    result = []
    for entry in str(tags.get("mapgen:office_views", "")).split(",")[:32]:
        try:
            az, width, bays = entry.split(":")
            az, width, bays = float(az), float(width), int(bays)
        except ValueError:
            continue
        if 0 <= az < 360 and 1 <= bays <= 128 and 0.8 <= width / bays <= 12:
            result.append((az, width, bays))
    return result


def match(observations, azimuth, length):
    counts = {n for a, w, n in observations
              if abs((azimuth - a + 180) % 360 - 180) <= 10 and abs(w - length) <= 0.08 * length}
    return counts.pop() if len(counts) == 1 else None


def _pier(mesh, p, u, out, pitch, z, top, kind):
    if kind != "triangle":
        concrete = kind == "concrete"
        half = min(0.35, pitch * 0.08) if concrete else 0.065
        depth = 0.19 if concrete else 0.09
        tone = (0.68, 0.66, 0.61) if concrete else (0.10, 0.13, 0.16)
        layers.add_oriented_box(mesh, p + out * (depth - 0.01), u, half, depth, z, top, tone, bottom=True)
        return
    # La cara posterior queda contra el vidrio. Las dos caras cambian de luz con el rumbo.
    a, b, c = p - u * pitch * 0.28, p + out * min(0.9, pitch * 0.28), p + u * pitch * 0.28
    shade = (0.82, 0.81, 0.77)
    for x, y in ((a, b), (b, c)):
        dx, dy = (y - x) / np.linalg.norm(y - x)
        mesh.add([[*x, z], [*y, z], [*y, top], [*x, top]], [dy, -dx, 0], [0, 1, 2, 0, 2, 3], colors=shade)
    for h, sign in ((top, 1), (z, -1)):
        mesh.add([[*x, h] for x in (a, b, c)], [0, 0, sign], [0, 1, 2][::sign], colors=shade)


@dataclass
class Office:
    observations: list
    levels: int
    lobby: float
    screen: float
    pier: str
    hits: int = 0
    piers: int = 0
    rails: int = 0

    def bind(self, mesh, base, top):
        """La textura conserva todos los vanos aunque se agote el presupuesto de relieve."""
        def decorate(points, length, default):
            delta = points[-1] - points[0]
            straight = np.linalg.norm(delta) >= 0.97 * length
            az = degrees(atan2(delta[1], -delta[0]))
            seen = match(self.observations, az, length) if straight else None
            self.hits += int(seen is not None)
            bays = seen or default
            pitch = length / bays
            distances = np.linalg.norm(np.diff(points, axis=0), axis=1)
            ends = distances.cumsum()
            if self.screen:
                for a, b, span in zip(points, points[1:], distances):
                    if span < 0.5 or self.rails + 3 > MAX_RAILS:
                        continue
                    u = (b - a) / span
                    out = np.array([u[1], -u[0]])
                    for fraction in (0.0, 0.5, 1.0):
                        h = top - 0.24 - (self.screen - 0.48) * fraction
                        layers.add_oriented_box(mesh, (a + b) / 2 + out * 0.12, u, span / 2, 0.14,
                                                h - 0.22, h + 0.22, (0.32, 0.41, 0.47), bottom=True)
                        self.rails += 1
            if (self.pier and straight and (seen or not self.observations)
                    and self.piers + bays - 1 <= MAX_PIERS):
                for j in range(1, bays):
                    i = int(np.searchsorted(ends, pitch * j))
                    if distances[i] < 0.01:
                        continue
                    u = (points[i + 1] - points[i]) / distances[i]
                    p = points[i + 1] - u * (ends[i] - pitch * j)
                    _pier(mesh, p, u, np.array([u[1], -u[0]]), pitch, base, top, self.pier)
                    self.piers += 1
            return bays
        return decorate


def plan(tags, height, roof_details=True):
    if not eligible(tags) or height < 8 or not isfinite(height):
        return None
    try:
        levels = int(tags.get("building:levels", ""))
    except (ValueError, TypeError):
        levels = 0
    if not (2 <= levels <= 200 and 2 <= height / levels <= 8) or tags.get("mapgen:floor_height"):
        levels = 0
    lobby = _meters(tags, "lobby", min(25, height / 3))
    screen = _meters(tags, "screen", min(40, height / 4)) if roof_details else 0
    pier = tags.get("mapgen:office_pier", "")
    if not pier and tags.get("mapgen:facade") == "grid":
        pier = "concrete"
    return Office(views(tags), levels, lobby if lobby >= 2 else 0, screen if screen >= 2 else 0,
                  pier if pier in ("triangle", "metal", "concrete") else "")
