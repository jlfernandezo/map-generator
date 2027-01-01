"""Techos inclinados variados (mapgen.roofs): formas de varios planos, dirección, material, pendiente y texturas."""

import io

import numpy as np
import pytest
import shapely
from PIL import Image
from shapely import affinity
from shapely.geometry import Polygon

from mapgen import ground, layers, roofs, textures
from mapgen.gltf import MeshBuilder

PLAN = affinity.rotate(Polygon([(0, 0), (12, 0), (12, 8), (0, 8)]), 23, origin=(0, 0))


def _local(poly, u, v, tags=None, shape="gabled"):
    c, ridge, slope, a, b = roofs.axes(poly, tags or {}, shape)
    return np.array([c + u * a * ridge + v * b * slope])


@pytest.mark.parametrize("shape", roofs.PLANE_SHAPES)
def test_plane_shapes_are_exact_faces_covering_the_plan(shape):
    assert layers.ROOF_ALIASES[shape] == shape
    rise, profile = layers.roof_profile(PLAN, shape, {"roof:shape": shape}, 9.0, 30.0)
    faces = layers.roof_faces(PLAN, shape, {})
    assert rise > 0.5 and faces
    covered = shapely.unary_union([f.intersection(PLAN) for f in faces]).area
    assert covered == pytest.approx(PLAN.area, rel=1e-3)
    corners = np.asarray(PLAN.exterior.coords)
    assert np.allclose(profile(corners), 0.0, atol=1e-6)  # el alero queda a la altura del muro en las esquinas
    assert float(profile(_local(PLAN, 0.0, 0.0 if shape != "saltbox" else roofs.SALTBOX_RIDGE, shape=shape))[0]) == pytest.approx(rise, rel=1e-3)
    # Cada agua es un plano: el techo armado con ellas no tiene caras con normales raras ni hacia abajo.
    mesh = MeshBuilder()
    layers.add_shaped_roof(mesh, PLAN, profile, 6.0, lambda v: v / 4.0, np.ones(3, dtype=np.float32), 2.0, faces)
    assert not mesh.empty
    assert len(layers.ridge_lines(PLAN, faces)) >= 1


def test_gambrel_and_mansard_break_their_slope():
    rise, profile = layers.roof_profile(PLAN, "gambrel", {}, 9.0)
    knee = float(profile(_local(PLAN, 0.0, roofs.GAMBREL_KNEE, shape="gambrel"))[0])
    assert knee == pytest.approx(rise * roofs.GAMBREL_HEIGHT, rel=1e-3)
    rise, profile = layers.roof_profile(PLAN, "mansard", {}, 9.0)
    _, _, _, a, b = roofs.axes(PLAN, {}, "mansard")
    kink = float(profile(_local(PLAN, 0.0, 1.0 - roofs.MANSARD_KNEE, shape="mansard"))[0])
    assert kink == pytest.approx(rise * roofs.MANSARD_HEIGHT, rel=1e-3)
    # El holandés: el hastial sube hasta parte del alto y arriba va el faldón chico.
    rise, profile = layers.roof_profile(PLAN, "half-hipped", {}, 9.0)
    end = float(profile(_local(PLAN, 1.0, 0.0, shape="half-hipped"))[0])
    assert end == pytest.approx(rise * roofs.HALF_HIP_HEIGHT, rel=1e-3)


def test_orientation_and_direction_turn_the_ridge():
    c, ridge, slope, a, b = roofs.axes(PLAN, {}, "gabled")
    assert a > b
    _, ridge2, _, a2, b2 = roofs.axes(PLAN, {"roof:orientation": "across"}, "gabled")
    assert abs(float(ridge2 @ ridge)) < 1e-6 and a2 < b2
    # Una sola agua mirando al sur: el lado bajo queda al sur.
    rise, profile = layers.roof_profile(PLAN, "skillion", {"roof:direction": "S"}, 9.0)
    north = PLAN.centroid.coords[0] + np.array([0.0, 3.0])
    south = PLAN.centroid.coords[0] - np.array([0.0, 3.0])
    assert profile(np.array([north]))[0] > profile(np.array([south]))[0]
    rise, profile = layers.roof_profile(PLAN, "skillion", {"roof:direction": "0"}, 9.0)
    assert profile(np.array([north]))[0] < profile(np.array([south]))[0]
    assert roofs.parse_direction("NE") == 45.0 and roofs.parse_direction("270°") == 270.0 and roofs.parse_direction("x") is None
    # Formas simétricas: la dirección no cambia nada.
    assert np.allclose(roofs.axes(PLAN, {"roof:direction": "N"}, "hipped")[1], ridge)


def test_tagged_materials():
    assert roofs.tagged_material({"roof:material": "roof_tiles"}, True) == "tiles"
    assert roofs.tagged_material({"roof:material": "metal_sheet"}, True) == "metal"
    assert roofs.tagged_material({"roof:material": "tin"}, False) == "metal"
    assert roofs.tagged_material({"roof:material": "asphalt"}, True) == "shingles"  # asfalto en un techo inclinado: tejuela
    assert roofs.tagged_material({"roof:material": "asphalt"}, False) == "membrane"
    assert roofs.tagged_material({"roof:material": "concrete"}, False) == "concrete"
    assert roofs.tagged_material({"roof:material": "glass"}, True) == "glass"
    assert roofs.tagged_material({"roof:material": "thatch"}, True) == "thatch"
    assert roofs.tagged_material({"roof:material": "slate"}, True) == "slate"
    assert roofs.tagged_material({"roof:material": "something"}, True) is None
    assert roofs.tagged_material({}, True) is None


def test_untagged_material_follows_size_use_and_what_is_seen():
    red, zinc, dark, light = (np.array(c, dtype=np.float32) for c in ((170, 90, 70), (180, 182, 184), (70, 72, 76), (200, 198, 192)))
    house = dict(tags={"building": "house"}, area=120.0, style="residential", climate="mediterranean")

    def pick(seen, pitched=True, osm_id=1, **kw):
        args = {**house, **kw}
        return roofs.material(args["tags"], seen, pitched, args["area"], args["style"], osm_id, args["climate"])

    assert pick(red) == "tiles"
    assert pick(zinc) == "metal"
    assert pick(dark) in ("shingles", "slate")
    # Las naves grandes casi nunca tienen teja, aunque se vean rojizas (zinc pintado).
    assert pick(red, area=2000.0, tags={"building": "warehouse"}, style="industrial") == "metal"
    assert pick(None, tags={"building": "shed"}, area=30.0) == "metal"
    # Plano: una losa clara es hormigón; si no se distingue, decide ``ground.flat_finish``.
    assert pick(light, pitched=False) == "concrete"
    assert pick(dark, pitched=False) == "flat"
    assert pick(light, pitched=False, area=5000.0, style="industrial") == "flat"
    # Sin imagen: varía de casa en casa según el clima, siempre igual para la misma casa.
    kinds = {pick(None, osm_id=i) for i in range(200)}
    assert {"tiles", "metal"} <= kinds and len(kinds) >= 3
    assert all(pick(None, osm_id=7) == pick(None, osm_id=7) for _ in range(3))
    assert roofs.material({"roof:material": "slate"}, red, True, 5000.0, "industrial", 1, None) == "slate"


def test_untagged_shapes_vary_but_respect_tags():
    house = Polygon([(0, 0), (10, 0), (10, 8), (0, 8)])
    shapes = {roofs.vary_shape({"building": "house"}, "hipped", house, 6.0, i, "mediterranean", True) for i in range(300)}
    assert {"hipped", "gabled", "half-hipped"} <= shapes and "flat" not in shapes
    cold = {roofs.vary_shape({"building": "house"}, "gabled", house, 6.0, i, "boreal", True) for i in range(300)}
    assert "gambrel" in cold and "gabled" in cold
    assert roofs.vary_shape({"building": "house", "roof:shape": "hipped"}, "hipped", house, 6.0, 3, None, True) == "hipped"
    nave = Polygon([(0, 0), (40, 0), (40, 20), (0, 20)])
    naves = {roofs.vary_shape({"building": "warehouse"}, "flat", nave, 8.0, i, None, False) for i in range(300)}
    assert {"flat", "gabled", "round"} <= naves
    # Lo que no es casa, nave ni galpón sigue con su forma.
    assert roofs.vary_shape({"building": "apartments"}, "flat", house, 12.0, 1, None, False) == "flat"
    assert roofs.vary_shape({"building": "warehouse"}, "flat", nave, 20.0, 1, None, False) == "flat"  # muy alta


def test_pitch_follows_material():
    assert roofs.pitch("gabled", "metal", 30.0, 1) < 20.0
    assert roofs.pitch("gabled", "slate", 30.0, 1) > 30.0
    assert roofs.pitch("gabled", "thatch", 30.0, 1) > 40.0
    assert 8.0 <= roofs.pitch("gabled", "tiles", 30.0, 5) <= 55.0


def test_new_roof_textures_and_tints():
    for kind in ("shingles", "concrete", "thatch", "glass"):
        assert kind in textures.ROOF_KINDS
        image = Image.open(io.BytesIO(textures.roof_texture(kind)))
        assert image.size == (512, 512)
        assert ground.roof_tint(None, kind).shape == (3,)
        assert roofs.palette_colour(kind, 3) is not None
        spec = roofs.generated_material(kind)
        assert spec["image"] and spec["size_m"] > 0
    metal = roofs.generated_material("metal")
    assert metal["normal_image"] and metal["metallic"] > 0  # calamina ondulada con relieve
    assert roofs.generated_material("glass")["roughness"] < 0.3
    assert roofs.palette_colour("flat", 1) is None


def test_roof_colour_excludes_shadows_and_grass():
    grass = [[60, 120, 70]] * 6
    zinc = [[127, 137, 150]] * 6
    assert roofs.observed_colour(grass) is None
    assert roofs.observed_colour(zinc[:3]) is None
    assert roofs.observed_colour(grass + zinc, direct=True) is None
    np.testing.assert_array_equal(roofs.observed_colour(grass + zinc + [[20, 20, 20]]), zinc[0])
    np.testing.assert_array_equal(roofs.observed_colour(zinc, direct=True), zinc[0])
    assert roofs.tagged_material({"roof:garden": "yes"}, False) == "green"
    assert roofs.tagged_material({"roof:material": "turf"}, True) == "green"
    np.testing.assert_array_equal(roofs.fallback_colour("flat", 8), roofs.fallback_colour("flat", 8))
    assert not np.allclose(roofs.fallback_colour("flat", 8), roofs.fallback_colour("flat", 9))
