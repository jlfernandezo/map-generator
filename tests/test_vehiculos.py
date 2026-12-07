"""Vehículos: forma y medidas de cada modelo, y la mezcla del parque (tipo de vía, zona, país, colores)."""

import numpy as np
import pytest
import shapely
from shapely.geometry import Polygon

from mapgen import traffic, vehicles
from mapgen.rules import load_rules


def _rules(country="", **vehicle_rule):
    rules = load_rules()
    rules["country"] = country
    rules["vehicles"].update(vehicle_rule)
    return rules


def _all(meshes):
    return np.concatenate([m.arrays()[0] for m in meshes.values() if not m.empty])


def _winding_ok(mesh) -> bool:
    pos, nrm, _, _, idx = mesh.arrays()
    tri = idx.reshape(-1, 3)
    face = np.cross(pos[tri[:, 1]] - pos[tri[:, 0]], pos[tri[:, 2]] - pos[tri[:, 0]])
    return bool(((face * nrm[tri[:, 0]]).sum(axis=1) > 0).all())


@pytest.mark.parametrize("kind", vehicles.KINDS)
def test_medidas_y_caras(kind):
    length, width = vehicles.SIZES[kind]
    for detail, budget in (("full", 320), ("low", 200)):
        meshes = vehicles.build(kind, 1, detail=detail)
        assert set(meshes) == {"paint", "glass"} and not meshes["glass"].empty  # vidrios y faros en su material
        pos = _all(meshes)
        assert abs(np.ptp(pos[:, 0]) - length) < 0.15, kind
        assert np.ptp(pos[:, 1]) <= width + 0.1  # espejos incluidos
        assert pos[:, 2].min() == pytest.approx(0.0, abs=1e-3)  # las ruedas tocan el suelo
        assert pos[:, 2].max() == pytest.approx(vehicles.HEIGHTS[kind], abs=0.06)
        assert sum(m.triangle_count for m in meshes.values()) <= budget
        assert all(_winding_ok(m) for m in meshes.values())
    assert vehicles.build(kind, 1, detail="low")["paint"].triangle_count < vehicles.build(kind, 1)["paint"].triangle_count


def test_proporciones_entre_tipos():
    h = vehicles.HEIGHTS
    length = {k: v[0] for k, v in vehicles.SIZES.items()}
    assert h["hatch"] < h["suv"] < h["van"] < h["bus"] and h["sedan"] < h["suv"] <= h["pickup"]
    assert length["moto"] < length["hatch"] < length["sedan"] < length["pickup"] < length["truck"] < length["bus"]
    for kind in vehicles.CAR_SPECS:
        profile = Polygon(vehicles.car_profile(kind))
        assert profile.is_valid and profile.convex_hull.area == pytest.approx(profile.area)  # convexo: tapas bien hechas
        spec = vehicles.CAR_SPECS[kind]
        assert 2.4 < spec[4] - spec[5] < 3.4  # distancia entre ejes de un auto


@pytest.mark.parametrize("kind", ["sedan", "suv", "van", "bus"])
def test_pasarruedas(kind):
    """El costado de la carrocería está abierto sobre cada rueda y cerrado más arriba."""
    meshes = vehicles.build(kind, 0)
    pos, nrm, _, col, idx = meshes["paint"].arrays()
    paint = vehicles.PAINTS[0][1] if kind != "bus" else vehicles._srgb(vehicles.BUS_LIVERIES[0][0])
    y_side = pos[:, 1].min() + 0.0
    width = vehicles.SIZES[kind][1]
    tris = idx.reshape(-1, 3)
    faces = []
    for t in tris:
        p = pos[t]
        if np.all(np.abs(p[:, 1] + width / 2) < 1e-4) and nrm[t[0], 1] < -0.9 and np.allclose(col[t[0]], paint, atol=1e-3):
            faces.append(Polygon(p[:, [0, 2]]))
    side = shapely.union_all(faces)
    assert y_side <= -width / 2
    axles = {"sedan": (1.4, -1.32), "suv": (1.4, -1.3), "van": (1.65, -1.55), "bus": (3.4, -2.7)}[kind]
    radius = {"sedan": 0.32, "suv": 0.37, "van": 0.34, "bus": 0.5}[kind]
    for x in axles:
        assert not side.contains(shapely.Point(x, radius))
        assert side.buffer(1e-3).contains(shapely.Point(x, 2 * radius + 0.15))


def test_colores_del_parque():
    fleet = vehicles.Fleet(_rules())
    names = [vehicles.PAINTS[fleet.paint("sedan", vehicles._hash("c", k))][0] for k in range(6000)]
    share = {name: names.count(name) / len(names) for name, *_ in vehicles.PAINTS}
    assert share["white"] > share["black"] > share["red"] > share["green"]
    assert share["white"] + share["black"] + share["grey"] + share["silver"] > 0.7
    assert share["green"] + share["yellow"] + share["beige"] < 0.1
    vans = [vehicles.PAINTS[fleet.paint("van", vehicles._hash("f", k))][0] for k in range(3000)]
    assert vans.count("white") / len(vans) > 0.55  # los furgones son casi todos blancos


def _shares(fleet, highway, zone="", n=6000, bus=0.0, truck=0.0):
    kinds = [fleet.pick(("t", highway, zone, k), highway, zone, bus, truck)[0] for k in range(n)]
    return {kind: kinds.count(kind) / n for kind in set(kinds) | set(vehicles.KINDS)}


def test_mezcla_por_calle_y_zona():
    fleet = vehicles.Fleet(_rules())
    for highway in ("primary", "residential", "motorway", "service"):
        mix = fleet.mix(highway)
        assert sum(mix.values()) == pytest.approx(1.0) and set(mix) == set(vehicles.CAR_KINDS)
    assert fleet.mix("primary")["taxi"] > 2 * fleet.mix("residential")["taxi"]
    assert fleet.mix("primary_link") == fleet.mix("primary")
    plain, industrial = _shares(fleet, "secondary", truck=0.04), _shares(fleet, "secondary", "industrial", truck=0.04)
    assert industrial["van"] > 2 * plain["van"] and industrial["truck"] > 1.8 * plain["truck"] and industrial["pickup"] > plain["pickup"]
    assert _shares(fleet, "secondary", "commercial")["van"] > 1.8 * plain["van"]
    assert abs(sum(plain.values()) - 1.0) < 1e-9
    # Lo mismo con la misma clave.
    assert fleet.pick(("x", 1), "primary", "", 0.1, 0.1) == fleet.pick(("x", 1), "primary", "", 0.1, 0.1)


def test_mezcla_por_pais_y_taxis():
    default, us, vn = (vehicles.Fleet(_rules(c)) for c in ("", "US", "VN"))
    assert us.mix("primary")["pickup"] > 2 * default.mix("primary")["pickup"]
    assert vn.mix("residential")["moto"] > 0.5
    assert vehicles.Fleet(_rules("US", country_mix=False)).mix("primary") == default.mix("primary")
    names = {c: vehicles.TAXI_NAMES[vehicles.Fleet(_rules(c)).paint("taxi", 0.3)] for c in ("CL", "US", "GB", "ZZ")}
    assert names == {"CL": "black_yellow", "US": "yellow", "GB": "black", "ZZ": "white"}
    taxi = vehicles.build("taxi", vehicles.TAXI_NAMES.index("black_yellow"))["paint"]
    cols = taxi.arrays()[3]
    assert all(np.isclose(cols, tone, atol=1e-3).all(axis=1).any() for tone in ((0.018, 0.018, 0.022), (0.85, 0.55, 0.02)))  # negro, techo amarillo
    assert vehicles.model_key("taxi", 2) == "car_taxi_black_yellow"
    # Una regla propia agrega un país.
    rules = load_rules(overrides={"vehicles": {"taxi": {"FR": "blue"}, "country": {"FR": {"moto": 0.2}}}})
    rules["country"] = "FR"
    assert vehicles.TAXI_NAMES[vehicles.Fleet(rules).taxi] == "blue" and vehicles.Fleet(rules).base["moto"] == 0.2


def test_estacionados_sin_motos_ni_buses():
    fleet = vehicles.Fleet(_rules())
    kinds = [fleet.parked((k, 67))[0] for k in range(3000)]
    assert not {"moto", "bus", "truck"} & set(kinds)
    assert kinds.count("taxi") < kinds.count("van") < kinds.count("sedan")
    for kind in set(kinds):
        assert vehicles.SIZES[kind][0] <= 5.15  # caben en un puesto de auto


def test_librea_de_bus():
    data = {"elements": [
        {"type": "relation", "tags": {"route": "bus", "colour": "#C8102E"}, "members": [{"type": "way", "ref": 5}, {"type": "way", "ref": 6}]},
        {"type": "relation", "tags": {"route": "bus", "colour": "blue"}, "members": [{"type": "way", "ref": 5}]},
        {"type": "relation", "tags": {"route": "bus"}, "members": [{"type": "way", "ref": 7}]},
    ]}  # fmt: skip
    counts, tones = traffic.bus_routes(data)
    assert counts == {5: 2, 6: 1, 7: 1} and tones[6] == ("#c8102e",) and len(tones[5]) == 2 and 7 not in tones
    assert traffic.bus_ways(data) == counts
    fleet = vehicles.Fleet(_rules())
    kind, _, livery = fleet.pick(("b", 1), "primary", "", 1.0, 0.0, tones[6])
    assert kind == "bus" and livery == "#c8102e"
    assert vehicles.model_key("bus", 0, livery) == "bus_c8102e" and vehicles.model_key("bus", 0, None, 1) == "bus_1_izq"
    red = vehicles.build("bus", 0, livery)["paint"]
    assert any(np.allclose(c, vehicles._srgb("#c8102e"), atol=1e-3) for c in red.arrays()[3])
    # Sin dato de OSM: la regla del país (Reino Unido: rojo) o las libreas generales.
    gb = vehicles.Fleet(_rules("GB"))
    assert gb.liveries == [("#d0202a", "#d0202a")] and gb.paint("bus", 0.7) == 0
    assert vehicles.normalize_colour("red") is not None and vehicles.normalize_colour("nada") is None


def test_puertas_del_bus_del_lado_de_la_vereda():
    for side in (-1, 1):
        glass = vehicles.build("bus", 0, curb_side=side)["glass"]
        pos, _, _, col, _ = glass.arrays()
        doors = pos[np.all(np.isclose(col, vehicles.GLASS_DOOR), axis=1)]
        assert len(doors) and np.all(np.sign(doors[:, 1]) == side) and doors[:, 2].min() < 0.5


def test_zonas_en_el_transito():
    from tests.test_transito import _edge, _graph

    line = [(0, 0), (3000, 0)]
    rules = load_rules()
    rules["traffic"].update(per_tile=10_000, max=10_000)
    plain = traffic.plan(_graph([_edge(0, 0, 1, line, highway="secondary")]), rules)
    zone = [(shapely.box(-10, -50, 3010, 50), "industrial")]
    busy = traffic.plan(_graph([_edge(0, 0, 1, line, highway="secondary")]), rules, zones=zone)
    vans = lambda vs: sum(v["kind"] == "van" for v in vs) / max(1, len(vs))
    assert vans(busy) > 1.5 * vans(plain)
    assert vehicles.zone_finder(zone)(5.0, 0.0) == "industrial" and vehicles.zone_finder(zone)(5.0, 80.0) == ""
    with_colour = traffic.plan(_graph([_edge(0, 0, 1, line, highway="secondary")]), rules, routes={100: 3}, route_colours={100: ("#2a62b0",)})
    buses = [v for v in with_colour if v["kind"] == "bus"]
    assert buses and all(v["livery"] == "#2a62b0" for v in buses)
    assert not any("livery" in v for v in with_colour if v["kind"] != "bus")
