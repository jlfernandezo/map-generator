"""Batería mundial: genera lugares reales de todos los continentes y compara con la referencia guardada.

Usa la red y tarda varios minutos, así que solo corre si se pide:

    MAPGEN_WORLD=1 python -m pytest tests/test_world.py

Los datos de OpenStreetMap cambian con el tiempo: las cuentas se comparan con holgura. Si un cambio
del programa mueve los números a propósito, ``python tests/world/snapshot.py --update`` renueva la referencia.
"""

import json
import os
import tempfile
from pathlib import Path

import pytest

HERE = Path(__file__).parent / "world"
PLACES = json.loads((HERE / "places.json").read_text())
EXPECTED = json.loads((HERE / "expected.json").read_text()) if (HERE / "expected.json").exists() else {}

pytestmark = pytest.mark.skipif(not os.environ.get("MAPGEN_WORLD"), reason="usa la red; se activa con MAPGEN_WORLD=1")


def close(got: float, want: float, relative: float, absolute: float) -> bool:
    return abs(got - want) <= max(absolute, relative * abs(want))


def differences(got: dict, want: dict) -> list[str]:
    """Qué cambió más de lo tolerable entre lo generado y la referencia."""
    out = [f"{key}: {got[key]!r} en vez de {want[key]!r}" for key in ("country", "driving_side", "context") if got[key] != want[key]]
    if not close(got["relief_m"], want["relief_m"], 0.25, 5.0):
        out.append(f"relieve: {got['relief_m']} m en vez de {want['relief_m']} m")
    for key, value in want["stats"].items():
        if not close(got["stats"].get(key, 0), value, 0.35, 8):
            out.append(f"{key}: {got['stats'].get(key, 0)} en vez de {value}")
    for key in set(want["surfaces"]) | set(got["surfaces"]):
        if not close(got["surfaces"].get(key, 0.0), want["surfaces"].get(key, 0.0), 0.0, 0.15):
            out.append(f"suelo {key}: {got['surfaces'].get(key, 0.0):.0%} en vez de {want['surfaces'].get(key, 0.0):.0%}")
    if "mean_y" in want:
        if abs(got["mean_y"] - want["mean_y"]) > 0.5:
            out.append(f"altura media: {got['mean_y']} en vez de {want['mean_y']}")
        if not close(got["stats"]["buildings"], want["stats"]["buildings"], 0.03, 2):
            out.append("cambió el número de edificios en relieve mixto")
    if "slope_buildings" in want and got["slope_buildings"] > 1.15 * want["slope_buildings"] + 1:
        out.append(f"demasiados edificios escalonados: {got['slope_buildings']}")
    if "terminal" in want:
        old, new = want["terminal"], got["terminal"]
        for name, value in old.items():
            if isinstance(value, dict):
                for key in value.keys() | new[name].keys():
                    if not close(new[name].get(key, 0), value.get(key, 0), 0.35, 0):
                        out.append(f"{name}.{key}: {new[name].get(key, 0)} en vez de {value.get(key, 0)}")
            elif not close(new[name], value, 0.35, 0):
                out.append(f"{name}: {new[name]} en vez de {value}")
    return out


def test_differences_tolerate_small_changes_only():
    want = {"country": "CL", "driving_side": "right", "context": "urban", "relief_m": 10.0, "stats": {"buildings": 100, "bridges": 0}, "surfaces": {"grass": 0.3}}
    near = {**want, "relief_m": 13.0, "stats": {"buildings": 120, "bridges": 3}, "surfaces": {"grass": 0.4, "paved": 0.1}}
    assert differences(near, want) == []
    far = {**want, "driving_side": "left", "stats": {"buildings": 30, "bridges": 0}, "surfaces": {"sand": 0.5}}
    assert len(differences(far, want)) == 4


@pytest.mark.parametrize("place", PLACES, ids=[p["name"] for p in PLACES])
def test_place_matches_reference(place, tmp_path, monkeypatch):
    from tests.world.snapshot import summarise

    want = EXPECTED.get(place["name"])
    if want is None:
        pytest.skip("sin referencia: corre tests/world/snapshot.py --update")
    cache = os.environ.get("MAPGEN_WORLD_CACHE") or str(Path(tempfile.gettempdir()) / "mapgen-world-cache")
    if place.get("terminal"):
        check_terminal(monkeypatch, place["radius"])
    got = summarise(place, cache, str(tmp_path))
    if place.get("terminal"):
        assert all(got["terminal"].values())
        assert "WaterPort" in got["terminal"]["water_m2"]
    assert got["stats"]["triangles"] > 0
    problems = differences(got, want)
    assert not problems, "; ".join(problems)


def check_terminal(monkeypatch, radius):
    """Inspecciona las piezas que se entregan al modelador, después de todos los filtros."""
    import numpy as np
    import shapely
    from mapgen import dockside, harbour, water

    area = shapely.box(-radius, -radius, radius, radius)
    level = water.level_water
    wet = None

    def levels(*args, **kwargs):
        nonlocal wet
        result = level(*args, **kwargs)
        wet = result.geom
        return result

    def audit(build, kind):
        def checked(mesh, *args, **kwargs):
            if kind == "crane":
                assert all(wet.disjoint(g) for g in dockside.crane_supports(*args[:2]))
            elif kind == "stacks":
                for centre, axis, *_ in args[0]:
                    assert wet.disjoint(dockside.footprint(centre, axis, harbour.BOX_L, harbour.BOX_W))
            meshes = [mesh, args[0]] if kind == "ship" else [mesh]
            start = [len(m._pos) for m in meshes]
            result = build(mesh, *args, **kwargs)
            for m, first in zip(meshes, start):
                if len(m._pos) > first:
                    xy = np.concatenate(m._pos[first:])[:, :2]
                    assert shapely.intersects_xy(area, *xy.T).all(), kind
            return result
        return checked

    monkeypatch.setattr(water, "level_water", levels)
    for name, kind in (("ship_mesh", "ship"), ("container_mesh", "stacks"), ("crane_mesh", "crane")):
        monkeypatch.setattr(harbour, name, audit(getattr(harbour, name), kind))
