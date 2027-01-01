"""Optional details for approved residential solids, in local metres."""
import numpy as np
from shapely.geometry import LineString, Point
from shapely.geometry.polygon import orient


def detail(solid, floor, mesh, tags, module, evidence, blind):
    """Keep the shell. Only estimate the floor pitch and door design, never window locations."""
    result = {"windows_measured": False, "entrances_modelled": 0}
    if not evidence or evidence.get("classification") == "mixed_house":
        return module, result
    registered = evidence.get("storeys")
    try:
        count = int(registered or tags.get("building:levels", 0))
    except (ValueError, TypeError):
        count = 0
    if count > 0 and module and "mapgen:floor_height" not in tags:
        roof = solid.triangles[solid.roof]
        if len(roof):
            # OSM separates roof levels. Register counts can include habitable attics.
            # These pitches only scale procedural textures on exposed vertical walls.
            try:
                attic = int(tags.get("roof:levels", 0))
            except (TypeError, ValueError):
                attic = 0
            if registered:
                pitch = solid.height / count
            elif attic > 0:
                pitch = solid.height / (count + attic)
            else:
                pitch = float(np.percentile(roof[:, :, 2], 15)) / count
            if 2.3 <= pitch <= 4.2:
                module = (module[0], pitch)
                result.update(estimated_floor_pitch_m=round(pitch, 3), storeys=count,
                              storey_source="register" if registered else "OSM")
    ring = list(orient(solid.footprint, sign=1).exterior.coords)
    edges = [LineString(pair) for pair in zip(ring, ring[1:])]
    placed = []
    for xy in evidence.get("entrance_xy_m", {}).values():
        point = Point(xy)
        near = [edge for edge in edges if edge.distance(point) <= 1.]
        if len(near) != 1:
            continue
        edge = near[0]
        d = edge.project(point)
        if min(d, edge.length-d) < .7:
            continue
        centre = np.array(edge.interpolate(d).coords[0])
        axis = np.diff(np.asarray(edge.coords), axis=0)[0] / edge.length
        normal = np.array([axis[1], -axis[0]])
        if blind and blind(centre-.65*axis, centre+.65*axis):
            continue
        if any(np.linalg.norm(p-centre) < 1.4 for p in placed):
            continue
        # Require support on the existing wall plane across the whole door rectangle.
        from shapely.geometry import Polygon, box
        from shapely.ops import unary_union
        panels = []
        for tri in solid.triangles[solid.wall]:
            plan = tri[:, :2] - centre
            if np.max(np.abs(plan @ normal)) < .03:
                panels.append(Polygon(np.column_stack((plan @ axis, tri[:, 2]))))
        if not unary_union(panels).buffer(.01).covers(box(-.6, .04, .6, 2.28)):
            continue

        def panel(left, right, bottom, top, offset, tone):
            base = centre + normal*offset
            coords = [[*(base+axis*x), floor+z] for x, z in
                      ((left, bottom), (right, bottom), (right, top), (left, top))]
            mesh.add(coords, [*normal, 0.], [0, 1, 2, 0, 2, 3], colors=tone)

        panel(-.6, .6, .04, 2.28, .033, [.14, .12, .11])
        panel(-.49, .49, .06, 2.15, .044, [.27, .18, .12])
        panel(-.35, .35, 1.23, 1.98, .053, [.10, .15, .18])
        panel(.25, .43, .94, .99, .062, [.62, .57, .47])
        placed.append(centre)
    if placed:
        result.update(entrances_modelled=len(placed), door_design="estimated",
                      anchor="registered_point_projected_to_wall")
    return module, result
