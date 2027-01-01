"""Comprobar si una observación cabe en un único frente. No corrige la pose de la cámara."""
from collections import defaultdict, Counter
from datetime import datetime
import math

import numpy as np
from shapely.geometry import LineString, Point


def sequence_tracks(cameras):
    """Vecinos temporales antes del muestreo espacial. No interpolar saltos de GPS."""
    groups = defaultdict(list)
    for camera in cameras:
        if not camera.collection or not camera.captured:
            continue
        try:
            stamp = datetime.fromisoformat(camera.captured.replace("Z", "+00:00"))
            if stamp.utcoffset() is None:
                continue
            camera.seconds = stamp.timestamp()
        except (ValueError, OverflowError, OSError):
            continue
        groups[camera.collection].append(camera)
    for group in groups.values():
        group.sort(key=lambda c: c.seconds)
        for i, current in enumerate(group):
            start, end = group[max(i-1, 0)], group[min(i+1, len(group)-1)]
            duration = end.seconds - start.seconds
            dx, dy = end.x - start.x, end.y - start.y
            distance = math.hypot(dx, dy)
            if not 0 < duration <= 30 or not 2 <= distance <= min(45, 35*duration):
                continue
            current.track = math.degrees(math.atan2(dx, dy)) % 360


def check(front, road, view, camera, obstacles, portal=None):
    """Perturbar la visual central según incidencia y desacuerdo de rumbo.

    El margen de 1,5 m es una prueba de sensibilidad, no precisión certificada del GPS.
    """
    if camera.track is None or camera.seconds is None:
        return "missing_track", None
    eye = view["xy"]
    delta = eye - front.centre
    distance = np.linalg.norm(delta)
    cosine = float(delta @ front.out / distance)
    if cosine < .7:
        return "oblique", None
    if road.distance(Point(eye)) > 6:
        return "other_street", None
    disagreement = abs((camera.track-camera.heading+180) % 360-180)
    if disagreement >= 45:
        return "track_conflict", None
    along = np.array([math.sin(math.radians(camera.track)), math.cos(math.radians(camera.track))])
    if abs(along @ front.axis) < .7:
        return "cross_street", None
    margin = (1.5 + distance * math.tan(math.radians(max(3, disagreement)))) / cosine
    if margin >= front.width / 2:
        return "adjacent_front_possible", None
    for offset in [-margin, margin] + ([] if portal is None else [portal]):
        target = front.centre + front.axis * offset + .13 * front.out
        if len(obstacles.query(LineString([eye, target]), predicate="intersects")):
            return "blocked", None
    if view["centre_clear"] < .5:
        return "centre_obscured", None
    return "plausible", (view["centre_clear"] * cosine * (1-margin*2/front.width), margin)


def assess(front, road, samples, cameras, obstacles, portal=None):
    """Conservar el grupo temporal más numeroso. La fecha no confirma identidad."""
    reasons = Counter()
    usable = []
    for view in samples:
        camera = cameras[view["id"]]
        reason, result = check(front, road, view, camera, obstacles, portal)
        if result is None:
            reasons[reason] += 1
        else:
            usable.append((camera.seconds, view, result))
    usable.sort(key=lambda item: item[0])
    cohorts = [[v for v in usable if 0 <= v[0]-anchor[0] <= 365*86400] for anchor in usable]
    cohort = max(cohorts, key=lambda c: (len(c), sum(v[2][0] for v in c), c[-1][0]), default=[])
    if len(cohort) < len(usable):
        reasons["different_epoch"] = len(usable)-len(cohort)
    return {v["id"]: score for _, v, score in cohort}, dict(reasons)


def decision(match, allowed, reasons, portal, street):
    """Separar la atribución de cámara del color heredado y de cualquier rasgo medido."""
    ids = [key for key in match["support"] if key in allowed]
    best = max(ids, key=lambda k: allowed[k][0], default=None)
    return dict(diagnostic_only=True, verified=False, status="plausible" if best else "unknown", photo_id=best,
                support=ids, rejected=reasons, mapped_portal=portal is not None,
                street_id=street, margin_m=round(float(allowed[best][1]), 2) if best else None)
