"""Aircraft clearance, provenance and LOD checks on the three licensed extracts."""

import gzip
import json
from pathlib import Path

import numpy as np
import pytest
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

from mapgen import aircraft, airfield, airparking, airside, runway_data
from mapgen.geo import Projection
from mapgen.osm import Feature, parse_osm
from mapgen.terrain import flat_heightfield


@pytest.mark.parametrize("kind", aircraft.SIZES)
def test_mesh(kind):
    close = aircraft.model(kind)
    far = aircraft.model(kind, False)
    assert far.triangle_count < close.triangle_count < 3000
    positions, normals, _, _, _ = close.arrays()
    assert np.allclose(np.ptp(positions, axis=0), aircraft.SIZES[kind], atol=0.04)
    assert np.allclose(np.linalg.norm(normals, axis=1), 1, atol=1e-5)
    hull = airparking.envelope(kind, np.zeros(2), np.array([1.0, 0.0]))
    assert all(hull.covers(Point(p[:2])) for p in positions)


@pytest.mark.parametrize(
    "site,lat,lon,r",
    [("SCEL", -33.391, -70.794, 2150), ("EGKA", 50.8355, -0.296, 800), ("EETN", 59.4133, 24.8365, 2400)],
)
def test_aircraft_at_mapped_stands(site, lat, lon, r):
    proj = Projection(lat, lon)
    path = Path(__file__).parents[1] / "examples" / "airports" / (site + ".json.gz")
    with gzip.open(path) as data:
        fs = parse_osm(json.load(data), proj)
    items, checks = runway_data.measure(airside.axes(fs), proj)
    items, audit = runway_data.apron_evidence(items, checks, proj)
    widths = {
        f.tags.get("ref"): airfield.width_of(f)
        for f in items
        if f.kind == "taxiway" and f.tags.get("aeroway") == "taxiway"
    }
    dims = {row["ref"]: (row["length_m"], row["width_m"]) for row in checks}
    if site == "SCEL":
        assert dims == {"17R/35L": (3800, 45), "17L/35R": (3750, 55)}
        assert widths["A"] == 36 and widths["T"] == 23
        assert audit["disputed"] > 0
    elif site == "EETN":
        assert dims == {"08/26": (3480, 45)}
        assert widths["A"] == 23 and widths["D"] == 18 and widths["Y2"] == 10
    else:
        assert dims["02/20"] == (1036, 18)
        assert not audit
    aprons = unary_union([f.geom for f in items if f.kind == "apron"])
    buildings = unary_union([f.geom for f in fs if f.kind == "building"])
    strip = airside.clearance(items)
    blocked = unary_union(
        [strip, buildings]
        + [f.geom.buffer(airfield.width_of(f) / 2) for f in items if f.kind == "taxiway"]
        + [f.geom.buffer(2.5) for f in items if f.kind == "jet_bridge"]
    )
    hf = flat_heightfield(-r, -r, 2, 2, r * 2, r * 2)
    args = buildings, box(-r, -r, r, r), strip, aprons, hf, 1
    planes = airparking.plan(items, *args)
    assert planes == airparking.plan(items[::-1], *args)
    assert 15 <= len(planes) <= 90 if site != "EGKA" else 3 <= len(planes) < 20
    if site == "EGKA":
        assert {p[0] for p in planes} == {"light"}
    else:
        assert {"jet", "stretch"} <= {p[0] for p in planes}
    if site == "SCEL":
        assert {"wide", "freight"} <= {p[0] for p in planes}
    if site == "EETN":
        assert {"regional", "turboprop"} <= {p[0] for p in planes}
    occupied = []
    for kind, (x, y, z, yaw, *_), anchor in planes:
        assert any(f.osm_id == anchor and f.kind in ("parking_position", "jet_bridge") for f in items)
        hull = airparking.envelope(kind, np.array([x, y]), np.array([np.cos(yaw), np.sin(yaw)]))
        assert hull.disjoint(blocked)
        assert all(hull.distance(other) >= 2 for other in occupied)
        occupied.append(hull)
    levels = list(airparking.nodes(planes, 0, True, True))
    for near, far in zip(levels[::2], levels[1::2]):
        assert near.extras["mapgen_range"] == far.extras["mapgen_range_begin"]
        assert np.array_equal(near.instances, far.instances)


def test_reference_alone_never_moves_an_unrelated_runway():
    f = Feature("runway", LineString([(0, 0), (0, -3750)]), {"ref": "17L/35R"})
    _, checks = runway_data.measure([f], Projection(0, 0))
    assert checks[0]["width_source"] == "estimated"
    assert "airport" not in checks[0]
    assert not airparking.plan([f], Polygon(), box(-500, -500, 500, 500), Polygon(), Polygon(), None, 1)


def test_evidence_and_span_limits():
    select = airparking.families
    assert "wide" not in select({}, 100, True, 3800, 3)
    assert "wide" in select({"mapgen:stand_code": "E"}, 100, True, 3800, 3)
    assert "wide" not in select({"mapgen:stand_code": "E", "maxwingspan": "50"}, 100, True, 3800, 3)
    assert select({"cargo": "yes", "maxwingspan": "42"}, 100, False, 3000, 1) == []
    assert select({"cargo": "yes"}, 100, False, 3000, 1) == ["freight"]
    assert select({"maxwingspan": "25"}, 33, False, 2000, 1) == ["regional"]


def test_unrelated_airport_or_ambiguous_audit_never_imports_widths():
    f = Feature("taxiway", LineString([(0, 0), (0, 200)]), {"ref": "A", "aeroway": "taxiway"})
    for audit in ([], [{"airport": "XXXX"}], [{"airport": "SCEL"}, {"airport": "EETN"}]):
        assert runway_data.apron_evidence([f], audit, Projection(0, 0)) == ([f], {})
