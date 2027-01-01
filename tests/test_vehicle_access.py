from mapgen import traffic


def test_occupied_entrance_is_not_a_stall():
    edge = dict(in_model=True, car=True, highway="service", lanes=1, lanes_forward=1, lanes_backward=1,
                width=3.8, points=[[0, 0, 0], [0, 0, -24]])
    graph = {"edges": [edge]}
    spots = [(0, 10, 0), (5, 10, 0), (3, 18, 0)]
    kinds = [("sedan", 0)] * 3
    assert traffic.obstructed_stalls(graph, spots, kinds) == {0, 2}
    edge["bridge"] = True
    assert not traffic.obstructed_stalls(graph, spots, kinds)
