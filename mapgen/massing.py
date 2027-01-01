"""Envolvente escalonada de sólidos verticales en coordenadas locales, en metros."""
from dataclasses import dataclass
from math import isfinite

import numpy as np
import shapely
from shapely.geometry import Polygon

from . import layers, massing_roofs
from .osm import parse_length


@dataclass(frozen=True)
class Solid:
    footprint: object
    bottom: float
    top: float


@dataclass
class Plan:
    bands: list[Solid]
    source: str
    pitch: float
    count: int
    roof_parts: tuple = ()
    osm_max: float | None = None
    observation: dict | None = None
    lookout: Solid | None = None
    wall_colour: str | None = None
    height_sources: tuple = ()

    def report(self, osm_id):
        return dict(id=osm_id, source=self.source, parts=self.count, height_m=self.bands[-1].top,
                    module_estimate_m=self.pitch, footprint_source="osm", osm_height_m=self.osm_max,
                    height_definition=("roof_agl" if self.observation["upper_verified"] else "mixed_estimate")
                    if self.observation else "osm_envelope",
                    roof_observation=self.observation, tip_m=None, crown="unknown",
                    shared_part_colour=self.wall_colour, part_heights=list(self.height_sources),
                    estimated_guardrail=self.lookout is not None, part_finishes=len(self.roof_parts),
                    volume_m3=sum(b.footprint.area * (b.top - b.bottom) for b in self.bands),
                    sections=[dict(bottom=b.bottom, top=b.top, area_m2=b.footprint.area,
                                   bodies=len(layers.polygons_of(b.footprint))) for b in self.bands])


def envelope(outline, solids, maximum=None):
    """Unión por cortes horizontales. Un vacío bajo un ala se conserva incluso al ras del suelo."""
    if (not solids or len(solids) > 64 or outline.is_empty or not outline.is_valid
            or (maximum is not None and not isfinite(maximum))):
        return []
    for s in solids:
        if (not isfinite(s.top) or not 0 <= s.bottom < s.top or s.footprint.is_empty
                or not s.footprint.is_valid or s.footprint.geom_type not in ("Polygon", "MultiPolygon")
                or not outline.covers(s.footprint) or (maximum is not None and s.top > maximum + .001)):
            return []
    # Ninguna porción de la planta se inventa para completar un mapa parcial.
    if outline.difference(shapely.union_all([s.footprint for s in solids])).area > .01:
        return []
    zs = sorted({v for s in solids for v in (s.bottom, s.top)})
    bands = []
    if zs[0] != 0 or len(zs) > 33:
        return []
    for lo, hi in zip(zs, zs[1:]):
        geom = shapely.union_all([s.footprint for s in solids if s.bottom <= lo and s.top >= hi])
        if geom.is_empty:
            return []
        if bands and geom.equals(bands[-1].footprint):
            bands[-1] = Solid(geom, bands[-1].bottom, hi)
        else:
            bands.append(Solid(geom, lo, hi))
    return bands


def _height(tags):
    return parse_length(tags.get("height")) or parse_length(tags.get("building:height"))


def _levels(tags):
    return parse_length(tags.get("building:levels")) or 0


def from_parts(parent, parts, surveys=(), views=()):
    tags = parent.tags
    maximum = _height(tags)
    if maximum is None and ("height" in tags or "building:height" in tags):
        return None
    levels = max((_levels(p.tags) for p in parts), default=0)
    pitch = layers.LEVEL_HEIGHT
    inferred = False
    if levels and maximum:
        # Calibrar solo si los niveles cubren la cima, o hay un recuento en el contorno.
        total = max(levels, _levels(tags))
        if _levels(tags) or all(not _height(p.tags) for p in parts):
            pitch = maximum / total
    # Alturas de fachada por planta observadas en las partes (el conteo nunca cambia la cota métrica).
    ratios = [_height(p.tags) / _levels(p.tags) for p in parts if _height(p.tags) and _levels(p.tags)]
    if ratios and all(_height(p.tags) for p in parts) and not any(p.tags.get("building:min_level") for p in parts):
        pitch = float(np.median(ratios))
    if not 2 <= pitch <= 6:
        return None
    solids = []
    for p in parts:
        t = p.tags
        if (t.get("roof:shape", "flat") != "flat" or t.get("roof:height") or t.get("building:part") in ("roof", "steps", "no")
                or any(k.startswith("mapgen:") for k in t)):
            return None
        top = _height(t)
        if top is None:
            if "height" in t or "building:height" in t or not 0 < _levels(t) <= 250:
                return None
            top = pitch * _levels(t)
            inferred = True
        bottom = parse_length(t.get("min_height"))
        if bottom is None:
            minimum = parse_length(t.get("building:min_level"))
            if ("min_height" in t or "building:min_level" in t) and minimum is None:
                return None
            bottom = (minimum or 0) * pitch
            inferred |= bool(minimum)
        solids.append(Solid(p.geom, bottom, top))
    if not solids or (maximum and abs(max(s.top for s in solids) - maximum) > .001):
        return None
    origins = [massing_roofs.height_origin(p.tags) for p in parts]
    provenance = tuple(dict(id=p.osm_id, origin=o, height_m=s.top)
                       for p, o, s in zip(parts, origins, solids))
    reading = None
    if surveys and massing_roofs.height_origin(tags) != "measured":
        linked = [(i, j) for j, child in enumerate(parts) if "min_height" not in child.tags
                  and "building:min_level" in child.tags for i, support in enumerate(parts)
                  if origins[i] == origins[j] == "levels_estimate"
                  and solids[i].top == solids[j].bottom and support.geom.covers(child.geom)]
        solids, reading = massing_roofs.reconcile(
            solids, surveys, all(o == "levels_estimate" for o in origins), origins, uncapped=maximum is None,
            linked=linked)
    bands = envelope(parent.geom, solids, maximum)
    if len(bands) < 2:
        return None
    if reading and levels and any(_levels(p.tags) == levels and s.top == bands[-1].top
                                  for p, s in zip(parts, solids)):
        pitch = bands[-1].top / max(levels, _levels(tags))
    finishes = tuple((s, p.tags) for s, p in zip(solids, parts)
                     if p.tags.get("roof:material") or p.tags.get("roof:colour"))
    lookout = next((s for point, level in views for s, part in zip(solids, parts)
                    if level and (maximum is None or s.top + 1.13 <= maximum)
                    and abs(_levels(part.tags) - level) <= 1 and s.footprint.contains(point)
                    and s.top >= bands[-1].top * .9 and not any(
                        q.top > s.top and q.footprint.intersection(s.footprint).area > .01 for q in solids)), None)
    colours = {p.tags.get("building:colour") or p.tags.get("building:color") for p in parts}
    shared = colours.pop() if len(colours) == 1 else None
    return Plan(bands, "osm_levels_estimated" if inferred else "osm_heights", pitch, len(parts),
                finishes, maximum, reading, lookout, shared, provenance)


def collect(features, area, surveys=(), views=()):
    parts = [f for f in features if f.kind == "building_part"]
    if len(parts) < 2:
        return features, {}
    tree = shapely.STRtree([p.geom for p in parts])
    parents = [f for f in features if f.kind == "building"]
    owners = shapely.STRtree([p.geom for p in parents])
    tracks = shapely.STRtree([p.geom for p in features if p.kind == "rail" and p.tags.get("tunnel") != "yes"])
    used, plans = set(), {}
    for f in parents:
        t = f.tags
        if (f.geom.geom_type != "Polygon" or not area.covers(f.geom)
                or t.get("roof:shape", "flat") != "flat" or t.get("roof:height") or t.get("min_height") or t.get("building:min_level")
                or t.get("building") not in ("yes", "commercial", "office", "retail", "apartments", "residential",
                                             "industrial", "hotel", "warehouse", "skyscraper", "dormitory")
                or any(k.startswith("mapgen:") for k in t)
                or t.get("amenity") or t.get("shop") or t.get("religion")):
            continue
        ids = tree.query(f.geom, predicate="covers")
        if not 2 <= len(ids) <= 64 or len(tracks.query(f.geom.buffer(layers.TRACK_STRIP), predicate="intersects")):
            continue
        # Rechazar un cruce de medianera o un segundo propietario de la misma parte.
        if any(f.geom.intersection(parents[i].geom).area > .01 for i in owners.query(f.geom) if parents[i] is not f):
            continue
        if any(f.geom.intersection(parts[i].geom).area > .01 for i in tree.query(f.geom) if i not in ids):
            continue
        children = [parts[i] for i in sorted(ids)]
        plan = from_parts(f, children, surveys, views)
        if plan:
            plans[id(f.geom)] = plan  # typology.classify puede reemplazar las etiquetas de f
            used.update(map(id, children))
    return [f for f in features if id(f) not in used], plans


def build(plan, feat, base, ref, walls, roofs, style, colour, uv, tint, finish=None):
    """Solo superficies expuestas, con un mismo sistema UV para todas las terrazas."""
    empty = Polygon()
    for i, b in enumerate(plan.bands):
        above = plan.bands[i + 1].footprint if i + 1 < len(plan.bands) else empty
        low = base if i == 0 else ref + b.bottom
        for poly in layers.polygons_of(b.footprint, 0):
            layers.add_walls(walls, poly, low, ref + b.top, ref + b.bottom, colour, feat.osm_id, style,
                             level_height=plan.pitch)
        exposed = b.footprint.difference(above)
        if finish:
            for solid, tags in plan.roof_parts:
                if solid.top != b.top:
                    continue
                surface = exposed.intersection(solid.footprint)
                if surface.area < .01:
                    continue
                target, projection, tone = finish(tags)
                for poly in layers.polygons_of(surface, 0):
                    layers.add_flat_roof(target, poly, ref + b.top, projection, tone)
                exposed = exposed.difference(surface)
        for poly in layers.polygons_of(exposed, 0):
            layers.add_flat_roof(roofs, poly, ref + b.top, uv, tint, wear=True)
        if i:
            for poly in layers.polygons_of(b.footprint.difference(plan.bands[i - 1].footprint), 0):
                vertices, indices = layers.triangulate(poly)
                if len(indices):
                    roofs.add(np.column_stack([vertices, np.full(len(vertices), low)]), (0, 0, -1),
                              indices.reshape(-1, 3)[:, ::-1].ravel(), uv(vertices), tint)
