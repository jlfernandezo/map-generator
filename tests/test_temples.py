"""Templos con orientación, cubiertas, siluetas y datos parciales."""
import json
from pathlib import Path

import numpy as np
import pytest
from shapely.geometry import box, Polygon

from mapgen import iconic, temples
from mapgen.geo import Projection
from mapgen.osm import parse_osm


def build(tags, kind="church", poly=None, mapped=False, details=True):
    if poly is None:
        poly = box(-10, -20, 10, 20)
    return temples.decorate(kind, poly, 5, 15, 18, tags, np.ones(3), None, None, mapped, details)


@pytest.mark.parametrize("base", [-42, 0, 217])
def test_pointed_arch_is_independent_of_elevation(base):
    mesh = iconic.Pieces().trim
    iconic.arch_opening(mesh, [0, 0], [0, -1], [1, 0], base, 2, 4, iconic.DARK, pointed=True)
    z = mesh.arrays()[0][:, 2]
    assert z.min() == base and z.max() == base+4


def test_orientation_uses_actual_recessed_wall_in_both_windings():
    plan = Polygon([(-8, -10), (-5, -10), (-5, -6), (5, -6), (5, -10), (8, -10), (8, 10), (-8, 10)])
    for poly in [plan, plan.reverse()]:
        row = temples.faces(poly, temples.bearing("S"), (0, 30))[0]
        np.testing.assert_allclose(row[3], [0, -6])
        np.testing.assert_allclose(row[4], [0, -1])
    np.testing.assert_allclose(temples.bearing("NW"), temples.bearing("315°"))
    assert temples.bearing("nan") is None


def test_tower_evidence_and_budget():
    tags = {"entrance:direction": "S", "tower:height": "42 m", "mapgen:towers": "2"}
    full = build(tags)
    assert len(full.towers) == 2
    assert all(box(-10, -20, 10, 20).covers(shape) for shape, _, _ in full.towers)
    assert full.metal.arrays()[0][:, 2].max() == pytest.approx(47)
    assert not build(tags, mapped=True).towers
    assert not build({**tags, "tower": "no"}).towers
    assert not build({"building": "chapel"}).towers
    assert not build({"tower:height": "-30"}).towers
    assert "minarets" not in build({**tags, "minaret": "no"}, "mosque").counts
    low = build(tags, details=False)
    assert low.towers == full.towers and low.glass.empty and "portals" not in low.counts
    assert build({"mapgen:tiers": "2"}, poly=box(0, 0, 200, 150)).counts["temple_windows"] <= 36


def test_mapped_dome_and_courtyard_are_respected():
    tags = {"mapgen:dome_height": "25"}
    assert "domes" in build(tags, "mosque").counts
    assert "domes" not in build({**tags, "roof:shape": "onion"}, "mosque").counts
    court = box(-10, -20, 10, 20).difference(box(-5, -5, 5, 5))
    assert "domes" not in build(tags, "mosque", court).counts
    assert not temples.applies("hospital", tags, None)
    assert not temples.applies("church", {}, "gothic")


def test_real_outlines():
    folder = Path(__file__).parents[1] / "examples" / "temples"
    rules = json.loads((folder/"rules.json").read_text())["tags"]
    for code, site in json.loads((folder/"footprints.json").read_text()).items():
        item, = parse_osm({"elements": [site["way"]]}, Projection(site["lat"], site["lon"]))
        tags = {**item.tags, **rules[f"way/{item.osm_id}"]}
        kind = iconic.kind(tags, "worship", float(tags["height"]), item.geom.area, code.lower())
        assert temples.applies(kind, tags, None)
        height = float(tags["height"])
        p = temples.decorate(kind, item.geom.simplify(.15), 0, height-float(tags.get("roof:height", 0)), height,
                             tags, np.ones(3), None, None, False, True)
        assert p.counts["portals"] == (3 if code == "CL" else 1)
        assert p.counts.get("bell_towers", 0) == (2 if code == "CL" else 0)
        assert p.counts.get("minarets", 0) == (1 if code == "NZ" else 0)
        assert p.counts.get("domes", 0) == (0 if code == "GB" else 1)
        assert sum(m.triangle_count for m in (p.trim, p.solid, p.glass, p.metal)) < 2200
