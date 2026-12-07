"""Muros y barandas de los viaductos ferroviarios: de corrido entre tramos de un corredor y entre vías vecinas."""

import io

import numpy as np
import pytest
from PIL import Image
from shapely.geometry import LineString, box

from mapgen import rails
from mapgen.geo import Projection
from mapgen.osm import Feature
from mapgen.rules import load_rules
from mapgen.terrain import HeightField, sample_points


def _slope_hf(x0, x1, y0=-150.0, y1=150.0, step=4.0):
    """Relieve en pendiente suave (2 %) con una hondonada en x = 0..80, solo entre x0 y x1."""
    xs = np.arange(x0, x1 + step / 2, step)
    ys = np.arange(y0, y1 + step / 2, step)
    return HeightField(x0, y0, step, step, np.tile(_ground(xs), (len(ys), 1)))


def _ground(x):
    x = np.asarray(x, dtype=np.float64)
    return 0.02 * x - 6.0 * np.exp(-(((x - 40.0) / 25.0) ** 2))


def _viaduct(area, hf, far_ground):
    feats = [
        Feature("rail", LineString([(-600, 0), (600, 0)]), {"railway": "rail", "bridge": "viaduct", "layer": "1"}, 1),
        Feature("road", LineString([(-30, -140), (-30, 140)]), {"highway": "primary"}, 2),
        Feature("road", LineString([(30, -140), (30, 140)]), {"highway": "primary"}, 3),
    ]
    rules = load_rules()
    return rails.build(rails.plan(feats, rules), feats, hf, area, rules, 8.0, None, far_ground=far_ground)


def test_grade_envelope_bridges_dips_but_follows_rises():
    s = np.arange(0.0, 200.0, 10.0)
    ground = np.zeros(len(s))
    ground[8:12] = -10.0  # quebrada de 40 m
    env = rails.grade_envelope(s, ground, 0.03)
    assert env.min() >= -0.03 * 25 - 1e-9  # baja a lo más 3 % hacia el medio de la quebrada
    assert env[0] == 0.0 and env[-1] == 0.0
    hill = np.where(s > 100, 5.0, 0.0)
    assert np.all(rails.grade_envelope(s, hill, 0.03) >= hill)  # nunca bajo el terreno


def test_long_viaduct_has_the_same_height_on_both_sides_of_a_seam():
    """Dos tramos con relieves distintos (cada uno cubre su lado) ven el mismo viaducto de 1,2 km: en el corte, misma altura."""
    far = lambda x, y: _ground(x)  # noqa: E731 - la elevación de la fuente, igual en cualquier tramo
    west = _viaduct(box(-140, -140, 20, 140), _slope_hf(-300, 100), far)
    east = _viaduct(box(-20, -140, 140, 140), _slope_hf(-100, 300), far)
    for x in (-10.0, 0.0, 10.0):
        assert west.tracks[0].height([x], [0.0])[0] == pytest.approx(east.tracks[0].height([x], [0.0])[0], abs=0.02)
    # Los muros del tablero también calzan: el canto más alto a cada lado del corte es el mismo.
    top = lambda out: out.meshes["RailBridges"].arrays()[0]  # noqa: E731
    a, b = top(west), top(east)
    near_a, near_b = a[np.abs(a[:, 0]) < 7.0], b[np.abs(b[:, 0]) < 7.0]
    assert near_a[:, 2].max() == pytest.approx(near_b[:, 2].max(), abs=0.05)


def test_deck_stays_above_the_ground_and_meets_it_at_the_ends():
    s = np.arange(0.0, 301.0, 6.0)
    xy = np.column_stack([s, np.zeros(len(s))])
    terrain = _ground(s - 100.0) + 0.4  # el mapa difiere un poco de la fuente
    deck = rails.deck_profile(s, xy, terrain, lambda x, y: _ground(x - 100.0), 0.03)
    assert np.all(deck >= terrain - 1e-9)
    assert deck[0] == pytest.approx(terrain[0], abs=0.05) and deck[-1] == pytest.approx(terrain[-1], abs=0.05)
    # Sobre la hondonada no baja más de lo que deja la pendiente de la vía.
    assert np.diff(deck[(s > 60) & (s < 240)]).min() > -0.03 * 6 - 0.05
    # Si la fuente falla, se queda con el terreno del mapa.
    def broken(x, y):
        raise RuntimeError("sin red")

    assert np.all(np.isfinite(rails.deck_profile(s, xy, terrain, broken, 0.03)))


def test_parapet_between_tracks_opens_only_where_the_neighbour_has_a_deck_at_the_same_height():
    feats = [
        Feature("rail", LineString([(-120, 0), (120, 0)]), {"railway": "rail", "bridge": "viaduct", "layer": "1"}, 1),
        # vecina: en el viaducto solo entre -40 y 40; el resto va a nivel
        Feature("rail", LineString([(-120, 4.5), (-40, 4.5)]), {"railway": "rail"}, 2),
        Feature("rail", LineString([(-40, 4.5), (40, 4.5)]), {"railway": "rail", "bridge": "viaduct", "layer": "1"}, 3),
        Feature("rail", LineString([(40, 4.5), (120, 4.5)]), {"railway": "rail"}, 4),
        Feature("road", LineString([(0, -120), (0, 120)]), {"highway": "secondary"}, 5),
    ]
    rules = load_rules(overrides={"rails": {"max_grade": 0.5}})  # la vecina baja de golpe a tierra
    hf = HeightField(-140, -140, 4.0, 4.0, np.zeros((71, 71)))
    out = rails.build(rails.plan(feats, rules), feats, hf, box(-130, -130, 130, 130), rules, 8.0, None)
    main = next(span for span in out.spans if span.line.length > 200)
    left = main.open_left
    mid = np.abs(main.xy[:, 0]) < 30
    far = np.abs(main.xy[:, 0]) > 70
    assert left[mid].all()  # junto al tablero vecino, sin baranda entre los dos
    assert not left[far].any()  # donde la vecina ya bajó, el muro sigue de corrido
    assert not main.open_right.any()


def test_sample_points_reads_each_point_the_same_alone_or_in_a_batch():
    class Tiles:
        def get_many(self, urls, **kwargs):
            out = []
            for url in urls:
                z, x, y = (int(v) for v in url.rsplit(".", 1)[0].split("/")[-3:])
                img = np.zeros((256, 256, 3), np.uint8)
                img[..., 0] = 128
                img[..., 1] = (np.arange(256)[None, :] + x * 7 + y * 3) % 256
                buf = io.BytesIO()
                Image.fromarray(img).save(buf, format="PNG")
                out.append(buf.getvalue())
            return out

    proj = Projection(-33.5, -70.6)
    xs = np.linspace(-3000, 3000, 41)
    batch = sample_points(Tiles(), proj, xs, xs * 0.5)
    alone = np.array([sample_points(Tiles(), proj, [x], [x * 0.5])[0] for x in xs[::5]])
    assert batch[::5] == pytest.approx(alone)
