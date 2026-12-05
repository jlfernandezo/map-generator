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
    return out


def test_differences_tolerate_small_changes_only():
    want = {"country": "CL", "driving_side": "right", "context": "urban", "relief_m": 10.0, "stats": {"buildings": 100, "bridges": 0}, "surfaces": {"grass": 0.3}}
    near = {**want, "relief_m": 13.0, "stats": {"buildings": 120, "bridges": 3}, "surfaces": {"grass": 0.4, "paved": 0.1}}
    assert differences(near, want) == []
    far = {**want, "driving_side": "left", "stats": {"buildings": 30, "bridges": 0}, "surfaces": {"sand": 0.5}}
    assert len(differences(far, want)) == 4


@pytest.mark.parametrize("place", PLACES, ids=[p["name"] for p in PLACES])
def test_place_matches_reference(place, tmp_path):
    from tests.world.snapshot import summarise

    want = EXPECTED.get(place["name"])
    if want is None:
        pytest.skip("sin referencia: corre tests/world/snapshot.py --update")
    cache = os.environ.get("MAPGEN_WORLD_CACHE") or str(Path(tempfile.gettempdir()) / "mapgen-world-cache")
    got = summarise(place, cache, str(tmp_path))
    assert got["stats"]["triangles"] > 0
    problems = differences(got, want)
    assert not problems, "; ".join(problems)
