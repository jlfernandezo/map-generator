"""Observaciones civiles autorizadas. Sin clientes de red ni persistencia de identidades."""

from __future__ import annotations

import json
import math
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from shapely.ops import unary_union

from . import dockside, vessels


@dataclass(frozen=True)
class Fix:
    kind: str
    x: float
    y: float
    yaw: float
    length: float
    beam: float
    draft: float
    metadata: dict


def utc(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Falta fecha AIS con huso horario")
    instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if instant.utcoffset() is None:
        raise ValueError("La hora AIS requiere zona horaria")
    return instant.astimezone(timezone.utc)


@lru_cache(maxsize=2)
def _load(path, stamp, size):
    # Solo para reutilizar el fichero entre tramos. La vigencia se evalúa por observación.
    if size > 16 * 1024 * 1024:
        raise ValueError("Recorta la instantánea AIS a menos de 16 MiB")
    data = json.loads(path.read_text(encoding="utf-8"))
    if (
        not isinstance(data, dict)
        or data.get("schema") != "mapgen-ais-1"
        or not isinstance(data.get("reports"), list)
    ):
        raise ValueError("Formato de instantánea AIS inválido")
    credit = data.get("attribution")
    if (
        not isinstance(credit, str)
        or not credit.strip()
        or len(credit) > 512
        or any(c in credit for c in "\n\r?@")
    ):
        raise ValueError("Indica un crédito público sin claves o parámetros")
    if type(data.get("synthetic")) is not bool:
        raise ValueError("Indica si la instantánea AIS es sintética")
    return credit, data["synthetic"], data["reports"]


def _number(row, key, lo, hi):
    n = row.get(key)
    if type(n) not in (int, float) or not lo <= n <= hi:
        raise ValueError(key)
    return float(n)


def _fix(row, proj, time):
    length = _number(row, "length_m", 5, 400)
    beam = _number(row, "beam_m", 1, 65)
    code = row.get("type")
    if type(code) is not int:
        raise ValueError("type")
    # El 70 no identifica ni la carga ni el subtipo de mercante.
    if code == 30:
        kind = "skiff" if length < 10 else "seiner" if length < 20 else "fishing"
    elif code == 52:
        kind = "harbour_tug" if length < 21 else "tug"
    elif code in (60, 69):
        kind = "passenger" if length < 16 else "ferry"
    elif code in (70, 79):
        kind = row.get("subtype", "cargo")
        if kind not in ("cargo", "container", "bulk"):
            raise ValueError("subtipo de carga")
    elif code in (80, 89):
        kind = "tanker"
    else:
        raise ValueError("tipo excluido")
    l, b, _ = vessels.SPECS[kind]
    if not (0.57 <= length / l <= 2.0 and 0.55 <= beam / b <= 2.2 and 1.6 <= length / beam <= 12):
        raise ValueError("proporciones incompatibles")
    draft = vessels.draft(kind, length, beam)
    if row.get("draft_m") is not None:
        draft = _number(row, "draft_m", 0.1, 25.4)
        if draft >= beam:
            raise ValueError("calado incompatible")
    speed = _number(row, "sog_kn", 0, 102.1)
    direction = "heading_deg"
    if row.get(direction) in (None, 511):
        if speed < 2 or "antenna_m" in row:
            raise ValueError("sin rumbo fiable")
        direction = "cog_deg"
    bearing = _number(row, direction, 0, 359.999999)
    yaw = math.radians(90 - bearing)
    x, y = proj.to_local(_number(row, "lat", -90, 90), _number(row, "lon", -180, 180))
    if "antenna_m" in row:
        offsets = row["antenna_m"]
        if not isinstance(offsets, dict):
            raise ValueError("antena")
        a, b, c, d = (_number(offsets, k, 0, 511) for k in "ABCD")
        if abs(a + b - length) > 0.01 or abs(c + d - beam) > 0.01:
            raise ValueError("dimensiones de antena")
        # A a proa, B a popa, C a babor y D a estribor. No extrapolar por velocidad.
        x += ((a - b) * math.cos(yaw) - (c - d) * math.sin(yaw)) / 2
        y += ((a - b) * math.sin(yaw) + (c - d) * math.cos(yaw)) / 2
    elif row.get("reference") != "center":
        raise ValueError("referencia de posición desconocida")
    return Fix(
        kind,
        float(x),
        float(y),
        yaw,
        length,
        beam,
        draft,
        {
            "observed_at": time.isoformat(),
            "type": code,
            "sog_kn": speed,
            direction: bearing,
            "draft_reported": row.get("draft_m") is not None,
            "antenna_corrected": "antenna_m" in row,
        },
    )


def plan(path, at, ttl, proj, water, piers, limit):
    replay = utc(at) if at else datetime.now(timezone.utc)
    if not 0 < ttl <= 3600:
        raise ValueError("La caducidad AIS debe estar entre 1 y 3600 segundos")
    path = Path(path)
    stat = path.stat()
    credit, synthetic, rows = _load(path, stat.st_mtime_ns, stat.st_size)
    latest = {}
    skipped = Counter()
    for row in rows:
        try:
            if not isinstance(row, dict) or not isinstance(row.get("track"), str) or not row["track"]:
                raise ValueError
            time = utc(row.get("observed_at"))
            age = (replay - time).total_seconds()
            if age < 0 or age > ttl:
                skipped["outside_time"] += 1
                continue
            key = row["track"]
            if key in latest:
                skipped["superseded"] += 1
                if latest[key][0] >= time:
                    continue
            latest[key] = (time, row)
        except (ValueError, OverflowError):
            skipped["invalid"] += 1
    wet = water.difference(unary_union(piers)) if piers else water
    reserved = []
    fixes = []
    for time, row in sorted(latest.values(), key=lambda pair: pair[0], reverse=True):
        if row.get("civil") is not True or row.get("sensitive") is not False:
            skipped["excluded"] += 1
            continue
        try:
            fix = _fix(row, proj, time)
        except (ValueError, OverflowError):
            skipped["unsupported"] += 1
            continue
        hull = dockside.footprint(
            (fix.x, fix.y), (math.cos(fix.yaw), math.sin(fix.yaw)), fix.length, fix.beam
        ).buffer(0.65)
        if not wet.covers(hull) or any(hull.intersects(other) for other in reserved):
            skipped["outside_or_overlap"] += 1
            continue
        if len(fixes) >= limit:
            skipped["budget"] += 1
            continue
        fixes.append(fix)
        reserved.append(hull)
    return fixes, {
        "at": replay.isoformat(),
        "max_age_s": ttl,
        "synthetic": synthetic,
        "attribution": credit,
        "accepted": len(fixes),
        "skipped": dict(skipped),
    }


def meshes(fix, near):
    import numpy as np

    from . import boats, harbour
    from .gltf import MeshBuilder

    mesh = MeshBuilder()
    ship = harbour.Ship(
        (0.0, 0.0), (1.0, 0.0), fix.length, fix.beam, boats.DECK, [], fix.kind, draft_m=fix.draft
    )
    white = np.full(3, 255.0)
    harbour.ship_mesh(mesh, mesh, ship, 0.0, 0, white, white, "ultra" if near else "far")
    return mesh
