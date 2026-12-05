"""``mapgen doctor``: revisa que el equipo y la red estén listos para generar mapas."""

from __future__ import annotations

import importlib
import os
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import __version__

MIN_PYTHON = (3, 10)
# (nombre para importar, nombre del paquete en pip)
LIBRARIES = (("numpy", "numpy"), ("PIL", "pillow"), ("requests", "requests"), ("shapely", "shapely"), ("mapbox_earcut", "mapbox-earcut"))
# Una consulta mínima: no pide datos, solo que el servidor conteste con JSON.
OVERPASS_PROBE = "[out:json][timeout:10];node(1);out ids;"
PANORAMAX_PROBE = "https://api.panoramax.xyz/api/search?bbox=-70.651000,-33.438000,-70.650000,-33.437000&limit=1"
MIRROR_PREFIX = "OpenStreetMap (Overpass): "
WIKIDATA_PROBE = "https://query.wikidata.org/sparql?format=json&query=ASK%7B%7D"


@dataclass
class Check:
    name: str
    ok: bool
    detail: str = ""
    essential: bool = True


def check_python(version: tuple = sys.version_info[:3]) -> Check:
    text = ".".join(str(n) for n in version[:3])
    needed = ".".join(str(n) for n in MIN_PYTHON)
    if tuple(version[:2]) >= MIN_PYTHON:
        return Check("Python", True, text)
    return Check("Python", False, f"{text}; se necesita {needed} o superior")


def check_libraries(load: Callable[[str], object] = importlib.import_module) -> list[Check]:
    checks = []
    for module, package in LIBRARIES:
        try:
            found = load(module)
            checks.append(Check(f"Biblioteca {package}", True, str(getattr(found, "__version__", "") or "instalada")))
        except Exception as exc:  # noqa: BLE001 - una biblioteca rota puede fallar de cualquier forma al cargar
            reason = "no está instalada" if isinstance(exc, ModuleNotFoundError) else f"no se pudo cargar ({exc})"
            checks.append(Check(f"Biblioteca {package}", False, f"{reason}; instálala con: pip install {package}"))
    return checks


def check_cache(cache_dir: str | os.PathLike) -> Check:
    path = Path(cache_dir)
    name = f"Carpeta de caché ({path})"
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / f".doctor-{uuid.uuid4().hex}"
        probe.write_bytes(b"ok")
        probe.unlink()
    except OSError as exc:
        return Check(name, False, f"no se puede escribir en ella: {exc.strerror or exc}. Elige otra con --cache-dir")
    return Check(name, True, "se puede escribir")


def _host(url: str) -> str:
    return url.split("/")[2] if "://" in url else url


def _reason(exc: Exception) -> str:
    """El motivo de la falla, sin la dirección completa al final (ya se nombra el servidor)."""
    text = str(exc) or type(exc).__name__
    for prefix in ("Ningún servidor respondió. ", "No se pudo descargar desde "):
        if text.startswith(prefix):
            text = text[len(prefix) :]
    return text.split(" (http")[0]


def _probe(name: str, essential: bool, action: Callable[[], object], ok_detail: str = "responde") -> Check:
    try:
        action()
    except Exception as exc:  # noqa: BLE001 - el diagnóstico no debe caerse por un servidor que responde raro
        reason = _reason(exc)
        host = name.rsplit(": ", 1)[-1]
        if reason.startswith(host + ": "):  # el nombre ya dice qué servidor es
            reason = reason[len(host) + 2 :]
        return Check(name, False, reason, essential)
    return Check(name, True, ok_detail, essential)


def network_probes(fetcher) -> list[tuple[str, bool, Callable[[], object]]]:
    """Las pruebas de red: (nombre, esencial, acción). Usan las mismas direcciones y validaciones que el generador."""
    from .fetch import is_image
    from .imagery import PROVIDERS
    from .osm import OVERPASS_URLS
    from .terrain import TERRARIUM_URL

    probes: list[tuple[str, bool, Callable[[], object]]] = []
    for url in OVERPASS_URLS:
        probes.append((
            f"{MIRROR_PREFIX}{_host(url)}", False,
            lambda url=url: fetcher.post_form([url], {"data": OVERPASS_PROBE}, cache_key="doctor:" + url, timeout=20.0, rounds=1),
        ))  # fmt: skip
    elevation = TERRARIUM_URL.format(z=0, x=0, y=0)
    probes.append((f"Elevación: {_host(elevation)}", False, lambda: fetcher.get(elevation, retries=1, check=is_image)))
    for provider in PROVIDERS.values():
        imagery = provider["url"].format(z=0, x=0, y=0)
        probes.append((f"Imagen satelital: {_host(imagery)}", False, lambda imagery=imagery: fetcher.get(imagery, retries=1, check=is_image)))
    probes.append((f"Fotos de calle: {_host(PANORAMAX_PROBE)}", False, lambda: fetcher.get(PANORAMAX_PROBE, retries=1)))
    probes.append((f"Edificios emblemáticos: {_host(WIKIDATA_PROBE)}", False, lambda: fetcher.get(WIKIDATA_PROBE, retries=1)))
    return probes


def check_network(fetcher) -> list[Check]:
    """Prueba cada servidor de datos. Basta un espejo de Overpass; sin ninguno no hay mapa posible."""
    probes = network_probes(fetcher)
    with ThreadPoolExecutor(max_workers=len(probes)) as pool:
        checks = list(pool.map(lambda probe: _probe(*probe), probes))
    mirrors = [c for c in checks if c.name.startswith(MIRROR_PREFIX)]
    alive = sum(c.ok for c in mirrors)
    if alive:
        detail = f"{alive} de {len(mirrors)} espejos responden" + ("" if alive == len(mirrors) else "; se usarán los que responden")
        summary = Check("Datos de OpenStreetMap", True, detail)
    else:
        summary = Check("Datos de OpenStreetMap", False, "ningún espejo de Overpass responde: no se pueden generar mapas nuevos")
    first_other = len(mirrors)
    return checks[:first_other] + [summary] + checks[first_other:]


def run_checks(cache_dir: str | os.PathLike = ".mapgen-cache", fetcher=None, network: bool = True, timeout: float = 15.0) -> list[Check]:
    checks = [check_python(), *check_libraries(), check_cache(cache_dir)]
    if not network:
        return checks
    if any(not c.ok for c in checks if c.name.startswith("Biblioteca")):
        return checks + [Check("Servidores de datos", False, "no se probaron: primero hay que instalar las bibliotecas que faltan")]
    if fetcher is None:
        from .fetch import Fetcher

        fetcher = Fetcher(None, timeout=timeout)  # sin caché: se quiere saber si el servidor responde ahora
        fetcher.sleep = lambda seconds: None
    return checks + check_network(fetcher)


def report(checks: list[Check], out=None) -> int:
    """Escribe el resultado, un renglón por revisión, y devuelve el código de salida (0 si lo esencial está bien)."""
    out = out or sys.stdout
    print(f"mapgen {__version__}: revisión del equipo y de la red", file=out)
    for c in checks:
        mark = "OK   " if c.ok else ("FALLA" if c.essential else "falla")
        optional = "" if c.ok or c.essential else " (no impide generar)"
        print(f"  [{mark}] {c.name}: {c.detail}{optional}", file=out)
    fatal = [c for c in checks if not c.ok and c.essential]
    minor = [c for c in checks if not c.ok and not c.essential]
    if fatal:
        print(f"Resultado: {len(fatal)} problema(s) que impiden generar mapas. Revisa los renglones marcados FALLA.", file=out)
        return 1
    if any(not c.name.startswith(MIRROR_PREFIX) for c in minor):
        print("Resultado: se pueden generar mapas, pero con menos detalle mientras no respondan los servidores marcados «falla»"
              " (sin relieve, sin color de fachadas o sin edificios emblemáticos, según cuál falte).", file=out)  # fmt: skip
        return 0
    if minor:
        print("Resultado: se pueden generar mapas. Algunos espejos de OpenStreetMap no responden; se usan los demás.", file=out)
        return 0
    print("Resultado: todo en orden.", file=out)
    return 0
