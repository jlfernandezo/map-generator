"""Perfiles por tramo de fachada. Los rayos y la visibilidad pertenecen a photos."""
from collections import defaultdict

import numpy as np

from . import photos


class Views:
    def __init__(self, sites, records=None):
        self.records = records
        self.sites = sites
        self.hits = defaultdict(list)
        self.report = []
        self.rhythms = []
        self.setbacks = []
        self.accesses = []

    def body(self, i):
        return self.records[i]["feat"].osm_id if self.records is not None else self.sites[i].osm_id

    def observe(self, i, camera, hit, z, rgb):
        if i in self.sites and z[-1] > 5:
            self.hits[i].append((camera, np.asarray(hit), z, rgb))

    def span(self, i, mid, axis, out, width, height):
        """Agrupar por cámara antes de votar. Nunca mezclar esquinas ni aleros de otros cuerpos."""
        rows = defaultdict(list)
        for camera, hit, z, rgb in self.hits.get(i, ()):
            offset = hit - mid
            if abs(offset @ out) > .15 or abs(offset @ axis) > width / 2:
                continue
            ray = np.array([camera.x, camera.y]) - hit
            if ray @ out < .5 * np.linalg.norm(ray):
                continue
            rows[(camera.source, camera.id)].append((camera, z, rgb))
        if len(rows) < 2:
            return []
        bands = []
        for low in np.arange(4.6, min(20, height) - .6, 1.2):
            high = min(height, low + 1.2)
            votes = []
            for key, group in rows.items():
                chunks = [rgb[(z >= low) & (z < high)] for _, z, rgb in group]
                sample = np.concatenate(chunks)
                useful = sample[photos._useful(sample)]
                if len(useful) >= max(6, .6 * len(sample)):
                    cam = group[0][0]
                    votes.append((key, np.array([cam.x, cam.y]), np.median(useful, axis=0)))
            if len(votes) < 2:
                continue
            centre = np.median([v[2] for v in votes], axis=0)
            agree = [v for v in votes if np.max(abs(v[2] - centre)) <= 30]
            if len(agree) < 2 or len(agree) < .6 * len(votes):
                continue
            if np.linalg.norm(np.ptp([v[1] for v in agree], axis=0)) < 4:
                continue
            rgb = np.median([v[2] for v in agree], axis=0)
            confidence = min(len(agree) / 3, 1) * len(agree) / len(votes)
            if confidence < .5:
                continue
            bands.append((low, high, (rgb / 255.) ** 2.2))
            self.report.append(dict(osm_id=self.sites[i].osm_id, body_id=self.body(i), xy=mid.round(2).tolist(),
                                    normal=out.round(3).tolist(), width=round(float(width), 2),
                                    bottom=round(float(low), 2), top=round(float(high), 2),
                                    rgb=rgb.round().astype(int).tolist(), confidence=round(confidence, 2),
                                    sources=[list(v[0]) for v in agree]))
        return bands

    def setback(self, i, mid, axis, out, width):
        """Estimar el borde de un voladizo por un salto persistente de sombra bajo un paño claro."""
        votes = defaultdict(list)
        for cam, hit, z, rgb in self.hits.get(i, ()):
            delta = hit - mid
            ray = np.array([cam.x, cam.y]) - hit
            if (abs(delta @ out) > .15 or abs(delta @ axis) > width / 2 or z[-1] < 7.5
                    or ray @ out < .5 * np.linalg.norm(ray)):
                continue
            lum = rgb @ [.3, .59, .11]
            lower = np.median(lum[(z > 1.4) & (z < 3.0)])
            upper = (z > 6) & (z < 9)
            if (not np.isfinite(lower) or lower > 65 or np.median(lum[upper]) < lower + 30
                    or photos._useful(rgb[upper]).mean() < .6):
                continue
            candidates = np.arange(3., 6.6, .25)
            contrast = [np.median(lum[(z >= h) & (z < h + .8)]) -
                        np.median(lum[(z < h) & (z >= h - .8)]) for h in candidates]
            if max(contrast) >= 24:
                votes[(cam.source, cam.id)].append(candidates[np.argmax(contrast)])
        if len(votes) < 3:
            return None
        heights = {k: np.median(v) for k, v in votes.items()}
        level = np.median(list(heights.values()))
        near = [k for k, h in heights.items() if abs(h - level) <= .75]
        if len(near) < max(3, .6 * len(votes)):
            return None
        self.setbacks.append(dict(osm_id=self.sites[i].osm_id, body_id=self.body(i),
                                  xy=mid.round(2).tolist(), estimated=True, edge_m=float(level),
                                  confidence=round(len(near) / len(votes), 2), sources=[list(k) for k in near]))
        return level

    def rhythm(self, i, mid, axis, out, width):
        """Confirmar una modulación vertical repetida en varias cámaras de la misma cara."""
        rows = defaultdict(list)
        for cam, hit, z, rgb in self.hits.get(i, ()):
            delta = hit - mid
            ray = np.array([cam.x, cam.y]) - hit
            if (abs(delta @ out) <= .15 and abs(delta @ axis) < width / 2
                    and ray @ out >= .5 * np.linalg.norm(ray)):
                rows[(cam.source, cam.id)].append((z, rgb))
        metrics = photos.facade_rhythm(rows)
        periods = [(key, info["level_height"]) for key, info in metrics.items() if "level_height" in info]
        if len(periods) < 3:
            return None
        # Sombras y dobles reflejos originan varios picos. No promediar ritmos incompatibles.
        modes = [[(key, v) for key, v in periods if abs(v - centre) <= .2] for _, centre in periods]
        cluster = max(modes, key=len)
        pitch = np.median([v for _, v in cluster])
        agreeing = [key for key, _ in cluster]
        if len(agreeing) < max(4, len(periods) * .4):
            return None
        samples = [profile for key in agreeing for profile in rows[key]]
        ratio = photos.facade_rhythm({i: samples})[i].get("window_ratio")
        if ratio is None or not .08 < ratio < .8:
            return None
        rgb = np.concatenate([r[z >= 4.6] for z, r in samples])
        good = rgb[photos._useful(rgb)]
        if len(good) < max(60, len(rgb) * .5):
            return None
        wall = np.percentile(good, 85, axis=0)
        start = rhythm_start(rows, pitch)
        self.rhythms.append(dict(osm_id=self.sites[i].osm_id, body_id=self.body(i), xy=mid.round(2).tolist(),
                                 normal=out.round(3).tolist(), pitch_m=round(float(pitch), 2),
                                 estimated=True, start_m=start, dark_fraction=ratio, confidence=round(len(agreeing) / len(periods), 2),
                                 sources=[list(key) for key in agreeing]))
        return pitch, ratio, (wall / 255.) ** 2.2, start


def rhythm_start(rows, pitch):
    """Primera pareja de ventanas verticales consecutivas con repetición entre plantas.

    Una mediana por cámara evita que una única panorámica domine la lectura de la base.
    """
    previous = None
    for base in range(4, 20):
        votes = []
        for group in rows.values():
            scores = []
            for z, rgb in group:
                if z[-1] < base + 2 * pitch:
                    continue
                grid = np.arange(base, base + pitch, .1)
                lum = rgb @ [.3, .59, .11]
                a = np.interp(grid, z, lum)
                b = np.interp(grid + pitch, z, lum)
                if min(a.std(), b.std()) > 3:
                    scores.append(np.corrcoef(a, b)[0, 1])
            if scores:
                votes.append(float(np.median(scores)))
        if len(votes) >= 4 and np.median(votes) > .35:
            if previous == base - 1:
                return previous
            previous = base
    return None
