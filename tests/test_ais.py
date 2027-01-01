"""Datos deliberadamente sintéticos. La prueba no contacta con ningún proveedor."""

import json
import math

import pytest
from shapely.geometry import box

from mapgen import ais, scene
from mapgen.geo import Projection
from mapgen.osm import Feature
from tests.test_mapgen import LAT, LON, FakeFetcher, read_glb

NOW = "2024-03-08T11:05:00Z"
REPORT = {
    "track": "private-pseudonym",
    "observed_at": "2024-03-08T11:04:10Z",
    "type": 52,
    "civil": True,
    "sensitive": False,
    "heading_deg": 90,
    "sog_kn": 0,
    "lat": LAT,
    "lon": LON,
    "length_m": 28,
    "beam_m": 12,
    "draft_m": 4.5,
    "reference": "center",
}


def fixture(tmp_path, *reports):
    path = tmp_path / "private-source.json"
    path.write_text(
        json.dumps(
            {"schema": "mapgen-ais-1", "attribution": "Synthetic test", "synthetic": True, "reports": reports}
        )
    )
    return path


def plan(path, at=NOW, piers=()):
    return ais.plan(path, at, 300, Projection(LAT, LON), box(-50, -50, 50, 50), piers, 10)


def test_time_cache_and_privacy(tmp_path):
    path = fixture(
        tmp_path,
        {**REPORT, "observed_at": "2024-03-08T11:01:00Z", "heading_deg": 78},
        REPORT,
        {**REPORT, "observed_at": "2024-03-08T11:05:01Z"},
    )
    fixes, info = plan(path)
    assert len(fixes) == 1 and fixes[0].yaw == 0
    assert info["skipped"] == {"outside_time": 1, "superseded": 1}
    assert plan(path, "2024-03-08T13:05:00+02:00")[0] == fixes
    assert not plan(path, "2024-03-08T11:10:02Z")[0]
    with pytest.raises(ValueError):
        plan(path, "2024-03-08T11:05:00")
    assert not plan(path, piers=[box(13, 0, 16, 2)])[0]
    assert not plan(fixture(tmp_path, {**REPORT, "sensitive": True}))[0]


@pytest.mark.parametrize(
    "invalid",
    [
        {"type": 35},
        {"type": 55},
        {"type": 71},
        {"civil": False},
        {"sensitive": None},
        {"heading_deg": 511},
        {"sog_kn": 102.3},
        {"beam_m": 0},
        {"lat": 91},
        {"lon": 181},
        {"heading_deg": 360},
        {"lat": LAT + 0.00043},
        {"antenna_m": {"A": 8, "B": 12, "C": 5, "D": 7}},
        {"observed_at": "bad"},
    ],
)
def test_refusal(tmp_path, invalid):
    assert not plan(fixture(tmp_path, {**REPORT, **invalid}))[0]


def test_offsets_and_course(tmp_path):
    row = {**REPORT, "antenna_m": {"A": 19, "B": 9, "C": 4, "D": 8}}
    fix = plan(fixture(tmp_path, row))[0][0]
    assert (fix.x, fix.y, fix.draft) == pytest.approx((5, -2, 4.5))
    row = {**REPORT, "heading_deg": 511, "sog_kn": 4, "cog_deg": 0}
    fixes, info = plan(fixture(tmp_path, row, {**row, "track": "other"}))
    assert len(fixes) == 1 and info["skipped"] == {"outside_or_overlap": 1}
    assert fixes[0].yaw == pytest.approx(math.pi / 2)
    assert "cog_deg" in fixes[0].metadata and fixes[0].y == 0


def test_snapshot_to_glb(tmp_path, monkeypatch):
    lake = box(-70, -70, 70, 70)
    monkeypatch.setattr(scene, "Fetcher", FakeFetcher)
    monkeypatch.setattr(scene, "parse_osm", lambda *_: [Feature("water", lake, {"natural": "water"}, 1)])

    def no_mixing(*args):
        pytest.fail("AIS y amarres procedurales mezclados")

    monkeypatch.setattr(scene, "fetch_moorings", no_mixing)
    path = fixture(tmp_path, {**REPORT, "name": "redacted", "api_key": "dontpublish"})
    out = tmp_path / "map.glb"
    result = scene.generate(
        scene.Options(
            lat=LAT,
            lon=LON,
            radius=75,
            output=str(out),
            visual="high",
            resolution=2,
            texture_size=128,
            download_textures=False,
            ais_snapshot=str(path),
            ais_at=NOW,
        )
    )
    doc = read_glb(out)
    assert result["ais"]["rendered"] == 1 and result["ais"]["synthetic"]
    assert "Synthetic test" in result["attribution"]
    for secret in ("private-pseudonym", "private-source", "redacted", "dontpublish"):
        assert secret not in json.dumps([doc, result])
    near, far = [n for n in doc["nodes"] if "_AIS_" in n["name"]]
    assert near["extras"]["mapgen_ais"] == far["extras"]["mapgen_ais"]
    assert near["extras"]["mapgen_vessel"]["draft"] == 4.5
    assert near["translation"] == far["translation"]


def test_authorized_fintraffic_subset():
    from examples.ais_fintraffic import snapshot

    records = {
        "features": [
            {
                "geometry": {"type": "Point", "coordinates": [24, 60]},
                "properties": {"mmsi": 12, "timestampExternal": 1700000000000, "heading": 80, "sog": 3},
            }
        ]
    }
    meta = [
        {
            "mmsi": 12,
            "shipType": 60,
            "referencePointA": 20,
            "referencePointB": 10,
            "referencePointC": 4,
            "referencePointD": 5,
            "draught": 32,
            "name": "secret",
            "timestamp": 1700000000000,
        }
    ]
    assert not snapshot(records, meta, set())["reports"]
    data = snapshot(records, meta, {12})
    assert "secret" not in json.dumps(data) and "mmsi" not in json.dumps(data)
    report = data["reports"][0]
    assert (report["draft_m"], report["length_m"], report["beam_m"]) == (3.2, 30, 9)
    assert report["lat"] == 60 and report["lon"] == 24 and report["track"] == "P1"
