import pytest
from shapely.geometry import Point, Polygon, box

from mapgen import tree_passages as routes
from mapgen.gltf import MeshBuilder, Node


def fixtures(width=5):
    row = {"id": 27, "points": [[-10, 0, 0], [0, 0, 0], [10, 0, 0]], "width": width}
    edge = dict(
        row,
        osm_id=27,
        id=3,
        kind="path",
        car=False,
        foot=True,
        bridge=False,
        tunnel=False,
    )
    surface = MeshBuilder()
    h = width / 2
    surface.add(
        [[-10, -h, 0], [-10, h, 0], [10, h, 0], [10, -h, 0]],
        [0, 0, 1],
        [0, 1, 2, 0, 2, 3],
    )
    return row, edge, [Node("Paths", [(surface, 0)])]


def plan(width=5, doors=(), blocked=None, origin="tree", site=(0.0, 0.3)):
    row, edge, nodes = fixtures(width)
    record = (*site, {"_record": {"id": "sample"}}, origin, None, 17)
    audit = []
    planted, _index, count = routes.reserve(
        [record],
        list(doors),
        [row],
        Polygon() if blocked is None else blocked,
        nodes,
        lambda: {"edges": [edge]},
        lambda _: 0.77,
        audit,
    )
    return planted, count, audit, row, edge, record


def test_detour_preserves_tree_endpoints_and_graph():
    planted, count, audit, row, edge, record = plan()
    assert planted == [record] and count == 0
    assert audit[0]["reason"] == "lateral_route"
    assert edge["points"] == row["points"]
    assert edge["mapped_points"][::2] == [edge["points"][0], edge["points"][-1]]
    assert routes.axis(edge).distance(Point(*record[:2])) >= 0.77 + 0.625
    assert edge["length"] == pytest.approx(routes.axis(edge).length, abs=0.006)
    assert box(-10, -2.5, 10, 2.5).covers(
        routes.axis(edge).buffer(0.625, cap_style="flat")
    )


@pytest.mark.parametrize(
    "options,why",
    [
        ({"width": 2}, "insufficient_width"),
        ({"doors": [Point(0.12, 0.09)]}, "door_or_gate"),
        (
            {"blocked": box(-1, -3, 1, -0.25).union(box(-1, 0.8, 1, 3))},
            "no_clear_route",
        ),
        ({"site": (-9.0, 0.3)}, "no_clear_route"),
    ],
)
def test_insufficient_evidence_keeps_path_and_reports_exclusion(options, why):
    planted, count, audit, row, edge, _ = plan(**options)
    assert not planted and count == 1 and audit[0]["reason"] == why
    assert "mapped_points" not in row and "mapped_points" not in edge


def test_never_detour_for_generated_fill():
    planted, count, audit, *_ = plan(origin="park")
    assert not planted and count == 1 and not audit


def test_blocked_preferred_side_can_use_opposite_side():
    blocked = box(-1, -3, 1, -0.25)
    planted, count, audit, row, edge, _ = plan(blocked=blocked)
    assert planted and count == 0 and audit[0]["reason"] == "lateral_route"
    assert routes.axis(edge).distance(blocked) >= 0.625
    assert max(y for x, y in routes.axis(row).coords) > 1.6
