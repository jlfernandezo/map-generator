import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from mapgen import public_views as views
from mapgen.geo import Projection

DOC = Path(__file__).resolve().parents[1] / "docs/public_facades/survey"


def photo(city, name):
    return np.asarray(Image.open(DOC / f"{city}-{name}.png"))


@pytest.mark.parametrize("city", ["lyon", "lille"])
def test_withheld_panorama_and_different_real_school(city):
    source = photo(city, "source")
    report = next(iter(json.loads((DOC / f"{city}-report.json").read_text()).values()))
    check = photo(city, "check")
    assert report["holdout"]["id"] not in {r["id"] for r in report["sources"]}
    assert views.agreement(source, check) == pytest.approx(
        report["holdout"]["agreement"], abs=0.001
    )
    assert (
        views.agreement(source, photo("lille" if city == "lyon" else "lyon", "check"))
        < 0.65
    )
    assert views.agreement(source, np.full_like(source, 110)) == 0
    width = report["width_m"] * 0.52
    assert len(views.ridges(check, width)) == report["holdout"]["ridges"]


def scene(lat=0, lon=0):
    p = Projection(lat, lon)

    def way(i, y0, y1, kind):
        return dict(
            type="way",
            id=i,
            tags={"building": kind, "building:levels": "2"},
            geometry=[
                dict(zip(("lat", "lon"), p.to_geo(x, y)))
                for x, y in [(-8, y0), (8, y0), (8, y1), (-8, y1), (-8, y0)]
            ],
        )

    rows = [
        dict(
            id=str(x),
            properties={
                "license": "CC0-1.0",
                "quality:horizontal_accuracy": 1,
                "geovisio:producer": "example",
                "datetime": "2024-01-01",
                "pers:interior_orientation": {"field_of_view": 360},
                "view:azimuth": 0,
            },
            geometry={"coordinates": p.to_geo(x, -9)[::-1]},
            assets={"sd": {"href": "test"}},
        )
        for x in [0, 2, 4]
    ]
    return (
        p,
        dict(elements=[way(111, 0, 12, "school")]),
        dict(features=rows),
        way(222, -6, -3, "house"),
    )


@pytest.mark.parametrize("latitude", [-41, 0, 48])
def test_visibility_accuracy_license_and_duplicate_positions(latitude):
    p, data, cat, blocker = scene(latitude, 70)
    assert len(views.candidates(data, p, cat)) == 3
    cat["features"][0]["properties"]["license"] = "unknown"
    cat["features"][1]["properties"]["quality:horizontal_accuracy"] = 12
    assert len(views.candidates(data, p, cat)) == 1
    data["elements"].append(blocker)
    assert not views.candidates(data, p, cat)


def test_independent_check_does_not_select_or_change_texture(monkeypatch):
    p, data, cat, _ = scene()
    imgs = [photo("lille", "source"), photo("lyon", "source"), photo("lille", "check")]
    monkeypatch.setattr(
        views, "read_view", lambda fetch, row, folder: imgs[int(row["id"]) // 2]
    )
    monkeypatch.setattr(views, "rectify", lambda rgb, *args: rgb)
    rules, report = views.survey(data, p, cat, None)
    entry = report["way/111"]
    assert entry["confidence"] == "low" and entry["holdout"]["agreement"] < 0.65
    raw = rules["tags"]["way/111"]["mapgen:survey"]
    shape = views.parse_osm(data, p)[0].geom
    assert views.panel(shape, p, None, raw, 0, 7)
    assert not views.panel(shape, p, lambda a, b: True, raw, 0, 7)
    assert not views.panel(shape, p, None, raw, 0, 4)
    assert not views.panel(shape, Projection(0.01, 0.01), None, raw, 0, 7)
    assert not views.panel(shape, p, None, "{}", 0, 7)
    imgs[2] = imgs[1]
    assert views.survey(data, p, cat, None)[0] == {"tags": {}}
    cat["features"] = cat["features"][:1] * 3
    assert len(list(views.select(views.candidates(data, p, cat)))) == 1
