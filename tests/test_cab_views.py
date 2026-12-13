"""Cámara y terreno del corredor con datos sintéticos."""

import numpy as np
import pytest
from shapely.geometry import LineString, box

from mapgen import layers, rails, terrain
from mapgen.gltf import MeshBuilder


def test_cab_views_use_built_rail_height_and_local_axes():
    track = rails.Track(LineString([(0, 0), (0, 100)]), "subway", 1.435, True, 1, osm_id=12)
    track.s = np.arange(101, dtype=float)
    track.xy = np.column_stack([np.zeros_like(track.s), track.s])
    track.rail_top = 10 + track.s * 0.03
    views = rails.cab_views([track], box(-5, 0, 5, 100), eye_m=2.2)
    assert len(views) == 2
    for v in views:
        assert v["osm_id"] == 12
        assert v["position"] == pytest.approx([0, 13.7, -50])
        y = 50 + v["direction"] * 40
        assert v["target"] == pytest.approx([0, 12.2 + y * 0.03, -y])
    assert not rails.cab_views([track], box(-5, 10, 5, 35))


def test_extreme_coastal_void_does_not_pollute_real_slope_or_seabed():
    z = np.tile(np.linspace(-30, 45, 60), (70, 1))
    z[:20] = -1700
    z[35:55, 10:30] = -395
    corrupt = z.copy()
    corrupt[28, 25] = -18100
    corrupt[61:63, 37:39] = -2800
    terrain._repair_pits(corrupt)
    np.testing.assert_allclose(corrupt, z, atol=1.5)
    np.testing.assert_array_equal(corrupt[:20], z[:20])


def test_soft_edge_falls_back_when_fast_rect_clip_fails(monkeypatch):
    import shapely

    def fail(*args):
        raise shapely.errors.GEOSException("degenerate ring")

    monkeypatch.setattr(shapely, "clip_by_rect", fail)
    mesh = MeshBuilder()
    field = terrain.flat_heightfield(0, 0, 11, 11, 1, 1)
    layers.drape_soft(mesh, box(-2, 1, 4, 6), field, (0, 0, 10, 10), 4, 0.02, 2, [1, 1, 1])
    assert not mesh.empty


def test_tracks_tag_does_not_duplicate_an_existing_subway_pair():
    from mapgen.osm import Feature
    from mapgen.rules import load_rules

    rules = load_rules()
    double = Feature("rail", LineString([(0, 0), (100, 0)]), {"railway": "subway", "tracks": "2"}, 1)
    other = Feature("rail", LineString([(100, 3.6), (0, 3.6)]), {"railway": "subway"}, 2)
    assert len(rails.plan([double], rules)) == 2
    pair = rails.plan([double, other], rules)
    assert [track.line for track in pair] == [double.geom, other.geom]
    other.tags["layer"] = "1"
    assert len(rails.plan([double, other], rules)) == 3
    other.tags.pop("layer")
    other.geom = LineString([(0, 3.6), (30, 3.6), (100, 36)])
    assert len(rails.plan([double, other], rules)) == 3


def test_ballast_is_repeatable_with_visible_grain():
    import io
    from PIL import Image

    pattern = rails.ballast_texture()
    assert pattern == rails.ballast_texture()
    gray = np.asarray(Image.open(io.BytesIO(pattern)).convert("L"))
    assert 90 < gray.mean() < 170 and gray.std() > 15


def test_viaduct_station_leaves_both_tracks_open():
    from mapgen.osm import Feature
    from mapgen.rules import load_rules

    features = [Feature("rail", LineString([(-90, y), (90, y)]), {"railway": "subway", "bridge": "viaduct", "layer": "2"}, i)
                for i, y in enumerate((-1.8, 1.8))]
    features.append(Feature("platform", box(-50, -7, 50, 7), {"railway": "platform", "shelter": "yes"}))
    rules = load_rules()
    hf = terrain.flat_heightfield(-100, -100, 51, 51, 4, 4)
    line = rails.build(rails.plan(features, rules), features, hf, box(-80, -20, 80, 20), rules, 8)
    assert line.platforms == line.canopies == 2
    for poly, _, _ in line.platform_spots:
        for track in line.tracks:
            assert poly.distance(track.line) > 1.5
