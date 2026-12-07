"""Faja de la vía (``mapgen.trackside``): balasto con historia, maleza, canaleta, cierre y armarios."""

import io

import numpy as np
from PIL import Image
from shapely.geometry import LineString, Point, Polygon, box

from mapgen import rails, streets, textures, trackside
from mapgen.osm import Feature
from mapgen.rules import load_rules
from mapgen.terrain import HeightField


def _flat(size=140.0):
    return HeightField(-size, -size, 4.0, 4.0, np.zeros((int(size / 2) + 1, int(size / 2) + 1)))


def _scene(feats, overrides=None, buildings=None):
    area = box(-130, -130, 130, 130)
    hf = _flat()
    rules = load_rules(overrides=overrides)
    tracks = rails.plan(feats, rules)
    built = streets.build_streets(feats, hf, area, rules, [], Polygon(), 8.0, reserved=rails.corridor(tracks))
    railway = rails.build(tracks, feats, hf, area, rules, 8.0, built)
    side = trackside.build(tracks, feats, hf, area, rules, built.carriage, buildings)
    return railway, side, tracks


def test_atlas_has_four_columns_with_transparency_and_stays_inside_them():
    image = Image.open(io.BytesIO(textures.trackside_atlas()))
    assert image.mode == "RGBA" and image.size == (512, 512)
    alpha = np.asarray(image)[..., 3]
    col = 512 // textures.TRACKSIDE_COLUMNS
    for k in range(textures.TRACKSIDE_COLUMNS):
        cell = alpha[:, k * col : (k + 1) * col]
        assert 0.02 < (cell > 128).mean() < 0.9  # cada dibujo es calado
        assert cell[:, :3].max() == 0 and cell[:, -3:].max() == 0  # margen vacío: el mipmap no mezcla columnas
    u = textures.trackside_uv("edge", np.array([0.0, 1.0]))
    assert 0.5 < u[0] < u[1] < 0.75


def test_ballast_tone_varies_along_the_track_and_is_repeatable():
    s = np.arange(0.0, 600.0, 6.0)
    a, b = trackside.ballast_tone(5, s, rails.BALLAST), trackside.ballast_tone(5, s, rails.BALLAST)
    assert np.array_equal(a, b) and a.shape == (len(s), 3)
    assert 0.02 < np.ptp(a[:, 0]) < 0.15  # cambia por tramos, sin saltar a otro material
    assert not np.allclose(a, trackside.ballast_tone(6, s, rails.BALLAST))
    assert (trackside.flank_tone(a)[:, 2] < a[:, 2]).all()  # los taludes, más pardos


def test_ballast_carries_per_sample_colour():
    railway, _, _ = _scene([Feature("rail", LineString([(-120, 0), (120, 0)]), {"railway": "rail"}, 11)])
    colours = railway.meshes["Ballast"].arrays()[3]
    assert len(np.unique(np.round(colours[:, 0], 3))) > 5


def test_subway_is_tidier_than_a_freight_line():
    sub = [Feature("rail", LineString([(-120, 0), (120, 0)]), {"railway": "subway"}, 21)]
    freight = [Feature("rail", LineString([(-120, 0), (120, 0)]), {"railway": "rail", "usage": "freight"}, 21)]
    _, a, tracks_a = _scene(sub)
    _, b, tracks_b = _scene(freight)
    rule = load_rules()["trackside"]
    assert trackside.weediness(tracks_a[0], rule) < trackside.weediness(tracks_b[0], rule)
    assert len(a.tufts) < len(b.tufts) and a.weed_m <= b.weed_m and b.weed_m > 50


def test_no_weeds_fence_or_trough_on_a_viaduct():
    feats = [
        Feature("road", LineString([(0, -120), (0, 120)]), {"highway": "secondary"}, 1),
        Feature("rail", LineString([(-120, 0), (120, 0)]), {"railway": "rail", "bridge": "yes", "layer": "1"}, 2),
    ]
    _, side, _ = _scene(feats, buildings=box(-100, 20, 100, 40))
    assert side.weed_m == 0 and side.fence_m == 0 and side.trough_m == 0 and not len(side.tufts)
    assert not side.meshes["Decals"].empty  # el óxido y el aceite sí


def test_city_track_gets_one_trough_a_fence_and_cabinets_but_not_where_osm_has_a_wall():
    line = LineString([(-120, 0), (120, 0)])
    feats = [
        Feature("rail", line, {"railway": "subway"}, 31),
        Feature("rail", LineString([(-120, 4), (120, 4)]), {"railway": "subway"}, 32),
        Feature("barrier", LineString([(-120, -5), (0, -5)]), {"barrier": "wall"}, 33),
    ]
    rules = {"trackside": {"cabinet_every": 60.0}}
    _, side, _ = _scene(feats, rules, buildings=box(-120, -25, 120, -15).union(box(-120, 20, 120, 30)))
    assert side.fence_m > 150  # a los dos lados del par, salvo donde OSM ya tiene el muro
    assert side.trough_m > 100 and side.trough_m < 260  # a un solo costado del par
    pos = side.meshes["Decals"].arrays()[0]
    fence_y = pos[pos[:, 2] > 1.0][:, 1]
    assert (fence_y > 4).any() and (fence_y < 0).any()
    on_wall_side = pos[(pos[:, 2] > 1.0) & (pos[:, 1] < 0)]
    assert on_wall_side[:, 0].min() > -4.0  # junto al muro existente no se duplica el cierre
    assert len(side.cabinets) >= 2
    # Nada entre las dos vías salvo maleza baja.
    middle = pos[(pos[:, 1] > 0.5) & (pos[:, 1] < 3.5)]
    assert middle[:, 2].max() < 0.5


def test_disabled_trackside_keeps_the_old_uniform_ballast():
    railway, _, _ = _scene([Feature("rail", LineString([(-120, 0), (120, 0)]), {"railway": "rail"}, 11)], {"trackside": {"enabled": False}})
    colours = railway.meshes["Ballast"].arrays()[3]
    assert np.allclose(colours[:, 0], rails.BALLAST[0])
