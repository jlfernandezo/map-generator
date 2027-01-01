"""Control separado del generador. Perfiles en ventanas interiores elegidas sobre la ortofoto."""

import json
from pathlib import Path

import numpy as np
import shapely as sh
from PIL import Image

from mapgen.gltf import load_glb

# Código, prefijo de ID, ventana en píxeles y anchura del mosaico en metros.
WINDOWS = [
    ("hv", "21876690", (85, 205, 235, 355), 200),
    ("ri", "1264330695", (210, 25, 510, 325), 200),
    ("ri", "1264330700", (310, 675, 510, 875), 200),
    ("ar", "1162458714", (90, 90, 350, 350), 210),
    ("vi", "1162042718", (665, 630, 965, 930), 250),
    ("po", "fb8e2e", (320, 320, 620, 620), 136),
    ("pd", "7f3800", (460, 340, 640, 520), 136),
    ("or", "635005", (295, 270, 595, 570), 200),
]


def reference(im):
    # Barrido de ángulos. Proyectar por suma y estimar período por
    # el primer máximo de autocorrelación. Sin usar la malla, el rumbo ni el espectro del modelo.
    n = len(im)
    y, x = np.mgrid[:n, :n] - n / 2
    mask = (x * x + y * y) < (0.45 * n) ** 2
    x, y, values = x[mask], y[mask], im[mask].astype(float)

    def score(deg):
        a = np.radians(deg)
        bins = np.rint(x * np.cos(a) + y * np.sin(a)).astype(int) + n // 2
        profile = np.bincount(bins, values) / np.maximum(1, np.bincount(bins))
        profile = profile[n // 8 : 7 * n // 8]
        value = profile[10:-10] - np.convolve(profile, np.ones(21) / 21, mode="valid")
        return np.std(value), value

    angle = max(range(180), key=lambda a: score(a)[0])
    angle = max(np.arange(angle - 1, angle + 1, 0.1), key=lambda a: score(a)[0]) % 180
    signal = score(angle)[1]
    corr = np.correlate(signal, signal, mode="full")[len(signal) - 1 :]
    peaks = [i for i in range(3, 45) if corr[i - 1] < corr[i] > corr[i + 1] and corr[i] > 0.25 * corr[0]]
    if not peaks:
        raise ValueError("Sin período claro")
    i = peaks[0]
    offset = 0.5 * (corr[i - 1] - corr[i + 1]) / (corr[i - 1] - 2 * corr[i] + corr[i + 1])
    return angle, i + offset


for code, key, window, width in WINDOWS:
    with Image.open(code + ".jpg") as photo:
        x, y, u, v = window
        angle, pitch = reference(np.asarray(photo.convert("L"))[y:v, x:u])
        spacing = pitch * width / photo.width
    result = []
    for version in ["prev", "rev"]:
        fields = json.loads(Path(code + version + ".metrics").read_text())["fields"]
        row = next(r for r in fields if str(r["ref"]).startswith(key))
        err = abs((row["bearing_deg"] - angle + 90) % 180 - 90)
        result.append((round(float(err), 2), round(float(100 * abs(spacing / row["spacing_m"] - 1)), 2)))
    print(code, key, round(angle, 2), round(spacing, 3), result)

# Control visual manual del techo aparente, con incertidumbre por sombra y resolución.

corners = np.array([[219, 251], [280, 174], [402, 314], [327, 378]])
ref = sh.Polygon((corners - 300) * [60 / 2048, -60 / 2048])
for mesh, mat in load_glb("turev.glb"):
    if mat.name.startswith("Cover_"):
        pos, _, _, _, idx = mesh.arrays()
        panels = sh.polygons(pos[idx.reshape(-1, 3), :2].astype(float))
        model = sh.union_all(panels[sh.area(panels) > 1e-8])
        print(
            "tu",
            ref.area,
            model.area,
            ref.centroid.distance(model.centroid),
            ref.intersection(model).area / ref.union(model).area,
        )
