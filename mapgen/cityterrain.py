"""Experimental cut of artificial foundations against a separately supplied DTM."""
from dataclasses import replace

import numpy as np
import shapely
from PIL import Image


class Terrain:
    """Single north-up PixelIsArea float GeoTIFF. Horizontal XY and elevation in metres."""

    def __init__(self, path, proj, source_crs, vertical_crs):
        from pyproj import CRS, Transformer

        vertical = CRS.from_user_input(vertical_crs)
        if (not vertical.is_vertical or len(vertical.axis_info) != 1 or vertical.axis_info[0].direction != "up"
                or vertical.axis_info[0].unit_conversion_factor != 1):
            raise ValueError("invalid_vertical_crs")
        from . import citymodel
        source = citymodel.source_crs(source_crs)
        if source.is_compound and vertical not in source.sub_crs_list:
            raise ValueError("vertical_crs_mismatch")
        with Image.open(path) as image:
            tags = image.tag_v2
            keys = tags[34735]
            codes = {k: v for k, location, count, v in np.reshape(keys[4:], (-1, 4))
                     if location == 0 and count == 1}
            crs = CRS.from_epsg(int(codes[3072]))
            if 4096 in codes and int(codes[4096]) != vertical.to_epsg():
                raise ValueError("vertical_crs_mismatch")
            if (not crs.equals(source.to_2d()) or not crs.is_projected
                    or codes.get(1025) != 1 or codes.get(3076) != 9001 or 34264 in tags or image.mode != "F"):
                raise ValueError("unsupported_terrain_grid")
            i, j, _, self.left, self.top, _ = tags[33922]
            self.dx, self.dy, _ = tags[33550]
            if i or j or not (.05 <= self.dx <= 2 and .05 <= self.dy <= 2):
                raise ValueError("unsupported_terrain_transform")
            self.z = np.array(image)
            self.z[self.z == float(tags.get(42113, "nan"))] = np.nan
        self.proj = proj
        self.xy = Transformer.from_crs(4326, crs, always_xy=True)

    def level(self, footprint):
        return self.interval(footprint)[0]

    def interval(self, footprint):
        def lonlat(x, y):
            return self.xy.transform(*self.proj.to_geo(x, y)[::-1])

        poly = shapely.transform(footprint, lonlat, interleaved=False)
        ring = poly.buffer(5).difference(poly)
        west, south, east, north = ring.bounds
        cols = np.arange(np.floor((west-self.left)/self.dx), np.ceil((east-self.left)/self.dx), dtype=int)
        rows = np.arange(np.floor((self.top-north)/self.dy), np.ceil((self.top-south)/self.dy), dtype=int)
        if not len(cols) or not len(rows) or min(cols[0], rows[0]) < 0 or rows[-1] >= len(self.z) or cols[-1] >= self.z.shape[1]:
            raise ValueError("incomplete_terrain")
        mask = shapely.contains_xy(ring, self.left + (cols+.5)*self.dx, self.top - (rows[:, None]+.5)*self.dy)
        values = self.z[np.ix_(rows, cols)][mask]
        if len(values) < 30 or not np.isfinite(values).all():
            raise ValueError("incomplete_terrain")
        return float(np.percentile(values, 10)), float(np.percentile(values, 90))


def supported_level(solid, interval, row, *, strict=True):
    """Reject a single ground plane if the terrain relief can explain the entire offset."""
    low, high = interval
    removal = low - solid.ground
    eave = solid.ground + float(solid.triangles[solid.roof, :, 2].min())
    row.update(terrain_p10_m=round(low, 3), terrain_p90_m=round(high, 3),
               lowest_roof_m=round(eave, 3), proposed_cut_m=round(removal, 3))
    if not np.isfinite([low, high]).all() or high < low or removal <= 0:
        raise ValueError("terrain_outside_walls")
    if low >= eave:
        raise ValueError("terrain_outside_walls")
    if high >= eave or high - low >= removal:
        warning = "terrain_reaches_roof" if high >= eave else "terrain_relief_exceeds_cut"
        row["terrain_warning"] = warning
        if strict:
            raise ValueError(warning)
    return low


def manifold(triangles):
    import manifold3d as m

    vertices, idx = np.unique(triangles.reshape(-1, 3), axis=0, return_inverse=True)
    face_ids = np.arange(1, len(triangles) + 1, dtype=np.uint64)
    try:
        solid = m.Manifold(m.Mesh64(vertices, idx.reshape(-1, 3).astype(np.uint64), face_id=face_ids))
    except m.ManifoldError as exc:
        raise ValueError("invalid_manifold") from exc
    if solid.status() != m.Error.NoError or len(solid.decompose()) != 1:
        raise ValueError("invalid_manifold")
    return solid


def cut(solid, level):
    """Keep the source Z datum of the roof. Return a closed, capped above-plane solid."""
    delta = level - solid.ground
    if not 0 < delta < solid.triangles[solid.roof, :, 2].min() or solid.height - delta < 2:
        raise ValueError("terrain_outside_walls")
    source = manifold(solid.triangles)
    if not np.isclose(source.volume(), solid.volume):
        raise ValueError("volume_mismatch")
    clipped = source.trim_by_plane((0, 0, 1), delta)
    mesh = clipped.to_mesh64()
    tri = mesh.vert_properties[mesh.tri_verts].copy()
    tri[:, :, 2] -= delta
    tri[:, :, 2][abs(tri[:, :, 2]) < 1e-8] = 0
    volume = manifold(tri).volume()
    if not 0 < volume < solid.volume or tri[:, :, 2].min() != 0:
        raise ValueError("invalid_cut")
    a, b, c = tri.transpose(1, 0, 2)
    normals = np.cross(b-a, c-a)
    lengths = np.linalg.norm(normals, axis=1)
    if lengths.min() < 1e-9:
        raise ValueError("degenerate_cut")
    # Manifold retains input face IDs. Only the new horizontal cap may lack an ID.
    ids = np.asarray(mesh.face_id, dtype=int)
    if (ids.shape != (len(tri),) or ids.min() < 0 or ids.max() > len(solid.roof)
            or np.any((ids == 0) & (tri[:, :, 2].max(axis=1) != 0))):
        raise ValueError("missing_face_ids")
    roof = np.r_[False, solid.roof][ids]
    wall = np.r_[False, solid.wall][ids]
    expected = np.flatnonzero(solid.roof) + 1
    if (not np.array_equal(np.unique(ids[roof]), expected)
            or not np.isclose(tri[roof, :, 2].max() + delta, solid.height)):
        raise ValueError("roof_changed")
    return replace(solid, triangles=tri, roof=roof, wall=wall, height=solid.height-delta, volume=volume, ground=level)


def apply(spec, folder, proj, records, matches, report):
    """Operate only on already matched shells, retaining each original on failure."""
    from . import citymodel, layers

    config = spec["terrain"]
    if (config["vertical_crs"] != spec["vertical_crs"] or config["license"] != spec["license"]
            or not all(isinstance(config[k], str) and config[k].strip() for k in ("source", "url"))):
        raise ValueError("incompatible_terrain_metadata")
    if (config.get("artificial_base") is not True or not isinstance(config.get("base_reference"), str)
            or not config["base_reference"].strip()):
        raise ValueError("unconfirmed_artificial_base")
    strict = config.get("strict_relief", False)
    if not isinstance(strict, bool):
        raise ValueError("invalid_relief_policy")
    terrain = Terrain(folder / config["file"], proj, report["crs"], config["vertical_crs"])
    report["terrain"] = {key: config[key] for key in ("source", "license", "url", "vertical_crs", "base_reference")}
    report["terrain"]["strict_relief"] = strict
    rows = {row["source_id"]: row for row in report["objects"] if row["status"] == "matched"}
    count = 0
    for i, src in matches.items():
        row = rows[src.identifier]
        row.update(source_height_m=row["height_m"], source_volume_m3=row["volume_m3"])
        try:
            level = supported_level(src, terrain.interval(src.footprint), row, strict=strict)
            model = cut(src, level)
            tags = records[i]["feat"].tags
            explicit = layers.parse_length(tags.get("height")) or layers.parse_length(tags.get("building:height"))
            if explicit and abs(explicit-model.height) > max(2., .2*explicit):
                raise ValueError("height_conflict")
            total = report["triangles"] + len(model.triangles) - len(src.triangles)
            if len(model.triangles) > citymodel.MAX_TRIANGLES or total > citymodel.SCENE_BUDGET:
                raise ValueError("triangle_budget")
        except Exception as exc:
            row["terrain_rejection"] = str(exc) if isinstance(exc, ValueError) and str(exc).isidentifier() else type(exc).__name__
            continue
        matches[i] = model
        count += 1
        report["triangles"] = total
        row.update(height_m=round(model.height, 3), volume_m3=round(model.volume, 2),
                   terrain_level_m=round(model.ground, 3), terrain_method="outside_5m_p10",
                   triangles=len(model.triangles), roof_triangles=int(model.roof.sum()))
    report["terrain"]["applied"] = count
