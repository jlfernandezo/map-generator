"""Optional local LoD2 solids. Source XY stays georeferenced, Z is relative to source ground."""
from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import shapely

from . import layers

MAX_TRIANGLES = 2000
SCENE_BUDGET = 100000
KINDS = {"GroundSurface", "RoofSurface", "WallSurface"}


@dataclass
class Solid:
    identifier: str
    footprint: shapely.Polygon
    triangles: np.ndarray
    roof: np.ndarray
    wall: np.ndarray
    height: float
    volume: float
    ground: float
    lod: str


def source_crs(crs):
    from pyproj import CRS

    # AdV identifier for ETRS89 UTM and DHHN2016 heights in metres.
    if crs == "urn:adv:crs:ETRS89_UTM32*DE_DHHN2016_NH":
        crs = "EPSG:25832+7837"
    return CRS.from_user_input(crs)


def _projection(crs, proj):
    from pyproj import Transformer

    source = source_crs(crs)
    if not source.is_projected or any(axis.unit_conversion_factor != 1 for axis in source.axis_info):
        raise ValueError("metric_projected_crs_required")
    xy = source.to_2d()
    transform = Transformer.from_crs(xy, 4326, always_xy=True)

    def local(points):
        lon, lat = transform.transform(points[:, 0], points[:, 1], errcheck=True)
        return np.column_stack((*proj.to_local(lat, lon), points[:, 2]))

    return local


def _json_faces(obj, vertices):
    geom = max((g for g in obj.get("geometry", []) if g["type"] == "Solid" and
                2 <= float(g["lod"]) < 3), key=lambda g: float(g["lod"]), default=None)
    if not geom or len(geom["boundaries"]) != 1:
        raise ValueError("unsupported_solid")
    sem = geom["semantics"]
    faces = []
    for rings, code in zip(geom["boundaries"][0], sem["values"][0], strict=True):
        if not isinstance(code, int) or code < 0:
            raise ValueError("unknown_surface")
        kind = sem["surfaces"][code]["type"]
        if any(not isinstance(i, int) or i < 0 for ring in rings for i in ring):
            raise ValueError("invalid_index")
        faces.append((kind, [vertices[ring] for ring in rings]))
    return str(geom["lod"]), faces


def _cityjson(path, report):
    doc = json.loads(path.read_text(encoding="utf-8"))
    root = doc["metadata"] if doc.get("type") == "FeatureCollection" else doc
    report["crs"] = root["metadata"]["referenceSystem"]
    transform = root.get("transform", {})
    scale = np.array(transform.get("scale", [1] * 3), float)
    translate = np.array(transform.get("translate", [0] * 3), float)
    if scale.shape != (3,) or translate.shape != (3,) or not np.all(scale > 0):
        raise ValueError("invalid_transform")
    for item in doc.get("features", [doc]):
        vertices = np.asarray(item["vertices"], float) * scale + translate
        objects = item["CityObjects"]
        for key, obj in objects.items():
            if obj.get("type") != "Building":
                continue
            try:
                attrs = obj.get("attributes", {})
                if attrs.get("b3_kwaliteitsindicator") is False or attrs.get("b3_pw_onvoldoende"):
                    raise ValueError("source_quality")
                children = [objects[k] for k in obj.get("children", []) if objects[k]["type"] == "BuildingPart"]
                if len(children) > 1:
                    raise ValueError("multipart")
                lod, faces = _json_faces(children[0] if children else obj, vertices)
                yield key, lod, faces
            except (KeyError, TypeError, ValueError, IndexError) as exc:
                _reject(report, exc)


def _gml_rings(polygon):
    rings = []
    for ring in polygon.findall(".//{*}LinearRing"):
        points = np.asarray(ring.findtext("{*}posList").split(), float).reshape(-1, 3)
        if not np.array_equal(points[0], points[-1]):
            raise ValueError("open_ring")
        rings.append(points[:-1])
    return rings


def _citygml(path, report):
    from defusedxml.ElementTree import iterparse

    for _, element in iterparse(path):
        name = element.tag.split("}")[-1]
        if name == "Envelope" and "srsName" in element.attrib:
            report.setdefault("crs", element.attrib["srsName"])
            if report["crs"] != element.attrib["srsName"]:
                raise ValueError("mixed_crs")
        if name != "Building":
            continue
        try:
            if element.find(".//{*}BuildingPart") is not None:
                raise ValueError("multipart")
            key = element.attrib["{http://www.opengis.net/gml}id"]
            faces = []
            for node in element.iter():
                if node.get("srsName", report["crs"]) != report["crs"] or node.get("srsDimension", "3") != "3":
                    raise ValueError("mixed_crs")
            # Some exports provide a closed shell and independent thematic
            # surfaces (e.g. an overhanging roof). Never mix the two sets.
            embedded = element.findall("./{*}lod2Solid/{*}Solid")
            if len(embedded) > 1 or any(e.find("{*}interior") is not None for e in embedded):
                raise ValueError("unsupported_solid")
            shell = embedded[0].findall("./{*}exterior//{*}Polygon") if embedded else []
            if shell:
                for polygon in shell:
                    rings = _gml_rings(polygon)
                    outer = rings[0] - rings[0][0]
                    normal = np.cross(outer, np.roll(outer, -1, axis=0)).sum(axis=0)
                    if abs(normal[2]) < .01 * np.linalg.norm(normal):
                        kind = "WallSurface"
                    elif normal[2] > 0:
                        kind = "RoofSurface"
                    else:
                        kind = "GroundSurface"
                    faces.append((kind, rings))
            else:
                for node in element.iter():
                    kind = node.tag.split("}")[-1]
                    if kind in KINDS:
                        for polygon in node.findall("./{*}lod2MultiSurface//{*}Polygon"):
                            faces.append((kind, _gml_rings(polygon)))
            yield key, "2", faces
        except (KeyError, TypeError, ValueError, AttributeError, IndexError) as exc:
            _reject(report, exc)
        finally:
            element.clear()


def _triangles(rings):
    # Triangulate in the most stable coordinate plane, preserving original 3D vertices.
    outer = rings[0]
    normal = np.cross(outer - outer[0], np.roll(outer, -1, axis=0) - outer[0]).sum(axis=0)
    length = np.linalg.norm(normal)
    if length < 1e-6:
        raise ValueError("degenerate_face")
    xyz = np.vstack(rings)
    if np.max(abs((xyz - outer[0]) @ (normal / length))) > .05:
        raise ValueError("nonplanar")
    axis = int(np.argmax(abs(normal)))
    flat = [np.delete(ring, axis, axis=1) for ring in rings]
    polygon = shapely.Polygon(flat[0], flat[1:])
    if not polygon.is_valid:
        raise ValueError("invalid_ring")
    vertices, indices = layers.triangulate(polygon)
    lookup = dict(zip(map(tuple, np.vstack(flat)), xyz))
    triangles = np.array([lookup[tuple(p)] for p in vertices])[indices].reshape(-1, 3, 3)
    if not len(triangles) or not np.all(np.linalg.norm(np.cross(triangles[:, 1] - triangles[:, 0],
                                                               triangles[:, 2] - triangles[:, 0]), axis=1) > 1e-9):
        raise ValueError("degenerate_face")
    if normal[axis] * (-1)**axis < 0:
        triangles = triangles[:, ::-1]
    return triangles


def _solid(identifier, lod, faces, local, area):
    if set(k for k, _ in faces) != KINDS:
        raise ValueError("missing_surfaces")
    if len(faces) > MAX_TRIANGLES:
        raise ValueError("triangle_budget")
    source = np.vstack([ring for _, rings in faces for ring in rings])
    if source.shape[1] != 3 or not np.isfinite(source).all():
        raise ValueError("invalid_coordinates")
    points = local(source)
    if not area.covers(shapely.box(*points[:, :2].min(axis=0), *points[:, :2].max(axis=0))):
        raise ValueError("outside_or_clipped")
    offset = 0
    ground, triangles, roof, wall = [], [], [], []
    for kind, rings in faces:
        converted = []
        for ring in rings:
            converted.append(points[offset:offset+len(ring)])
            offset += len(ring)
        if kind == "GroundSurface":
            ground.append(shapely.Polygon(converted[0][:, :2], [r[:, :2] for r in converted[1:]]))
        part = _triangles(converted)
        triangles.extend(part)
        wall.extend([kind == "WallSurface"] * len(part))
        roof.extend([kind == "RoofSurface"] * len(part))
    if len(triangles) > MAX_TRIANGLES:
        raise ValueError("triangle_budget")
    shell = np.asarray(triangles)
    footprint = shapely.union_all(ground)
    if not footprint.is_valid or footprint.geom_type != "Polygon" or footprint.area < 4:
        raise ValueError("invalid_ground")
    z0 = min(float(r[:, 2].min()) for kind, rings in faces if kind == "GroundSurface" for r in rings)
    if shell[:, :, 2].min() < z0 or shell[roof, :, 2].min() <= z0:
        raise ValueError("invalid_ground_level")
    shell[:, :, 2] -= z0
    height = float(shell[:, :, 2].max())
    if not 2 <= height <= 600:
        raise ValueError("invalid_height")
    # Each directed edge needs exactly one reverse edge, including hole boundaries.
    edges = Counter((tuple(a), tuple(b)) for tri in shell for a, b in zip(tri, np.roll(tri, -1, axis=0)))
    if any(n != 1 or edges[b, a] != 1 for (a, b), n in edges.items()):
        raise ValueError("open_or_nonmanifold")
    a, b, c = shell.transpose(1, 0, 2)
    volume = float((a * np.cross(b, c)).sum() / 6)
    if not 0 < volume <= footprint.area * height * 1.25:
        raise ValueError("invalid_volume")
    return Solid(identifier, footprint, shell, np.asarray(roof), np.asarray(wall), height, volume, z0, lod)


def _reject(report, exc):
    reason = str(exc) if isinstance(exc, ValueError) and str(exc).isidentifier() else "invalid_object"
    report["rejected"][reason] += 1


def read(manifest, proj, area, report, *, spec=None):
    if spec is None:
        spec = json.loads(Path(manifest).read_text(encoding="utf-8"))
    for field in ("source", "license", "url"):
        if not isinstance(spec.get(field), str) or not spec[field].strip():
            raise ValueError("missing_provenance")
        report[field] = spec[field]
    if spec["license"] not in ("CC-BY-4.0", "CC0-1.0", "DL-DE-ZERO-2.0", "LicenseRef-swisstopo-OGD"):
        raise ValueError("unsupported_license")
    path = Path(manifest).parent / spec["file"]
    reader = _citygml if path.suffix.lower() in (".gml", ".xml") else _cityjson
    local = None
    solids = []
    for key, lod, faces in reader(path, report):
        if local is None:
            local = _projection(report["crs"], proj)
        try:
            solids.append(_solid(key, lod, faces, local, area))
        except (ValueError, TypeError, IndexError, shapely.errors.GEOSException) as exc:
            _reject(report, exc)
    return solids


def match(solids, records, area, hf, report):
    """A source and an OSM record must be each other's unique plausible match."""
    footprints = [r["poly"] for r in records]
    target_tree = shapely.STRtree(footprints)
    source_tree = shapely.STRtree([s.footprint for s in solids])
    ids = Counter(s.identifier for s in solids)
    accepted = {}
    remaining = SCENE_BUDGET
    for solid in solids:
        p = solid.footprint
        row = dict(source_id=solid.identifier, lod=solid.lod, status="fallback")
        report["objects"].append(row)
        overlaps = []
        for i in target_tree.query(p, predicate="intersects"):
            q = footprints[i]
            intersection = p.intersection(q).area
            overlaps.append((intersection / (q.area + p.area - intersection), int(i)))
        overlaps.sort(reverse=True)
        if not overlaps or overlaps[0][0] < .8:
            row["reason"] = "low_overlap"
            continue
        iou, index = overlaps[0]
        rec, q = records[index], footprints[index]
        f = rec["feat"]
        row.update(osm_id=f.osm_id, iou=round(iou, 4), offset_m=round(p.centroid.distance(q.centroid), 3))
        rivals = [solids[i].footprint for i in source_tree.query(q) if solids[i] is not solid]
        if (ids[solid.identifier] > 1 or any(s > .15 for s, _ in overlaps[1:])
                or any(q.intersection(other).area / q.union(other).area > .15 for other in rivals)):
            row["reason"] = "ambiguous"
            continue
        if (p.centroid.distance(q.centroid) > 2 or not area.covers(f.geom) or rec.get("skip")
                or f.kind != "building" or rec["min_height"] > 0 or rec.get("protected_site") or rec.get("tier") or rec.get("iconic")
                or f.tags.get("building") in layers.OPEN_ROOFS or f.tags.get("mapgen:volume")
                or f.tags.get("source") == "ml" or q.symmetric_difference(f.geom).area > .04 * q.area):
            row["reason"] = "protected_or_clipped"
            continue
        explicit = layers.parse_length(f.tags.get("height")) or layers.parse_length(f.tags.get("building:height"))
        if explicit and abs(explicit - solid.height) > max(2., .2 * explicit):
            row["reason"] = "height_conflict"
            continue
        ring = np.asarray(p.exterior.coords)
        ground = hf.sample(ring[:, 0], ring[:, 1])
        if not np.isfinite(ground).all() or np.ptp(ground) > .5:
            row["reason"] = "terrain_variation"
            continue
        if len(solid.triangles) > remaining:
            row["reason"] = "scene_budget"
            continue
        remaining -= len(solid.triangles)
        row.update(status="matched", confidence="spatial_only", height_m=round(solid.height, 3),
                   previous_height_m=round(float(rec["height"]), 3), source_ground_m=solid.ground,
                   volume_m3=round(solid.volume, 2), triangles=len(solid.triangles),
                   roof_triangles=int(solid.roof.sum()), centre_m=[round(p.centroid.x, 2), round(p.centroid.y, 2)])
        accepted[index] = solid
    report.update(matched=len(accepted), triangles=SCENE_BUDGET - remaining)
    return accepted


def load(manifest, records, proj, area, hf):
    report = dict(rejected=Counter(), objects=[], matched=0, triangles=0)
    try:
        path = Path(manifest)
        spec = json.loads(path.read_text(encoding="utf-8"))
        solids = read(manifest, proj, area, report, spec=spec)
        matches = match(solids, records, area, hf, report)
    except Exception as exc:  # optional source: never partially apply a failed import
        report.update(objects=[], error=str(exc) if isinstance(exc, ValueError) else type(exc).__name__)
        return {}, report
    if matches and "terrain" in spec:
        try:
            from . import cityterrain

            cityterrain.apply(spec, path.parent, proj, records, matches, report)
        except Exception as exc:
            report["terrain_error"] = str(exc) if isinstance(exc, ValueError) and str(exc).isidentifier() else type(exc).__name__
    return matches, report


def emit(solid, floor, walls, roofs, colour, *, facade=None, module=None, blind=None):
    """Project the existing repeating facade in wall metres. Never alter shell vertices."""
    visible = np.zeros(len(solid.wall), dtype=bool)
    uv = np.zeros((len(visible), 3, 2))
    if facade is not None:
        bay, level = module
        for i in np.flatnonzero(solid.wall):
            face = solid.triangles[i]
            normal = np.cross(face[1] - face[0], face[2] - face[0])
            length = np.linalg.norm(normal[:2])
            if length < 1e-8 or abs(normal[2]) > .05 * length:
                continue
            along = np.array([-normal[1], normal[0]]) / length
            distance = (face[:, :2] - solid.footprint.centroid.coords[0]) @ along
            a, b = face[distance.argmin(), :2], face[distance.argmax(), :2]
            if blind and blind(a, b):
                continue
            visible[i] = True
            uv[i, :, 0] = distance / (bay * layers.FACADE_BAYS)
            uv[i, :, 1] = -face[:, 2] / (level * layers.FACADE_FLOORS)
    for mask, mesh, tone in ((solid.roof, roofs, [.32, .22, .17]),
                             (~solid.roof & ~visible, walls, colour), (visible, facade, colour)):
        if not mask.any():
            continue
        faces = solid.triangles[mask] + [0, 0, floor]
        normals = np.cross(faces[:, 1] - faces[:, 0], faces[:, 2] - faces[:, 0])
        normals /= np.linalg.norm(normals, axis=1, keepdims=True)
        mesh.add(faces.reshape(-1, 3), np.repeat(normals, 3, axis=0), np.arange(3 * len(faces)),
                 uvs=uv[mask].reshape(-1, 2), colors=tone)
    return int(visible.sum())
