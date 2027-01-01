"""Camera model and conservative selection shared by street-level observers.

Local metres east/north, clockwise azimuth from north, level optical axis.
A sightline is a hypothesis. No classification or certainty from a map hit.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

CAMERA_HEIGHT = 2.2


@dataclass
class Photo:
    source: str
    id: str
    x: float
    y: float
    heading: float
    fov: float
    image_url: str
    page_url: str = ""
    license: str = ""
    asset: str = ""
    sequence: str = ""
    date: str = ""
    producer: str = ""
    license_url: str = ""
    accuracy_m: float | None = None
    measured_height_m: float | None = None
    projection: str = ""
    sensor_aspect: float | None = None
    panorama_url: str = ""
    # Accept housing observers' names while keeping the canonical audit fields.
    collection: str = ""
    captured: str = ""
    seconds: float | None = None
    track: float | None = None

    def __post_init__(self):
        if ((self.collection and self.sequence and self.collection != self.sequence)
                or (self.captured and self.date and self.captured != self.date)):
            raise ValueError("conflicting_capture_metadata")
        self.collection = self.sequence = self.sequence or self.collection
        self.captured = self.date = self.date or self.captured

    @property
    def height(self):
        return self.measured_height_m if self.measured_height_m is not None else CAMERA_HEIGHT

    def reject(self, width, height):
        if not all(math.isfinite(v) for v in (self.x, self.y, self.heading, self.height, self.fov)) or self.height <= 0:
            return "invalid_pose"
        if self.sensor_aspect and abs(width / height - self.sensor_aspect) > .02 * self.sensor_aspect:
            return "asset_aspect_conflict"
        if self.fov == 360:
            if self.projection not in ("", "equirectangular", "spherical"):
                return "projection_conflict"
            if abs(width - 2 * height) > 1:
                return "panorama_aspect"
            if self.source == "panoramax" and self.asset == "thumb":
                return "unverified_crop"
        elif not 0 < self.fov < 180 or self.projection not in ("", "perspective", "rectilinear"):
            return "unsupported_projection"
        return None

    def project(self, offset, elevation, width, height):
        """Signed horizontal angle and vertical angles (degrees) to continuous pixels."""
        if self.fov == 360:
            return (offset / 360 + .5) % 1 * width, height * (.5 - elevation / 180)
        angle = math.radians(offset)
        focal = width / (2 * math.tan(math.radians(self.fov / 2)))
        return width / 2 + focal * math.tan(angle), height / 2 - focal * np.tan(np.radians(elevation)) / math.cos(angle)

    def record(self):
        return dict(source=self.source, id=self.id, url=self.page_url, asset=self.asset,
                    license=self.license or None, license_url=self.license_url, producer=self.producer,
                    date=self.date, sequence=self.sequence or None, sensor_aspect=self.sensor_aspect,
                    xy_m=[self.x, self.y],
                    heading=self.heading, fov=self.fov, projection=self.projection or ("equirectangular" if self.fov == 360 else "perspective"),
                    projection_source="declared" if self.projection else "inferred_from_fov",
                    horizontal_accuracy_m=self.accuracy_m, pose_confidence="unverified_level_assumed",
                    height_m=self.height, height_source="assumed" if self.measured_height_m is None else "measured")


def select_views(views, min_angle=8.0):
    """Rank by usable projected support. Angles refer to the same face midpoint."""
    selected = []
    for view in sorted(views, key=lambda v: (-v["quality"], v["id"])):
        if not view["quality"]:
            view["rejection"] = "no_useful_pixels"
            continue
        if selected:
            if not view["sequence"] or any(not s["sequence"] or s["sequence"] == view["sequence"] for s in selected):
                view["rejection"] = "sequence_not_independent"
                continue
            angle = min(abs((view["bearing"] - s["bearing"] + 180) % 360 - 180) for s in selected)
            view["parallax_deg"] = round(angle, 2)
            if angle < min_angle:
                view["rejection"] = "low_parallax"
                continue
        selected.append(view)
    return selected
