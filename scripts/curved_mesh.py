"""Blender sculpting primitives with a curvature budget. Rebuild analytic primitives at their source."""

from math import ceil, copysign, cos, pi, sin, sqrt, tau

from cosmetic_mesh import Shape, xy
from mathutils import Vector
from surface_finish import circle_segments, corner_profile


class Precision(Shape):
    def __init__(self, quality=1.0):
        if quality <= 0:
            raise ValueError("quality must be positive")
        self.quality = quality
        super().__init__()
        self.types = {}
        self.domains = {}
        self.level = "general"
        self.block = 0
        self.blobs = []

    def row(self, data):
        ids = super().row(data)
        for n in ids:
            self.types[n] = self.level
            self.domains[n] = self.block
        return ids

    def start_part(self, kind):
        self.level = kind
        self.block += 1

    def done(self):
        self.level = "general"
        self.block += 1

    def circle(self, r, n, speed=1, minimum=6, maximum=64):
        if n < 7 or self.quality < 0:
            return n
        if self.quality == 0:
            raise ValueError("quality must be positive")
        # Spend on a large outline first, not on dozens of barely visible studs.
        q = self.quality * speed * max(0.55, min(1.17, (r / 30) ** 0.245))
        eig = circle_segments(max(0.01, r), 0.24 / q**2, minimum, maximum, 2)
        floor = min(n, 8 if r < 10 else (12 if r < 24 else n))
        return min(maximum, max(eig, floor))

    def turn(self, x, y, profile, materials, axis="s", N=16, ang=0, sy=1, closed=False):
        r = max(p[1] for p in profile) * max(sy, 1)
        frozen = getattr(self, "facet", False) or N <= 6
        self.start_part("facet" if frozen else "general")
        # Round cross sections retain their intended corner count on intentionally prismatic crystals.
        steps = N if frozen else self.circle(r, N)
        self.blobs.append(("revolve", r, N, steps))
        super().turn(x, y, profile, materials, axis, steps, ang, sy, closed)
        self.done()

    def gem(self, *args, **kwargs):
        self.facet = True
        super().gem(*args, **kwargs)
        self.facet = False

    def disc(self, x, y, w, r, d, m, axis="s", N=12, b=0, rim=None, sy=1, ang=0):
        if r < 10 and self.quality < 1.35:
            b = 0
        super().disc(x, y, w, r, d, m, axis, N, b, rim, sy, ang)

    def wire(self, P, r, m, n=6, closed=False):
        radius = max(r) if type(r) in (list, tuple) else r
        N = self.circle(radius, max(n, 7), 0.93, 6, 24) if n >= 6 else n
        if n == 4:
            N = 4
        self.start_part("tube" if n >= 5 else "facet")
        # Smooth the centreline of bent handles. Keep designed mitres, letters and short straight segments.
        if (
            self.quality > 0
            and len(P) >= 5
            and n >= 7
            and type(r) not in (list, tuple)
            and type(m) == int
            and r >= 5
        ):
            pts = list(map(Vector, P))
            count = len(pts)
            out = []
            for j in range(count if closed else count - 1):
                a = pts[(j - 1) % count] if j or closed else 2 * pts[0] - pts[1]
                b = pts[j]
                c = pts[(j + 1) % count]
                d = pts[(j + 2) % count] if j + 2 < count or closed else 2 * pts[-1] - pts[-2]
                out.append(tuple(b))
                if (
                    min((b - a).length, (c - b).length, (d - c).length) > 0.001
                    and max((c - b).angle(b - a), (d - c).angle(c - b)) < 1.52
                ):
                    curvature = ((b - a).normalized() - (d - c).normalized()).length * (c - b).length
                    if curvature * self.quality > 6:
                        out.append(tuple((b + c) * 0.5625 - (a + d) * 0.0625))
            if not closed:
                out.append(tuple(pts[-1]))
            P = out
        super().wire(P, r, m, N, closed)
        self.done()

    def panel(self, P, w, d, m, b=1.6, rim=None, axis="s"):
        self.start_part("plate")
        super().panel(P, w, d, m, b, rim, axis)
        self.done()

    def box(self, x, y, l, h, w, d, m, c=3, b=1.5, rim=None, axis="s"):
        self.start_part("plate")
        r = min(l * 0.45, h * 0.45, c)
        # Small hardware uses a single rim loop. Larger corners include proper arcs.
        if min(l, h) <= 5.5 and self.quality < 1.2:
            P = [(x + l * i * 0.5, y + h * j * 0.5) for i, j in [(-1, -1), (1, -1), (1, 1), (-1, 1)]]
            super().panel(P, w, d, m, 0, rim, axis)
            self.done()
            return
        if r < 0.05:
            super().panel(
                [(x + a * l * 0.5, y + v * h * 0.5) for a, v in [(-1, -1), (1, -1), (1, 1), (-1, 1)]],
                w,
                d,
                m,
                0,
                rim,
                axis,
            )
            self.done()
            return
        b = min(b, d * 0.44, r * 0.82)
        if min(l, h, d) < 6 and self.quality < 1.14 and rim is None:
            b = 0
        n = max(1, min(7, ceil(self.quality * sqrt(r) * 1.23 - 1.2)))
        if min(l, h) < 10 and r < 3:
            n = 1

        def loop(rimz, inset=0):
            return self.row(
                [xy(a, b0, rimz, axis) for a, b0 in corner_profile(x, y, l, h, r, n, inset)]
            )

        lo = w - d * 0.5
        hi = w + d * 0.5
        S = loop(lo, b)
        E = loop(hi, b)
        self.face(S[::-1], m)
        self.face(E, m)
        if b:
            F = loop(lo + b)
            G = loop(hi - b)
            self.join(S, F, rim if rim != None else m)
            self.join(G, E, rim if rim != None else m)
            self.join(F, G, m)
        else:
            self.join(S, E, m)
        self.done()

    def loft(self, path, ms, axis="s", n=14, power=1, ang=0):
        if getattr(self, "_organic", False):
            self.start_part("round")
        else:
            self.start_part("general")
            R = max(max(q[3], q[4]) for q in path)
            old = n
            n = self.circle(R, n, 1.04)
            self.blobs.append(("loft", R, old, n))
        # (depth, center coordinate 1, center coordinate 2, radii)
        if type(ms) == int:
            ms = [ms]

        def val(t):
            return copysign(abs(t) ** power, t)

        rows = []
        for w, x, y, rx, ry in path:
            assert rx > 0 and ry > 0
            rows.append(
                self.row(
                    [
                        xy(
                            x + rx * val(cos(ang + tau * j / n)),
                            y + ry * val(sin(ang + tau * j / n)),
                            w,
                            axis,
                        )
                        for j in range(n)
                    ]
                )
            )
        self.face(rows[0][::-1], ms[0])
        for j in range(len(rows) - 1):
            self.join(rows[j], rows[j + 1], ms[min(j, len(ms) - 1)])
        self.face(rows[-1], ms[-1])
        self.done()

    def ball(self, x, y, z, a, b=None, c=None, m=4, n=10, v=5, tilt=0, power=1):
        b = b if b else a
        c = c if c else a
        old = n
        n = self.circle(max(a, b, c), n, 1.1, 6, 60)
        if 6 <= max(a, b, c) <= 13:
            n = max(n, 10)
        v = max(
            4 if v >= 4 else 3, min(26, round(n * 0.51 * min(1.0, 0.68 + 0.32 * b / max(a, c, b))))
        )
        self.blobs.append(("sphere", max(a, b, c), old, n, v))
        path = []
        for j in range(v):
            t = pi * ((j + 0.5) / v - 0.5)
            r = cos(t) ** power
            path.append(
                (y + b * copysign(abs(sin(t)) ** power, sin(t)), x + tilt * sin(t), z, a * r, c * r)
            )
        self._organic = True
        self.loft(path, m, "t", n, power)
        self._organic = False


def fit_budget(build, limit, low=0.3, high=2.2, iterations=10):
    """build(q) returns a fresh Precision with geometry only. No Blender object creation here."""
    if not 0 < low <= high or limit < 1 or iterations < 2:
        raise ValueError("Invalid bounds")
    best = None
    for i in range(iterations):
        q = low if i == 0 else high if i == 1 else 0.5 * (low + high)
        current = build(q)
        actual = sum(len(face) - 2 for face in current.F)
        if not actual:
            raise ValueError("Empty shape")
        if actual > limit:
            if i == 0:
                raise ValueError(f"At minimum resolution {actual} triangles still exceed {limit}")
            high = q
        else:
            best = current
            low = q
            if i == 1 or actual > 0.995 * limit:
                break
    return best
