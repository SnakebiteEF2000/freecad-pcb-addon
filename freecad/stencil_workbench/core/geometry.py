# SPDX-License-Identifier: LGPL-2.1-or-later
"""2D geometry helpers on plain tuples (no FreeCAD).

A *ring* is a closed polygon given as a list of (x, y) tuples without the
closing duplicate point. A *Segment* is a centre-line piece of a path (line or
circular arc) as drawn by a Gerber D01 or found in a region contour.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

DEFAULT_TOL = 0.001  # max chord deviation (mm) when arcs become polygons
EPS = 1e-9


# --------------------------------------------------------------------- rings


def ring_signed_area(ring):
    """Shoelace area, positive for counter-clockwise rings."""
    a = 0.0
    n = len(ring)
    for i in range(n):
        x0, y0 = ring[i]
        x1, y1 = ring[(i + 1) % n]
        a += x0 * y1 - x1 * y0
    return a / 2.0


def ring_area(ring):
    return abs(ring_signed_area(ring))


def ring_perimeter(ring):
    n = len(ring)
    return sum(math.dist(ring[i], ring[(i + 1) % n]) for i in range(n))


def ring_centroid(ring):
    """Area centroid; falls back to the vertex mean for degenerate rings."""
    a = ring_signed_area(ring)
    if abs(a) < EPS:
        n = max(len(ring), 1)
        return (sum(p[0] for p in ring) / n, sum(p[1] for p in ring) / n)
    cx = cy = 0.0
    n = len(ring)
    for i in range(n):
        x0, y0 = ring[i]
        x1, y1 = ring[(i + 1) % n]
        c = x0 * y1 - x1 * y0
        cx += (x0 + x1) * c
        cy += (y0 + y1) * c
    return (cx / (6.0 * a), cy / (6.0 * a))


def bbox(points):
    """(xmin, ymin, xmax, ymax) of an iterable of points, or None if empty."""
    xs = []
    ys = []
    for x, y in points:
        xs.append(x)
        ys.append(y)
    if not xs:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


def bbox_union(a, b):
    if a is None:
        return b
    if b is None:
        return a
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))


def bbox_overlap(a, b, margin=0.0):
    return not (
        a[2] + margin < b[0] or b[2] + margin < a[0] or a[3] + margin < b[1] or b[3] + margin < a[1]
    )


def centering_offset(outline_box, extents=()):
    """(dx, dy) that moves the board centre to the origin: the centre of the
    outline bbox, or without an outline the centre of the union of `extents`
    (bboxes of all other layers; None entries are skipped). (0, 0) if there is
    nothing to centre."""
    box = outline_box
    if box is None:
        for b in extents:
            box = bbox_union(box, b)
    if box is None:
        return (0.0, 0.0)
    return (-(box[0] + box[2]) / 2.0, -(box[1] + box[3]) / 2.0)


def clean_ring(ring, eps=1e-7):
    """Drop consecutive duplicate points and the closing duplicate."""
    out = []
    for p in ring:
        if not out or math.dist(p, out[-1]) > eps:
            out.append((float(p[0]), float(p[1])))
    while len(out) > 1 and math.dist(out[0], out[-1]) <= eps:
        out.pop()
    return out


def is_valid_ring(ring, min_area=1e-9):
    return len(ring) >= 3 and ring_area(ring) > min_area


# ---------------------------------------------------------------- transforms


def rotate_point(p, degrees, origin=(0.0, 0.0)):
    if not degrees:
        return p
    a = math.radians(degrees)
    c, s = math.cos(a), math.sin(a)
    x, y = p[0] - origin[0], p[1] - origin[1]
    return (origin[0] + x * c - y * s, origin[1] + x * s + y * c)


def rotate_ring(ring, degrees, origin=(0.0, 0.0)):
    if not degrees:
        return list(ring)
    return [rotate_point(p, degrees, origin) for p in ring]


def translate_ring(ring, dx, dy):
    return [(x + dx, y + dy) for x, y in ring]


def scale_ring(ring, factor, origin):
    ox, oy = origin
    return [(ox + (x - ox) * factor, oy + (y - oy) * factor) for x, y in ring]


def mirror_x_ring(ring, axis_x):
    """Mirror about the vertical line x = axis_x (reverses orientation)."""
    return [(2.0 * axis_x - x, y) for x, y in reversed(ring)]


# ---------------------------------------------------------------- arcs/circles


def segments_for_sweep(radius, sweep, tol=DEFAULT_TOL, min_full=16):
    """Number of chords so the sagitta stays below tol (radius > 0)."""
    if radius <= tol:
        step = math.pi / 2
    else:
        step = 2.0 * math.acos(max(-1.0, min(1.0, 1.0 - tol / radius)))
    step = min(step, 2.0 * math.pi / min_full)
    return max(1, int(math.ceil(abs(sweep) / step - 1e-9)))


def circle_ring(cx, cy, r, tol=DEFAULT_TOL, start_deg=0.0):
    """Inscribed polygon of a circle; vertex count is a multiple of 4 so the
    polygon touches the axis-aligned tangents of the circle."""
    n = segments_for_sweep(r, 2.0 * math.pi, tol)
    n = max(8, int(math.ceil(n / 4.0)) * 4)
    a0 = math.radians(start_deg)
    return [
        (cx + r * math.cos(a0 + 2.0 * math.pi * i / n), cy + r * math.sin(a0 + 2.0 * math.pi * i / n))
        for i in range(n)
    ]


def regular_polygon(cx, cy, diameter, vertices, rotation_deg=0.0):
    r = diameter / 2.0
    a0 = math.radians(rotation_deg)
    return [
        (cx + r * math.cos(a0 + 2.0 * math.pi * i / vertices), cy + r * math.sin(a0 + 2.0 * math.pi * i / vertices))
        for i in range(vertices)
    ]


def arc_sweep(start, end, center, clockwise, full_if_closed=True):
    """Signed sweep in radians (negative for clockwise)."""
    a0 = math.atan2(start[1] - center[1], start[0] - center[0])
    a1 = math.atan2(end[1] - center[1], end[0] - center[0])
    if clockwise:
        d = a0 - a1
        while d < 0:
            d += 2.0 * math.pi
        if full_if_closed and d < 1e-9:
            d = 2.0 * math.pi
        return -d
    d = a1 - a0
    while d < 0:
        d += 2.0 * math.pi
    if full_if_closed and d < 1e-9:
        d = 2.0 * math.pi
    return d


def arc_points(start, end, center, clockwise, tol=DEFAULT_TOL):
    """Points along an arc from start to end inclusive. The radius follows the
    start point and blends linearly to the end radius (Gerber files may have
    slightly inconsistent radii); the end point is returned exactly."""
    r0 = math.dist(start, center)
    r1 = math.dist(end, center)
    sweep = arc_sweep(start, end, center, clockwise)
    n = segments_for_sweep(max(r0, r1), sweep, tol)
    a0 = math.atan2(start[1] - center[1], start[0] - center[0])
    pts = [tuple(start)]
    for i in range(1, n):
        t = i / n
        a = a0 + sweep * t
        r = r0 + (r1 - r0) * t
        pts.append((center[0] + r * math.cos(a), center[1] + r * math.sin(a)))
    pts.append(tuple(end))
    return pts


# ------------------------------------------------------------------ segments


@dataclass(frozen=True)
class Segment:
    """Centre-line path piece: kind 'line' or 'arc' (center + clockwise)."""

    kind: str
    start: tuple
    end: tuple
    center: tuple = None
    clockwise: bool = False

    def points(self, tol=DEFAULT_TOL):
        if self.kind == "arc":
            return arc_points(self.start, self.end, self.center, self.clockwise, tol)
        return [tuple(self.start), tuple(self.end)]

    def reversed(self):
        return replace(self, start=self.end, end=self.start, clockwise=not self.clockwise)

    def translated(self, dx, dy):
        c = None if self.center is None else (self.center[0] + dx, self.center[1] + dy)
        return replace(
            self,
            start=(self.start[0] + dx, self.start[1] + dy),
            end=(self.end[0] + dx, self.end[1] + dy),
            center=c,
        )

    def mirrored_x(self, axis_x):
        c = None if self.center is None else (2 * axis_x - self.center[0], self.center[1])
        return replace(
            self,
            start=(2 * axis_x - self.start[0], self.start[1]),
            end=(2 * axis_x - self.end[0], self.end[1]),
            center=c,
            clockwise=not self.clockwise,
        )

    def length(self):
        if self.kind == "arc":
            r = math.dist(self.start, self.center)
            return abs(arc_sweep(self.start, self.end, self.center, self.clockwise)) * r
        return math.dist(self.start, self.end)


def path_ring(segments, tol=DEFAULT_TOL):
    """Discretize a closed chain of segments into a ring."""
    pts = []
    for seg in segments:
        sp = seg.points(tol)
        if pts:
            sp = sp[1:]
        pts.extend(sp)
    return clean_ring(pts)


def chain_segments(segments, tol=1e-3):
    """Join unordered segments end to end into paths.

    Returns (closed_loops, open_chains); each is a list of Segment lists with
    consistent direction. Full circles (start == end arcs) are loops by
    themselves.
    """
    remaining = list(segments)
    loops = []
    chains = []

    def close(a, b):
        return abs(a[0] - b[0]) <= tol and abs(a[1] - b[1]) <= tol

    while remaining:
        seg = remaining.pop(0)
        chain = [seg]
        if close(seg.start, seg.end) and seg.kind == "arc":
            loops.append(chain)
            continue
        grown = True
        while grown and not close(chain[-1].end, chain[0].start):
            grown = False
            for i, cand in enumerate(remaining):
                if close(cand.start, chain[-1].end):
                    chain.append(remaining.pop(i))
                    grown = True
                    break
                if close(cand.end, chain[-1].end):
                    chain.append(remaining.pop(i).reversed())
                    grown = True
                    break
            if not grown:
                # try to grow backwards from the chain start
                for i, cand in enumerate(remaining):
                    if close(cand.end, chain[0].start):
                        chain.insert(0, remaining.pop(i))
                        grown = True
                        break
                    if close(cand.start, chain[0].start):
                        chain.insert(0, remaining.pop(i).reversed())
                        grown = True
                        break
        if close(chain[-1].end, chain[0].start):
            loops.append(chain)
        else:
            chains.append(chain)
    return loops, chains


# ------------------------------------------------------------------- strokes


def stroke_line(p0, p1, radius, tol=DEFAULT_TOL):
    """Stadium ring: segment p0-p1 swept by a disc of the given radius."""
    if math.dist(p0, p1) < EPS:
        return circle_ring(p0[0], p0[1], radius, tol)
    ang = math.degrees(math.atan2(p1[1] - p0[1], p1[0] - p0[0]))
    n = max(2, segments_for_sweep(radius, math.pi, tol))
    n += n % 2  # even: the cap tip is a vertex, so the bbox is exact
    pts = []
    # cap around p1 from -90 to +90 relative to the direction, then p0 cap
    for i in range(n + 1):
        a = math.radians(ang - 90 + 180.0 * i / n)
        pts.append((p1[0] + radius * math.cos(a), p1[1] + radius * math.sin(a)))
    for i in range(n + 1):
        a = math.radians(ang + 90 + 180.0 * i / n)
        pts.append((p0[0] + radius * math.cos(a), p0[1] + radius * math.sin(a)))
    return clean_ring(pts)


def stroke_line_rect(p0, p1, w, h):
    """Segment swept by an axis-aligned w x h rectangle (convex hull of the
    rectangles at both ends)."""
    corners = []
    for cx, cy in (p0, p1):
        for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            corners.append((cx + sx * w / 2.0, cy + sy * h / 2.0))
    return convex_hull(corners)


def stroke_arc(start, end, center, clockwise, radius, tol=DEFAULT_TOL):
    """Arc swept by a disc of the given radius (annular sector + round caps).
    Returns a list of rings (a full circle stroke becomes an annulus, given as
    outer ring + a clear inner ring by the caller)."""
    r = math.dist(start, center)
    sweep = arc_sweep(start, end, center, clockwise)
    a0 = math.atan2(start[1] - center[1], start[0] - center[0])
    n = segments_for_sweep(r + radius, sweep, tol)
    outer = []
    inner = []
    for i in range(n + 1):
        a = a0 + sweep * i / n
        outer.append((center[0] + (r + radius) * math.cos(a), center[1] + (r + radius) * math.sin(a)))
        ri = max(r - radius, 0.0)
        inner.append((center[0] + ri * math.cos(a), center[1] + ri * math.sin(a)))
    a1 = a0 + sweep
    sign = 1.0 if sweep > 0 else -1.0
    ncap = max(2, segments_for_sweep(radius, math.pi, tol))
    cap_end = []
    ex, ey = center[0] + r * math.cos(a1), center[1] + r * math.sin(a1)
    for i in range(1, ncap):
        a = a1 + sign * math.pi * i / ncap
        cap_end.append((ex + radius * math.cos(a), ey + radius * math.sin(a)))
    cap_start = []
    sx, sy = center[0] + r * math.cos(a0), center[1] + r * math.sin(a0)
    for i in range(1, ncap):
        a = a0 + math.pi + sign * math.pi * i / ncap
        cap_start.append((sx + radius * math.cos(a), sy + radius * math.sin(a)))
    return clean_ring(outer + cap_end + list(reversed(inner)) + cap_start)


# ----------------------------------------------------------- hull / widths


def convex_hull(points):
    pts = sorted(set((float(x), float(y)) for x, y in points))
    if len(pts) <= 2:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower = []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper = []
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def min_width(points):
    """Smallest caliper width of the convex hull of the points (the narrow
    side of the minimum-width enclosing strip). 0 for degenerate input."""
    hull = convex_hull(points)
    n = len(hull)
    if n < 3:
        return 0.0
    best = math.inf
    for i in range(n):
        x0, y0 = hull[i]
        x1, y1 = hull[(i + 1) % n]
        ex, ey = x1 - x0, y1 - y0
        el = math.hypot(ex, ey)
        if el < EPS:
            continue
        far = 0.0
        for x, y in hull:
            d = abs((x - x0) * ey - (y - y0) * ex) / el
            if d > far:
                far = d
        best = min(best, far)
    return 0.0 if best is math.inf else best


# ------------------------------------------------------------------ clipping


def clip_ring_to_rect(ring, xmin, ymin, xmax, ymax):
    """Sutherland-Hodgman clip of a ring against an axis-aligned rectangle.
    Works for concave rings too (may leave zero-width bridges, which carry no
    area). Returns a cleaned ring or [] when nothing is left."""

    def clip(pts, inside, intersect):
        out = []
        n = len(pts)
        for i in range(n):
            cur = pts[i]
            prev = pts[i - 1]
            if inside(cur):
                if not inside(prev):
                    out.append(intersect(prev, cur))
                out.append(cur)
            elif inside(prev):
                out.append(intersect(prev, cur))
        return out

    def ix(x):
        def f(a, b):
            t = (x - a[0]) / (b[0] - a[0])
            return (x, a[1] + t * (b[1] - a[1]))

        return f

    def iy(y):
        def f(a, b):
            t = (y - a[1]) / (b[1] - a[1])
            return (a[0] + t * (b[0] - a[0]), y)

        return f

    pts = list(ring)
    for inside, inter in (
        (lambda p: p[0] >= xmin, ix(xmin)),
        (lambda p: p[0] <= xmax, ix(xmax)),
        (lambda p: p[1] >= ymin, iy(ymin)),
        (lambda p: p[1] <= ymax, iy(ymax)),
    ):
        if not pts:
            return []
        pts = clip(pts, inside, inter)
    pts = clean_ring(pts)
    return pts if is_valid_ring(pts) else []


def point_in_ring(p, ring):
    x, y = p
    inside = False
    n = len(ring)
    for i in range(n):
        x0, y0 = ring[i]
        x1, y1 = ring[(i + 1) % n]
        if (y0 > y) != (y1 > y):
            xi = x0 + (y - y0) * (x1 - x0) / (y1 - y0)
            if x < xi:
                inside = not inside
    return inside
