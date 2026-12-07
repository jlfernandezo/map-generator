"""Recorrido desde la ventana del tren por un corredor ya generado.

Sigue una vía por los rieles (material ``RailSteel``) de varios tramos seguidos y entrega una línea
suavizada cada pocos metros, a la altura del riel. Con ella, ``mapgen_ride.gd`` mueve una cámara en
Godot y ``views`` arma las vistas de una película cuadro a cuadro.

Solo usa la geometría del propio corredor: sirve para cualquier línea, en cualquier ciudad.
"""

from __future__ import annotations

import json
import struct
from pathlib import Path

import numpy as np

EYE = 2.2  # m sobre el riel: la ventana de un tren
LOOK = 60.0  # m: hacia dónde mira, por la misma vía
STEP = 2.0  # m entre puntos de la línea
GAUGE_HALF = 0.7  # m del riel al centro de la vía


def rail_points(glb: str | Path) -> np.ndarray:
    """Vértices de los rieles de un .glb (Y arriba), sin mover."""
    data = Path(glb).read_bytes()
    size = struct.unpack("<I", data[12:16])[0]
    doc = json.loads(data[20 : 20 + size])
    base = 20 + size + 8
    names = [m.get("name", "") for m in doc.get("materials", [])]
    found = []
    for mesh in doc.get("meshes", []):
        for prim in mesh["primitives"]:
            if prim.get("material") is None or names[prim["material"]] != "RailSteel":
                continue
            acc = doc["accessors"][prim["attributes"]["POSITION"]]
            view = doc["bufferViews"][acc["bufferView"]]
            start = base + view.get("byteOffset", 0) + acc.get("byteOffset", 0)
            stride = view.get("byteStride") or 12
            rows = np.frombuffer(data, np.uint8, stride * (acc["count"] - 1) + 12, start)
            rows = np.lib.stride_tricks.as_strided(rows, (acc["count"], 12), (stride, 1))
            found.append(np.ascontiguousarray(rows).view(np.float32).reshape(-1, 3))
    return np.concatenate(found).astype(float) if found else np.zeros((0, 3))


def _centre(piece: dict) -> np.ndarray:
    return (np.array(piece["min"], float) + np.array(piece["max"], float)) / 2


def follow(rails: np.ndarray, start: np.ndarray, end: np.ndarray, side: float = 1.0, smooth: int = 9) -> np.ndarray:
    """Línea (N×3: x, altura del riel, z) por una vía, desde cerca de ``start`` hasta cerca de ``end`` (x, z)."""
    xz = rails[:, [0, 2]]
    if len(xz) < 4:
        return np.zeros((0, 3))
    pos = xz[np.argmin(np.hypot(*(xz - start).T))].copy()
    d = end - start
    d = d / (np.linalg.norm(d) or 1.0)
    pos = pos + np.array([-d[1], d[0]]) * GAUGE_HALF * side  # entre los dos rieles, no sobre uno
    path, ys = [], []
    for _ in range(200000):
        near = np.hypot(*(xz - pos).T) < 12
        if near.sum() < 4:
            break
        q = xz[near] - pos
        ahead = q @ d > -2
        if ahead.sum() >= 4:  # la dirección local de la vía, sin dar media vuelta
            dd = np.linalg.svd(q[ahead] - q[ahead].mean(0), full_matrices=False)[2][0]
            d = 0.7 * d + 0.3 * (dd if dd @ d >= 0 else -dd)
            d /= np.linalg.norm(d)
        nxt = pos + d * STEP
        lat = np.array([-d[1], d[0]])
        close = (np.abs((xz - nxt) @ lat) < 1.6) & (np.abs((xz - nxt) @ d) < 3)
        if close.sum() >= 2:  # se queda en la misma vía: centrado entre sus rieles
            nxt = nxt + lat * float(((xz[close] - nxt) @ lat).mean()) * 0.5
            ys.append(float(rails[close, 1].max()))
        else:
            ys.append(ys[-1] if ys else float(rails[near, 1].max()))
        path.append(nxt)
        pos = nxt
        if np.hypot(*(pos - end)) < 30:
            break
    if len(path) < 2:
        return np.zeros((0, 3))
    line = np.column_stack([np.array(path), np.array(ys)])
    kernel = np.ones(2 * smooth + 1) / (2 * smooth + 1)
    padded = np.concatenate([np.repeat(line[:1], smooth, 0), line, np.repeat(line[-1:], smooth, 0)])
    line = np.column_stack([np.convolve(padded[:, i], kernel, "valid") for i in range(3)])
    return line[:, [0, 2, 1]]


def track(folder: str | Path, first: str | None = None, last: str | None = None, side: float = 1.0) -> dict:
    """Recorrido de ``first`` a ``last`` (ids de tramo; por omisión, todo el corredor)."""
    folder = Path(folder)
    index = json.loads((folder / "corredor.json").read_text(encoding="utf-8"))
    order = [p["id"] for p in index["pieces"]]
    pieces = {p["id"]: p for p in index["pieces"]}
    a, b = order.index(first or order[0]), order.index(last or order[-1])
    ids = order[min(a, b) : max(a, b) + 1]
    if a > b:
        ids.reverse()
    parts = [rail_points(folder / pieces[i]["file"]) + np.array(pieces[i].get("offset", [0, 0, 0]), float) for i in ids]
    rails = np.concatenate(parts) if parts else np.zeros((0, 3))
    if not len(parts[0]) or not len(parts[-1]):
        return {"pieces": ids, "eye_height": EYE, "look_ahead": LOOK, "length": 0.0, "points": []}
    # de punta a punta: el riel del primer tramo más lejos del último, y al revés
    first_xz, last_xz = parts[0][:, [0, 2]], parts[-1][:, [0, 2]]
    far_c, near_c = _centre(pieces[ids[-1]])[[0, 2]], _centre(pieces[ids[0]])[[0, 2]]
    start = first_xz[np.argmax(np.hypot(*(first_xz - far_c).T))]
    end = last_xz[np.argmax(np.hypot(*(last_xz - near_c).T))]
    line = follow(rails, start, end, side)
    length = float(np.hypot(*np.diff(line[:, [0, 2]], axis=0).T).sum()) if len(line) > 1 else 0.0
    return {"pieces": ids, "eye_height": EYE, "look_ahead": LOOK, "length": round(length, 1),
            "points": [[round(float(v), 2) for v in p] for p in line]}  # fmt: skip


def views(ride: dict, step: float) -> list[tuple[np.ndarray, np.ndarray]]:
    """(ojo, objetivo) cada ``step`` metros, como desde la ventana del tren."""
    pts = np.array(ride["points"], float)
    if len(pts) < 2:
        return []
    s = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(pts[:, [0, 2]], axis=0).T))])
    at = lambda t: np.array([np.interp(t, s, pts[:, i]) for i in range(3)])  # noqa: E731
    out = []
    for t in np.arange(0.0, max(s[-1] - LOOK - 1, 0.0), step):
        out.append((at(t) + [0, EYE, 0], at(t + LOOK) + [0, EYE - 1.0, 0]))
    return out
