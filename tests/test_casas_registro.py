from dataclasses import replace
from types import SimpleNamespace

import pytest
from shapely.geometry import Point, box

from mapgen.casas_registro import Register, decisions


def run(record, extra=None):
    p = box(0, 0, 10, 10)
    return decisions([dict(source_id="s", osm_id=3, status="matched"), dict(status="fallback")],
                     {"s": SimpleNamespace(identifier="s", footprint=p, height=8)},
                     {"s": record, **(extra or {})},
                     {3: SimpleNamespace(tags={"building": "yes"}, geom=p)})["s"]


home = Register("agency", "b", "residential", ("a",), (Point(2, 2),), ("s",), units=1)


def test_registered():
    assert run(home)["accepted"]
    assert not run(home)["entrance_xy_m"]
    assert run(replace(home, entrances=(("a", Point(0, 2)),)))["entrance_xy_m"] == {"a": [0., 2.]}
    assert not run(replace(home, entrances=(("a", Point(5, 5)),)))["entrance_xy_m"]


@pytest.mark.parametrize("changes", [dict(use="mixed"), dict(use="nonresidential"), dict(addresses=()),
                                    dict(active=False), dict(units=3), dict(units=None), dict(points=()),
                                    dict(points=(Point(0, 0),)), dict(points=(Point(-1, 5),))])
def test_fallback(changes):
    assert not run(replace(home, **changes))["accepted"]


def test_repeated_identifiers():
    other = replace(home, building="c", addresses=("other",), parts=("part",))
    assert run(home, {"second": other})["accepted"]
    for changes in [dict(building="b"), dict(addresses=("a",)), dict(parts=("s",))]:
        assert run(home, {"second": replace(other, **changes)})["reason"] == "ambiguous"
