import numpy as np
import pytest

from mapgen import traffic, vehicles


@pytest.mark.parametrize("kind", ["van", "bus", "truck"])
def test_near_fleet_uses_same_surfaces_and_footprint(kind):
    near = vehicles.build(kind, 1, detail="high")
    far = vehicles.build(kind, 1, detail="full")
    assert set(near) == set(far) == {"paint", "glass"}
    total = 0
    for mesh in near.values():
        pos, normals, _, _, idx = mesh.arrays()
        faces = idx.reshape(-1, 3)
        tri = pos[faces]
        cross = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        assert np.all((cross * normals[faces[:, 0]]).sum(axis=1) > 0)
        total += len(faces)
    assert sum(len(m.arrays()[-1]) // 3 for m in far.values()) < total < 1400
    points = np.concatenate([m.arrays()[0] for m in near.values()])
    length, width = vehicles.SIZES[kind]
    assert np.ptp(points[:, 0]) <= length + .15
    assert np.ptp(points[:, 1]) <= width + .1


def test_occupied_entrance_is_not_a_stall():
    edge = dict(in_model=True, car=True, highway="service", lanes=1, lanes_forward=1, lanes_backward=1,
                width=3.8, points=[[0, 0, 0], [0, 0, -24]])
    graph = {"edges": [edge]}
    spots = [(0, 10, 0), (5, 10, 0), (3, 18, 0)]
    kinds = [("sedan", 0)] * 3
    assert traffic.obstructed_stalls(graph, spots, kinds) == {0, 2}
    edge["bridge"] = True
    assert not traffic.obstructed_stalls(graph, spots, kinds)
