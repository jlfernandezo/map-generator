"""Accesorios en coordenadas de cubierta. Ejes x hacia proa, y hacia babor."""

import itertools

import numpy as np

from . import harbour_art as art


class Deck:
    def __init__(self, mesh, center, axis, length, beam, level, paint):
        self.mesh = mesh
        self.origin = np.r_[center, level]
        self.x = np.r_[axis, 0.0]
        self.y = np.array([-axis[1], axis[0], 0.0])
        self.up = np.array([0.0, 0.0, 1.0])
        self.L, self.B = length, beam
        self.white, self.black, self.red, self.iron, self.gold, self.blue = [
            art.tint(rgb, paint)
            for rgb in (
                (0.9, 0.92, 0.9),
                (0.083, 0.094, 0.1),
                (0.98, 0.27, 0.06),
                (0.36, 0.43, 0.46),
                (0.94, 0.66, 0.11),
                (0.05, 0.25, 0.36),
            )
        ]

    def pos(self, x, y, h):
        return self.origin + self.x * (self.L * x) + self.y * (self.B * y) + self.up * h

    def line(self, a, b, w, col):
        art.beam(self.mesh, self.pos(*a), self.pos(*b), w, col)

    def turn(self, p, profile, col, axis="z", n=12):
        """Superficie de revolución de una sección (radio, cota) en metros."""
        u, v, w = {
            "x": (self.y, self.up, self.x),
            "y": (self.up, self.x, self.y),
            "z": (self.x, self.y, self.up),
        }[axis]
        theta = np.arange(n)[:, None] * (2 * np.pi / n)
        rays = np.cos(theta) * u + np.sin(theta) * v
        base = self.pos(*p)
        i = np.arange(n)
        j = (i + 1) % n
        idx = np.stack([i, j, j + n, i, j + n, i + n], axis=1).ravel()
        for (r, a), (s, b) in itertools.pairwise(profile):
            normal = (b - a) * rays + (r - s) * w
            normal /= np.hypot(b - a, r - s)
            pts = base + np.vstack([r * rays + a * w, s * rays + b * w])
            tint = np.asarray(col) * np.clip(0.84 + 0.16 * normal[:, 2:], 0.65, 1.0)
            self.mesh.add(
                pts,
                np.vstack([normal, normal]),
                idx,
                pts[:, :2] / 4,
                np.vstack([tint, tint]),
            )

    def tire(self, p, r, col):
        self.turn(
            p,
            [(r * (0.72 + 0.28 * np.cos(t)), r * 0.26 * np.sin(t)) for t in np.linspace(0, 2 * np.pi, 7)],
            col,
            "y",
            14,
        )

    def drum(self, p, r, h, col, axis="z"):
        self.turn(
            p,
            [
                (0.001, -h / 2),
                (0.93 * r, -h / 2),
                (r, -0.41 * h),
                (r, 0.41 * h),
                (0.93 * r, h / 2),
                (0.001, h / 2),
            ],
            col,
            axis,
        )

    def winch(self, x, width, radius):
        h = radius * 1.25
        self.drum((x, 0, h), radius * 0.72, width, self.iron, "y")
        for s in (-1, 1):
            y = s * 0.5 * width / self.B
            self.drum((x, y, h), radius, 0.13, self.gold, "y")
            self.line((x, y, 0), (x, y, h), 0.27, self.iron)
        for y in np.linspace(-0.39, 0.39, 8):
            self.turn(
                (x, y * width / self.B, h),
                [(radius * 0.71, -0.05), (radius * 0.81, 0), (radius * 0.71, 0.05)],
                self.black,
                "y",
            )

    def signals(self, x, roof, height):
        top = roof + height
        self.line((x, 0, roof), (x, 0, top), 0.105, self.iron)
        for s in (-1, 1):
            self.line((x, s * 0.09, roof), (x, 0, top - 0.32), 0.052, self.white)
            self.line((x, 0, top - 0.32), (x, s * 0.15, top - 0.32), 0.078, self.iron)
            self.line((x, s * 0.13, top - 0.32), (x, s * 0.13, top + 0.58), 0.027, self.iron)
            self.drum((x, s * 0.15, top - 0.24), 0.082, 0.13, self.red if s > 0 else self.blue)
        self.drum((x, 0, top), 0.16, 0.23, self.white)
        self.line((x - 0.035, 0, top + 0.15), (x + 0.035, 0, top + 0.15), 0.11, self.white)
        r = min(0.47, self.B * 0.052)
        self.turn(
            (x, 0.18, roof),
            [
                (0.62 * r, 0),
                (r, 0.6 * r),
                (0.87 * r, 1.35 * r),
                (0.55 * r, 1.7 * r),
                (0.001, 1.85 * r),
            ],
            self.white,
        )

    def davit(self, x, y, h, span):
        end = x - span
        self.drum((x, y, h / 2), 0.32, h, self.iron)
        self.line((x, y, h), (end, y, h * 1.43), 0.23, self.gold)
        self.line((x, y, h * 0.6), (x - span * 0.43, y, h * 1.19), 0.09, self.iron)
        self.line((end, y, h * 1.43), (end, y, h * 0.72), 0.032, self.black)
        self.tire((end, y, h * 0.72), 0.19, self.gold)

    def commercial(self, kind, top):
        self.signals(-0.37, top, 4.8)
        for s in (-1, 1):
            for x in (-0.274, 0.295, 0.365):
                y = s * (0.415 if x < 0.35 else 0.275)
                self.drum((x, y, 0.4), 0.34, 0.8, self.black)
                self.drum((x, y, 0.85), 0.43, 0.12, self.iron)
            for x in (-0.42, -0.375):
                y = s * 0.428
                self.line((x, y, 2), (x, y, 6.3), 0.21, self.white)
                self.line((x, y, 6.3), (x, s * 0.477, 6.3), 0.2, self.white)
                self.line((x, s * 0.477, 6.3), (x, s * 0.455, 4.6), 0.05, self.black)
            for x in (-0.404, -0.385):
                self.drum((x, s * 0.34, top - 2.24), 0.53, 1.72, self.white, "x")
            self.line((0.378, s * 0.146, 1.9), (0.421, 0, 8), 0.115, self.iron)
        self.line((0.421, 0, 1), (0.421, 0, 9), 0.22, self.white)
        self.line((0.421, -0.075, 7), (0.421, 0.075, 7), 0.15, self.white)
        self.winch(0.39, min(3.0, self.B * 0.2), 0.89)
        if kind == "tanker":
            for x in np.linspace(-0.23, 0.28, 7):
                for s in (-1, 1):
                    self.drum((x, 0.28 * s, 0.5), 0.74, 1.0, self.iron)
                    self.drum((x, 0.28 * s, 1.08), 0.82, 0.16, self.red)
        if kind == "cargo":
            self.davit(-0.09, 0.34, 5.0, 0.17)
            self.davit(0.15, 0.34, 5.0, 0.17)

    def rig(self, mast):
        for sign in (-1, 1):
            self.line((0.15, 0, mast), (-0.46, sign * 0.27, 0), 0.022, self.iron)
            for h in (0.42, 0.73):
                y = sign * 0.288 * (1 - h * 0.54)
                self.line((0.15, 0, mast * h), (0.15, y, mast * h), 0.055, self.white)
                self.line((0.15, y, mast * h), (0.15, 0, mast * 0.96), 0.021, self.iron)
                self.line((0.15, y, mast * h), (0.065, sign * 0.43, 0), 0.023, self.iron)
            self.drum((-0.227, sign * 0.295, 0.15), 0.14, 0.3, self.iron)
            for x in (-0.355, -0.178, 0.22):
                self.line((x, sign * 0.451, 0.415), (x, sign * 0.454, -0.34), 0.019, self.black)
                self.drum((x, sign * 0.454, -0.105), 0.095, 0.54, self.white)
        for x in np.linspace(-0.244, 0.123, 8):
            self.drum((x, 0, 1.593), 0.211, 0.045, self.blue, "x")
        self.tire((-0.375, 0, 0.69), 0.365, self.iron)
        self.line((-0.375, 0, 0), (-0.375, 0, 0.69), 0.11, self.white)

    def ribs(self, stations, widths, deck, wall, kind):
        # Cintón siguiendo las cuadernas, con línea de pintura bajo la regala.
        dark = kind in ("tug", "pilot", "harbour_tug", "ferry")
        for sign in (-1, 1):
            previous = None
            for t, b, h in zip(stations, widths, deck):
                p = (t - 0.5, sign * 0.987 * b / self.B, h + wall - self.origin[2])
                if previous:
                    self.line(previous, p, 0.086 if dark else 0.052, self.black if dark else self.white)
                    a, b, c = previous
                    self.line(
                        (a, b * 0.984, c - wall * 0.39),
                        (p[0], p[1] * 0.984, p[2] - wall * 0.39),
                        0.052,
                        self.gold if dark or kind in ("skiff", "fishing") else self.blue,
                    )
                previous = p

    def boom(self, x, span):
        # Pluma triangulada, poleas, cable de izado y cabina de operador.
        for sign in (-1, 1):
            y = sign * 0.4 / self.B
            for i in range(10):
                self.line(
                    (x + i * span / 10, y, 10.78 + (i % 2) * 0.97),
                    (x + (i + 1) * span / 10, y, 10.78 + ((i + 1) % 2) * 0.97),
                    0.115,
                    self.gold,
                )
            self.line((x, y, 11.75), (x + span, y, 11.75), 0.144, self.gold)
        self.drum((x, 0, 5), 1.33, 9.8, self.gold)
        self.drum((x, 0, 9), 1.63, 0.54, self.iron)
        self.drum((x + span, 0, 11.18), 0.59, 1.05, self.iron, "y")
        self.line((x + span, 0, 11), (x + span, 0, 7.9), 0.071, self.iron)
        self.tire((x + span, 0, 7.6), 0.42, self.gold)
        self.line((x, 0.05, 10.43), (x + 0.011, 0.05, 10.43), 1.26, self.blue)
