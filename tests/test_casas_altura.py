from mapgen.casas_altura import improvement


def test_survey_margin():
    survey = dict(ground_points=400, points=500, interior_m2=100, sample_m2=95,
                  laser_height_m=10., roof_mae_m=.35)
    assert improvement(6., 10., None) == "missing_height_survey"
    assert improvement(6., 10., survey) is None
    assert improvement(10., 8., survey) == "uncertain_improvement"
    assert improvement(9., 10., survey) == "uncertain_improvement"
    assert improvement(6., 10., dict(survey, sample_m2=60)) == "limited_support"
    for field in survey:
        for value in (None, float("nan"), float("inf")):
            assert improvement(6., 10., dict(survey, **{field: value})) is not None
    assert improvement(6., 10., dict(survey, roof_mae_m=2.1)) == "roof_conflict"


def test_neighbour_cascade():
    from types import SimpleNamespace
    from shapely.geometry import box
    from mapgen.casas_altura import protect_neighbours
    features = {i: SimpleNamespace(geom=box(i, 0, i+1, 1)) for i in range(3)}
    solids = {i: SimpleNamespace(footprint=box(i+.3, 0, i+1.3, 1)) for i in range(2)}
    rows = {i: dict(accepted=True, osm_id=i) for i in solids}
    protect_neighbours(rows, solids, features)
    assert all(r["reason"] == "neighbour_overlap" for r in rows.values())
