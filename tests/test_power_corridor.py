"""Cruces y empalmes sintéticos. No son conexiones de una red real."""
import json

import numpy as np
from shapely.geometry import LineString, Point, box

from mapgen import cli, power, rails, scene, streetlife
from mapgen.geo import Projection
from mapgen.gltf import MeshBuilder
from .test_mapgen import FakeFetcher, LAT, LON, read_glb


def test_shared_crossarm_and_reverse_duplicate():
    area = box(-90, -90, 90, 90)
    a, b, c = (-50, 0), (0, 0), (20, 30)
    lines = [("minor_line", LineString(path)) for path in ([a, b], [b, c], [c, b])]
    supports, spans = streetlife.power_layout(lines, [], area, area)
    assert len(supports) == 3 and len(spans) == 2
    assert spans[0][7] is spans[1][6]
    assert np.allclose(spans[0][3], spans[1][2])


def test_voltage_and_local_poles():
    for cc, material in [("CL", "concrete"), ("DE", "concrete"), ("US", "wood")]:
        pole = power.support_spec("minor_line", {"voltage": "400"}, {}, cc)
        assert pole.material == material and pole.design == "pole"
        assert not power.wants_transformer(pole, {"node": {"transformer": "no"}}, 0, 12)
    assert power.voltage_class("line", {"voltage": "400 kV"}) == "extra"
    assert power.support_spec("line", {"voltage": "69000"}, {}, "us", style="tall_pole").design == "monopole"


def test_rail_envelope_and_clipping():
    line = LineString([(0, -10), (0, 10)])
    track = rails.Track(line, "rail", 1.435, False, 0, xy=np.array(line.coords), rail_top=np.array([0.3, 0.3]))
    reserve = power.RailEnvelope([track], 3)
    segment = LineString([(-40, 0), (40, 0)])
    ceiling = reserve.ceiling(segment, 1)
    assert ceiling == 8.3
    spec = power.support_spec("minor_line", {})
    args = (-40, 0, 0), (40, 0, 0), (0, 1), (0, 1), spec, spec
    mesh = MeshBuilder()
    assert power.add_span(mesh, *args, ceiling=ceiling, inside=lambda x, y: x < 15) == 3
    pos = mesh.arrays()[0]
    assert pos[:, 2].min() >= 8.299 and abs(pos[:, 0].max() - 15) < 0.02
    assert power.add_span(MeshBuilder(), *args, ceiling=11) == 0


class CrossingFetcher(FakeFetcher):
    def post_form(self, urls, data, **kwargs):
        proj = Projection(LAT, LON)

        def node(x, y):
            lat, lon = proj.to_geo(x, y)
            return {"lat": float(lat), "lon": float(lon)}

        elements = [{"type": "area", "tags": {"ISO3166-1": "CL"}}]

        def way(tags, points):
            elements.append({"type": "way", "id": len(elements), "tags": tags,
                             "geometry": [node(*p) for p in points]})

        if '"power"' in data["data"]:
            for y, kind, voltage in [(0, "minor_line", "400"), (45, "line", "220000")]:
                points = [(-65, y), (-30, y), (30, y), (65, y)]
                way({"power": kind, "voltage": voltage}, points)
                for x, yy in points:
                    tags = {"power": "pole" if not y else "tower"}
                    if x == -30 and not y:
                        tags["transformer"] = "distribution"
                    elements.append({"type": "node", "id": len(elements), "tags": tags, **node(x, yy)})
        else:
            way({"railway": "rail"}, [(0, -110), (0, 110)])
            way({"highway": "primary", "lanes": "4"}, [(-100, -18), (100, -18)])
        return json.dumps({"elements": elements}).encode()


def export_crossing(path, *args):
    return cli.main(["generate", str(LAT), str(LON), "-r", "80", "-o", str(path),
                     "--resolution", "2", "--flat", "--no-trees", "--no-water", "--quiet", *args])


def test_cli_lod_crossing(tmp_path, monkeypatch):
    monkeypatch.setattr(scene, "Fetcher", CrossingFetcher)
    assert export_crossing(tmp_path / "cross.glb", "--tiles", "80") == 0
    files = list(tmp_path.rglob("tile_*.glb"))
    assert files
    for path in files:
        names = [n.get("name") for n in read_glb(path)["nodes"]]
        if not path.stem.endswith("_lod"):
            assert "PowerDistant" not in names
    assert any("PowerDistant" in [n.get("name") for n in read_glb(path)["nodes"]]
               for path in files if path.stem.endswith("_lod"))
