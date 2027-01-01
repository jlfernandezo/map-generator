"""Grafitis y manchas de uso: atlas, densidad según el lugar, calcomanías sobre edificios y estructuras."""

import io
import json

import numpy as np
import shapely
from PIL import Image
from shapely.geometry import LineString, box

from mapgen import barriers, grime, scene
from mapgen.osm import Feature
from mapgen.terrain import HeightField

from .test_mapgen import LAT, LON, FakeFetcher, _node, _square, fake_osm, read_glb


def _flat(z=100.0, size=300.0, step=4.0):
    n = int(2 * size / step) + 1
    return HeightField(-size, -size, step, step, np.full((n, n), z))


def _site(features=(), urban=True, **rule):
    return grime.Site(list(features), _flat(), {"grime": {"enabled": True, **rule}}, urban)


def _quads(site):
    pos, nrm, uv, col, _ = site.mesh.arrays()
    return pos.reshape(-1, 4, 3), nrm.reshape(-1, 4, 3), uv.reshape(-1, 4, 2), col.reshape(-1, 4, 3)


def _kinds(site):
    """Tipo de cada calcomanía según la celda del atlas donde cae su UV."""
    _, _, uv, _ = _quads(site)
    out = []
    for q in uv:
        x, y = q[:, 0].min() * grime.ATLAS, q[:, 1].min() * grime.ATLAS
        for kind, rects in grime.CELLS.items():
            if any(rx <= x + 1 < rx + rw and ry <= y + 1 < ry + rh for rx, ry, rw, rh in rects):
                out.append(kind)
                break
    return out


RAIL = Feature("rail", LineString([(-200, 20), (200, 20)]), {"railway": "rail"}, 50)


def test_atlas_is_one_png_with_transparent_margins_and_white_tags():
    data = grime.atlas()
    assert data == grime.atlas()
    img = Image.open(io.BytesIO(data))
    assert img.format == "PNG" and img.mode == "RGBA" and img.size == (grime.ATLAS, grime.ATLAS)
    arr = np.asarray(img)
    for kind, rects in grime.CELLS.items():
        for x, y, w, h in rects:
            cell = arr[y : y + h, x : x + w]
            assert cell[..., 3].max() > 100, kind  # cada celda tiene algo pintado
            assert cell[:3, :, 3].max() == 0 and cell[:, :3, 3].max() == 0  # borde transparente: no se cuela la vecina
    x, y, w, h = grime.CELLS["tag"][0]
    tag = arr[y : y + h, x : x + w]
    painted = tag[..., 3] > 200
    assert painted.any() and tag[painted][:, :3].min() > 200  # blancas: el color de vértice las tiñe
    # Las manchas son translúcidas: nunca tapan del todo el muro.
    for kind in ("streak", "drip", "splash"):
        x, y, w, h = grime.CELLS[kind][0]
        assert arr[y : y + h, x : x + w, 3].max() < 240


def test_pressure_is_higher_by_the_tracks_and_in_industry():
    industry = Feature("landuse", box(100, -150, 200, -50), {"landuse": "industrial"}, 51)
    site = _site([RAIL, industry])
    by_rail, far, factory = site.pressure(0, 25), site.pressure(0, -150), site.pressure(150, -100)
    assert by_rail > 0.9 and far < 0.3 and factory > far + 0.4
    assert _site([RAIL], urban=False).pressure(0, -200) < far


def _building(site, osm_id, poly, style="industrial", tags=None, **kw):
    return site.building(poly, 100.0, 110.0, osm_id, style, tags or {"building": "warehouse"}, **kw)


def test_industrial_walls_by_the_tracks_get_graffiti_and_landmarks_none():
    site = _site([RAIL])
    total = sum(_building(site, 1000 + k, box(-60 + 12 * k, 0, -52 + 12 * k, 10)) for k in range(8))
    kinds = _kinds(site)
    assert total == len(kinds) > 0
    painted = sum(k in grime.SIZES for k in kinds)
    assert painted >= 4
    # Pegadas al muro, por fuera, y a la altura de una persona.
    pos, nrm, _, _ = _quads(site)
    graffiti = np.array([k in grime.SIZES for k in kinds])
    assert pos[graffiti][..., 2].max() <= 100.0 + 0.15 + grime.REACH + 0.01
    assert pos[graffiti][..., 2].min() >= 100.0
    assert np.allclose(np.abs(nrm[..., 2]), 0.0)
    # Lo mismo para un templo o un edificio emblemático: nada de grafiti.
    church = _site([RAIL])
    for k in range(8):
        _building(church, 2000 + k, box(-60 + 12 * k, 0, -52 + 12 * k, 10), "brick", {"building": "church", "amenity": "place_of_worship"})
        _building(church, 3000 + k, box(-60 + 12 * k, -30, -52 + 12 * k, -20), special=True)
    assert not any(k in grime.SIZES for k in _kinds(church))


def test_decals_sit_just_outside_the_wall_and_repeat_with_the_same_id():
    poly = box(0, 0, 20, 12)
    a, b = _site([RAIL]), _site([RAIL])
    _building(a, 77, poly, "residential", {"building": "apartments"}, windows=True)
    _building(b, 77, poly, "residential", {"building": "apartments"}, windows=True)
    pa, pb = a.mesh.arrays()[0], b.mesh.arrays()[0]
    assert len(pa) > 0 and np.array_equal(pa, pb)
    pts = shapely.points(pa[:, :2])
    gap = shapely.distance(poly.exterior, pts)
    assert gap.min() > 0.02 and gap.max() < 0.05 and not shapely.contains(poly, pts).any()


def test_window_drips_hang_under_the_sills():
    site = _site(stains=6.0)  # muy sucio: que salgan muchos
    site.building(box(0, 0, 17, 12), 100.0, 112.8, 5, "residential", {"building": "apartments"}, windows=True, variant=0,
                  level_height=3.2, bay_width=3.4, wall_base=103.2)  # fmt: skip
    pos, _, _, _ = _quads(site)
    drips = np.array([k == "drip" for k in _kinds(site)])
    assert drips.sum() >= 4
    tops = pos[drips][..., 2].max(axis=1)
    sills = 112.8 - np.arange(4)[:, None] * 3.2 - 0.72 * 3.2  # fondo de cada ventana
    assert np.all(np.min(np.abs(tops[None, :] + 0.03 - sills), axis=0) < 0.01)
    assert pos[drips][..., 2].min() >= 103.2


def test_party_wall_stains_and_paint_only_show_above_the_neighbour():
    tall, low = box(0, 0, 10, 10), box(10, 0, 20, 10)
    zone = shapely.unary_union([low.boundary.buffer(0.6)])
    blind = lambda p0, p1: LineString([tuple(p0), tuple(p1)]).intersection(zone).length > 0.6 * LineString([tuple(p0), tuple(p1)]).length
    site = _site([RAIL], stains=6.0, graffiti=6.0)
    site.building(tall, 100.0, 130.0, 9, "residential", {"building": "apartments"}, blind=blind, neighbours=[(low, 4.0)])
    pos, nrm, _, _ = _quads(site)
    east = nrm[:, 0, 0] > 0.9  # la cara que mira al vecino
    assert east.any()
    assert pos[east][..., 2].min() >= 104.0


def test_vertical_faces_reads_barrier_walls_and_bridges_get_paint():
    hf = _flat()
    wall = Feature("barrier", LineString([(-40, 10), (40, 10)]), {"barrier": "wall", "height": "2.5"}, 60)
    meshes, _ = barriers.build([wall], hf, box(-100, -100, 100, 100))
    faces = list(grime.vertical_faces(meshes["Walls"]))
    assert len(faces) >= 2 * 26  # las dos caras largas, tramo a tramo
    for p0, p1, lo, hi in faces:
        assert np.all(hi - lo > 2.0)
    site = _site([RAIL], graffiti=3.0)
    added = site.surfaces(meshes["Walls"], "wall")
    kinds = _kinds(site)
    assert added == len(kinds) and any(k in grime.SIZES for k in kinds)
    pos, _, _, _ = _quads(site)
    assert pos[..., 2].max() <= 100.0 + 2.5 + 0.01  # no se sale del muro


def test_decal_budget_is_respected():
    site = _site([RAIL], max_decals=10, stains=6.0, graffiti=6.0)
    for k in range(20):
        _building(site, 4000 + k, box(-60 + 12 * k, 0, -52 + 12 * k, 10))
    assert sum(site.counts.values()) <= 10 + 30  # el tope corta entre edificios, no a mitad de uno


class RailFetcher(FakeFetcher):
    def post_form(self, urls, data, **kwargs):
        osm = fake_osm()
        osm["elements"].append({"type": "way", "id": 90, "tags": {"railway": "rail"},
                                "geometry": [_node(LAT - 0.0003, LON - 0.002), _node(LAT - 0.0003, LON + 0.002)]})  # fmt: skip
        osm["elements"].append({"type": "way", "id": 91, "tags": {"building": "warehouse"}, "geometry": _square(LAT - 0.0006, LON + 0.0009)})
        return json.dumps(osm).encode()


def test_scene_writes_one_grime_material_and_can_switch_it_off(tmp_path, monkeypatch):
    monkeypatch.setattr(scene, "Fetcher", RailFetcher)
    out = tmp_path / "map.glb"
    summary = scene.generate(scene.Options(lat=LAT, lon=LON, radius=200, output=str(out), resolution=2.0, chunk_size=200, photos=False))
    assert sum(summary["stats"]["grime"].values()) > 0
    doc = read_glb(out)
    grime_nodes = [n for n in doc["nodes"] if n["name"].startswith("Grime")]
    assert grime_nodes and all(n["extras"]["mapgen_range"] == 260.0 for n in grime_nodes)
    used = {p["material"] for n in grime_nodes for p in doc["meshes"][n["mesh"]]["primitives"]}
    assert len(used) == 1
    mat = doc["materials"][used.pop()]
    assert mat["name"] == "Grime" and mat["alphaMode"] == "BLEND"
    off = scene.generate(scene.Options(lat=LAT, lon=LON, radius=200, output=str(out), resolution=2.0, chunk_size=200, photos=False,
                                       rules={"grime": {"enabled": False}}))  # fmt: skip
    assert "grime" not in off["stats"] and not any(n["name"].startswith("Grime") for n in read_glb(out)["nodes"])


def test_track_walls_fit_skewed_faces_with_hard_budget_and_repeatable_palette():
    wall = Feature("barrier", LineString([(-36, 11), (0, 11), (2, 13), (36, 13)]),
                   {"barrier": "retaining_wall", "height": "1.5"}, 65)
    meshes, _ = barriers.build([wall], _flat(), box(-100, -100, 100, 100))
    faces = list(grime.vertical_faces(meshes["Walls"]))

    def render(country, seed):
        rules = {"country": country, "grime": {"stains": 0, "graffiti": 4, "max_decals": 13}}
        site = grime.Site([RAIL], _flat(), rules, seed=seed)
        site.surfaces(meshes["Walls"], "track")
        assert site.audit["estimated"] == site.audit["surfaces"]["track"] == 13
        assert sum(site.counts.values()) == sum(site.audit["types"].values()) == 13
        pos, normals, _, colours = _quads(site)
        for q, n in zip(pos, normals):
            assert q[:, 2].min() >= 100.15 and q[:, 2].max() < 101.5
            projected = q[:2, :2] - n[:2, :2] * grime.PAINT_LIFT
            assert any(max(shapely.distance(LineString([a, b]), shapely.points(projected))) < 1e-5
                       for a, b, _, _ in faces)
        return pos, colours

    a, ink = render("CL", 2)
    b, again = render("CL", 2)
    assert np.array_equal(a, b) and np.array_equal(ink, again)
    assert not np.array_equal(a, render("CL", 3)[0])
    assert not np.array_equal(ink, render("JP", 2)[1])


def test_exclusions_windows_ground_and_heritage_win_even_under_high_pressure():
    site = _site([RAIL], graffiti=10, stains=0, exclude_ids=[44])
    poly = box(0, 0, 30, 12)
    for key in ("heritage", "historic", "indoor"):
        _building(site, 5, poly, tags={key: "yes"})
    for key in ("glass", "windows", "shop", "special"):
        _building(site, 5, poly, **{key: True})
    for style in ("concrete", "metal", "brick", "residential"):
        _building(site, 5, poly, style=style)
    _building(site, 44, poly)
    _building(site, 5, poly, wall_base=109.8)
    assert site.mesh.empty
    wall = Feature("barrier", LineString([(-40, 0), (40, 0)]), {"barrier": "wall", "historic": "yes"}, 25)
    meshes, _ = barriers.build([wall], _flat(), box(-100, -100, 100, 100))
    protected = _site([wall, RAIL], graffiti=10, stains=0)
    assert protected.surfaces(meshes["Walls"], "wall") == 0
    off = _site([RAIL], graffiti=0, stains=0)
    assert off.surfaces(meshes["Walls"], "track") == 0


def test_mapped_art_is_context_only_and_old_cache_still_works(tmp_path):
    from mapgen import osm
    from mapgen.fetch import Fetcher
    from mapgen.geo import Projection

    data = {"elements": [{"type": "node", "id": 44, "lat": LAT, "lon": LON, "tags": {"artwork_type": "graffiti"}}]}
    site = _site(osm.parse_osm(data, Projection(LAT, LON)))
    assert site.audit["mapped_art"] == 1 and site.audit["estimated"] == 0
    for y, expected in [(1, 0), (30, 1.25), (160, 1)]:
        assert site.context(np.array([-2, y]), np.array([2, y])) == expected
    fetcher = Fetcher(tmp_path, offline=True)
    old = osm.QUERY.replace(osm.ART_SELECTORS, "").format(**dict.fromkeys(("s", "w", "n", "e", "lat", "lon"), "0.000000"))
    fetcher._write_cache("overpass:" + old, b'{"elements":[]}')
    assert osm.fetch_osm(fetcher, 0, 0, 0, 0) == {"elements": []}


def test_corridors_and_hidden_faces_are_excluded():
    from mapgen.rules import load_rules

    road = Feature("road", LineString([(-20, 0), (20, 0)]), {"highway": "primary", "width": "10"}, 7)
    hidden = Feature("building", box(-10, 9, 10, 10), {"building": "yes"}, 26)
    site = grime.Site([road, RAIL, hidden], _flat(), load_rules())
    for y in (4, 10.5, 19):
        assert site.context(np.array([-5, y]), np.array([5, y])) == 0
    assert site.context(np.array([-5, 13]), np.array([5, 13])) > 0


def test_basement_and_ground_crest_cannot_receive_paint():
    site = _site([RAIL], graffiti=5, stains=0)
    _building(site, 1, box(0, 0, 20, 12), tags={"level": "-1"})
    assert site.mesh.empty

    class Crest:
        def sample(self, x, y):
            return np.where(abs(x) < .25, 101.5, 100.)

    site.hf = Crest()
    # El dibujo cabe en ambos extremos, pero se entierra en el centro.
    assert not site.graffito(np.random.default_rng(7), [-.5, 0], [.5, 0], 100.15, .7)
    assert site.mesh.empty and site.audit["estimated"] == 0


def test_regional_atlas_varies_mark_shapes_without_moving_stains():
    masks = []
    for region in ("DE", "JP"):
        alpha = np.asarray(Image.open(io.BytesIO(grime.atlas(region))))[..., 3]
        cells = [alpha[y:y+h, x:x+w].tobytes() for kind in grime.SIZES for x, y, w, h in grime.CELLS[kind]]
        assert len(set(cells)) == 40
        masks.append(alpha)
    assert np.array_equal(masks[0][640:], masks[1][640:])
    assert not np.array_equal(masks[0][:640], masks[1][:640])


def test_entrance_and_generated_opening_reservations():
    from mapgen.osm import _classify

    kind = _classify({"entrance": "main"}, True)
    site = _site([Feature(kind, shapely.Point(0, 10), {}, 7)])
    assert site.context([-1, 10], [1, 10]) == 0
    assert site.context(np.array([4, 10]), np.array([5, 10])) > 0
    site.openings.append(LineString([(3, 10), (6, 10)]))
    assert site.context(np.array([4, 10]), np.array([5, 10])) == 0


def test_long_pieces_only_join_level_aligned_panels():
    a, b, c = np.array([[0., 0], [3., 0], [6., 0]])
    low, high = np.zeros(2), np.full(2, 2.2)

    def count(seed, end=c, base=low):
        return len(list(grime._panels([(a, b, low, high), (b, end, base, high)], seed)))

    assert {count(i) for i in range(64)} == {1, 2}
    for i in range(64):
        assert count(i, end=np.array([5., 1.])) == count(i, base=np.array([0., .1])) == 2


def test_sloping_ground_clearance():
    site = _site([RAIL], graffiti=4, stains=0)
    site.hf = HeightField(-40., -40., 1., 1., np.tile(100 + np.arange(-40, 41) * .12, (81, 1)))
    wall = Feature("barrier", LineString([(-30, 10), (30, 10)]), {"barrier": "wall", "height": "2.4"}, 8)
    meshes, _ = barriers.build([wall], site.hf, box(-40, -40, 40, 40))
    assert site.surfaces(meshes["Walls"], "track") > 0
    for q in _quads(site)[0]:
        assert np.min(q[:, 2] - site.hf.sample(q[:, 0], q[:, 1])) >= .059


def test_compact_groups_keep_every_triangle_and_limit_culling_extent():
    mesh = grime.MeshBuilder()
    for x in (-12, 12, 131, 258, 290):
        mesh.add([[x, 5, 0], [x + 2, 5, 0], [x, 5, 2]], [0, -1, 0], [0, 1, 2],
                 [[0, 0], [1, 0], [0, 1]], [0.2, 0.3, 0.4])
    groups = grime.nodes(mesh, 7)
    assert len(groups) == 3

    def triangles(piece):
        pos, normals, uv, colours, indices = piece.arrays()
        vertices = np.column_stack((pos, normals, uv, colours))
        return [tuple(vertices[t].ravel()) for t in indices.reshape(-1, 3)]

    out = []
    for node in groups:
        [(part, material)] = node.primitives
        assert material == 7 and node.name.startswith("Grime")
        assert np.ptp(part.arrays()[0][:, :2], axis=0).max() <= 128
        out.extend(triangles(part))
    assert sorted(out) == sorted(triangles(mesh))


def test_grime_keeps_dense_or_distant_groups_separate():
    for span, count in ((40, 1), (4, 65)):
        mesh = grime.MeshBuilder()
        for x in (-span, span):
            for y in range(count):
                mesh.add([[x, y, 0], [x + 1, y, 0], [x, y, 2]], [0, -1, 0], [0, 1, 2])
        assert len(grime.nodes(mesh, 7)) == 2
