"""Ubicación y aspecto del tendido de calle. Geometría sintética."""
import io
import json
import math

import numpy as np
from PIL import Image
from shapely.geometry import LineString, Point, box

from mapgen import luminaires, osm, pole_streets, power, streets
from mapgen.geo import Projection
from mapgen.gltf import MeshBuilder
from mapgen.rules import load_rules


def _scene(lamps):
    rules = load_rules()
    way = streets.classify_way(osm.Feature("road", LineString([(-100, 0), (100, 0)]),
                                           {"highway": "residential", "width": "6"}, 1), rules)
    scene = streets.Streets(ways=[way], carriage=box(-100, -3, 100, 3), props={"lamps": lamps})
    return rules, scene


def test_pole_uses_kerb_without_moving_the_source_or_losing_its_line():
    rules, scene = _scene([(0.6, 3.8, -math.pi/2, "street", 8, 3300)])
    origin = Point(0, 2.5)
    line = LineString([origin, (40, 3.5)])
    data = osm.PowerData([("minor_line", line, {})], [(origin, "pole", {}), (Point(40, 3.5), "pole", {})])
    stats = pole_streets.align(data, scene, [], [], None, box(-80, -80, 80, 80), rules, True)
    assert stats == {"power_curb_adjustments": 1, "power_shared_lamps": 1}
    assert line.coords[0] == (0, 2.5) and data.lines[0][1].coords[0] == data.poles[0][0].coords[0]
    assert not data.poles[0][0].intersects(scene.carriage)
    x, y, yaw, style, height, kelvin = scene.props["lamps"][0]
    assert (x, y) == data.lines[0][1].coords[0] and kelvin == 3300
    assert style == "bracket" and math.sin(yaw) < -0.99 and height == 7.5


def test_avoid_driveways_buildings_and_opposite_lamps():
    rules, scene = _scene([(0, -3.6, math.pi/2, "street", 8, None), (0, 3.6, 0, "heritage", 5, None)])
    data = osm.PowerData(poles=[(Point(0, 2.8), "pole", {})])
    drive = osm.Feature("road", LineString([(0, 0), (0, 9)]), {"service": "driveway"}, 2)
    pole_streets.align(data, scene, [drive], [box(-3, 3, -0.5, 5)], None, box(-20, -20, 20, 20), rules, True)
    assert data.poles[0][0].x > 0
    assert [r[3] for r in scene.props["lamps"]] == ["street", "heritage"]


def test_survey_tags_reach_the_separate_power_query():
    class Fetch:
        def post_form(self, *args, **kw):
            return json.dumps({"elements": [{"type": "node", "id": 72, "lat": 0, "lon": 0,
                                              "tags": {"power": "pole"}}]}).encode()

    rules, scene = _scene([])
    rules["tags"] = {"node/72": {"highway": "street_lamp", "mapgen:lamp_height": "5.6", "material": "wood"}}
    data = osm.fetch_power(Fetch(), -1, -1, 1, 1, Projection(0, 0), rules)
    pole_streets.align(data, scene, [], [], None, box(-20, -20, 20, 20), rules, True)
    assert data.poles[0][2]["material"] == "wood"
    assert scene.props["lamps"][0][3:5] == ("bracket", 5.6)


def test_regional_geometry_colour_and_budget():
    assert len(power.tint_texture()) < 4096
    tex = np.asarray(Image.open(io.BytesIO(power.tint_texture())))
    signatures = set()
    for cc, tags in [("cl", {"pole:shape": "square"}), ("us", {}), ("jp", {"mapgen:coil": "yes"})]:
        spec = power.support_spec("minor_line", {}, tags, cc)
        signatures.add(power.signature(spec))
        mesh = MeshBuilder()
        power.add_support(mesh, 0, 0, 0, (1, 0), spec)
        mapped = power.tint_uv(mesh)
        p, normal, uv, col, idx = mapped.arrays()
        assert len(p) == len(normal) == len(uv) == len(col) and np.isfinite(p).all()
        assert mapped.triangle_count == mesh.triangle_count < 650 and np.all(col == 1)
        assert np.all((uv > 0) & (uv < 1))
        srgb = tex[(uv[:, 1] * 128).astype(int), (uv[:, 0] * 256).astype(int)] / 255
        assert np.mean(np.abs(srgb ** 2.2 - mesh.arrays()[3])) < 0.024
    assert len(signatures) == 3
    arm = luminaires.bracket_lamp()
    assert set(arm) == {"props", "glow"} and sum(m.triangle_count for m in arm.values()) < 300


def test_same_osm_lamp_is_not_left_in_the_lane_when_the_pole_moves():
    rules, scene = _scene([(0, 0, 0, "avenue", 10, 2800)])
    rules["overhead_lines"]["observed_only"] = True
    data = osm.PowerData(poles=[(Point(0, 0), "pole", {"highway": "street_lamp"})])
    pole_streets.align(data, scene, [], [], None, box(-20, -20, 20, 20), rules, True)
    assert len(scene.props["lamps"]) == 1
    x, y, yaw, style, height, kelvin = scene.props["lamps"][0]
    assert style == "bracket" and kelvin == 2800
    assert (x, y) == data.poles[0][0].coords[0] and abs(y) > 3


def test_distribution_silhouette_has_one_shaft_and_one_arm():
    spec = power.support_spec("minor_line", {}, {}, "CL")
    mesh = MeshBuilder()
    power.add_silhouette(mesh, 0, 0, 0, (0, 1), spec)
    assert mesh.triangle_count == 12
    assert mesh.arrays()[0][:, 2].max() >= spec.height


def test_surveyed_distribution_profile_is_independent_of_country():
    tags = {"material": "wood", "pole:shape": "square", "height": "9.3", "mapgen:coil": "yes"}
    specs = [power.support_spec("minor_line", {}, tags, cc) for cc in ("", "us", "jp", "cl", "zz")]
    assert all(s == specs[0] for s in specs)


def test_observed_only_requires_both_mapped_supports_and_a_mapped_line():
    from mapgen.streetlife import power_layout

    area = box(-50, -50, 50, 50)
    line = [("minor_line", LineString([(0, 0), (30, 0)]))]
    poles = [(Point(x, 0), "pole") for x in (0, 30)]
    for lines, nodes, expected in [(line, [], (0, 0)), ([], poles, (2, 0)), (line, poles, (2, 1))]:
        result = power_layout(lines, nodes, area, area, observed_only=True)
        assert tuple(map(len, result)) == expected
