# SPDX-License-Identifier: LGPL-2.1-or-later
"""Turn core geometry (rings, segments, Gerber features, drill holes) into
Part shapes. All shapes lie in the XY plane at the given z."""

from __future__ import annotations

import math

import FreeCAD as App
import Part

from ..core import geometry as g

V = App.Vector
PREVIEW_TOL = 0.005  # coarser arc tolerance for preview-only layers


def ring_wire(ring, z=0.0):
    pts = [V(x, y, z) for x, y in ring]
    return Part.makePolygon(pts + [pts[0]])


def ring_face(ring, z=0.0):
    return Part.Face(ring_wire(ring, z))


def faces_of(shape):
    return [] if shape is None else list(shape.Faces)


def fuse_faces(faces):
    """Union of planar faces as one shape (removeSplitter merges coplanar
    pieces); None for an empty list."""
    faces = [f for f in faces if f is not None and not f.isNull()]
    if not faces:
        return None
    if len(faces) == 1:
        return faces[0]
    return faces[0].fuse(faces[1:]).removeSplitter()


def cut_faces(shape, tools):
    tools = [t for t in tools if t is not None and not t.isNull()]
    if shape is None or not tools:
        return shape
    result = shape.cut(tools).removeSplitter()
    return result if result.Faces else None


def image_shape(shapes, z=0.0):
    """Shape of an ordered (exposure, ring) aperture image: runs of exposed
    rings are fused, runs of clear rings are cut, in file order."""
    result = None
    run = []
    run_exp = None

    def flush(res):
        if not run:
            return res
        if run_exp:
            return fuse_faces(([res] if res is not None else []) + run)
        return cut_faces(res, run)

    for exp, ring in shapes:
        if not g.is_valid_ring(ring):
            continue
        if run and exp != run_exp:
            result = flush(result)
            run = []
        run_exp = exp
        run.append(ring_face(ring, z))
    return flush(result)


def pad_shape(pad, tol=g.DEFAULT_TOL, z=0.0):
    """Union image of one paste pad, minus later clear-polarity features."""
    shape = image_shape(pad.feature.shapes(tol), z)
    for clear in pad.clears:
        shape = cut_faces(shape, [image_shape(clear.shapes(tol), z)])
    return shape


def segment_edge(seg, z=0.0):
    if seg.kind == "line":
        return Part.LineSegment(V(seg.start[0], seg.start[1], z), V(seg.end[0], seg.end[1], z)).toShape()
    sweep = g.arc_sweep(seg.start, seg.end, seg.center, seg.clockwise)
    r = math.dist(seg.start, seg.center)
    if abs(abs(sweep) - 2 * math.pi) < 1e-9:
        return Part.makeCircle(r, V(seg.center[0], seg.center[1], z), V(0, 0, 1))
    a0 = math.atan2(seg.start[1] - seg.center[1], seg.start[0] - seg.center[0])
    am = a0 + sweep / 2.0
    mid = V(seg.center[0] + r * math.cos(am), seg.center[1] + r * math.sin(am), z)
    return Part.Arc(V(seg.start[0], seg.start[1], z), mid, V(seg.end[0], seg.end[1], z)).toShape()


def loop_wire(loop, z=0.0):
    return Part.Wire([segment_edge(s, z) for s in loop])


def outline_face(outline, z=0.0):
    """Board face from an Outline: largest loop minus the other loops, with
    exact lines and arcs."""
    if not outline.loops:
        return None
    faces = [Part.Face(loop_wire(loop, z)) for loop in outline.loops]
    faces.sort(key=lambda f: f.Area, reverse=True)
    outer = faces[0]
    inner = [f for f in faces[1:] if outer.common(f).Area > 0.5 * f.Area]
    if inner:
        outer = outer.cut(inner).Faces[0]
    return outer


def rect_face(xmin, ymin, xmax, ymax, radius=0.0, z=0.0):
    """Axis-aligned rectangle face with optional corner radius."""
    w, h = xmax - xmin, ymax - ymin
    r = max(0.0, min(radius, w / 2.0 - 1e-6, h / 2.0 - 1e-6))
    if r <= 1e-6:
        return ring_face([(xmin, ymin), (xmax, ymin), (xmax, ymax), (xmin, ymax)], z)
    segs = [
        g.Segment("line", (xmin + r, ymin), (xmax - r, ymin)),
        g.Segment("arc", (xmax - r, ymin), (xmax, ymin + r), (xmax - r, ymin + r), False),
        g.Segment("line", (xmax, ymin + r), (xmax, ymax - r)),
        g.Segment("arc", (xmax, ymax - r), (xmax - r, ymax), (xmax - r, ymax - r), False),
        g.Segment("line", (xmax - r, ymax), (xmin + r, ymax)),
        g.Segment("arc", (xmin + r, ymax), (xmin, ymax - r), (xmin + r, ymax - r), False),
        g.Segment("line", (xmin, ymax - r), (xmin, ymin + r)),
        g.Segment("arc", (xmin, ymin + r), (xmin + r, ymin), (xmin + r, ymin + r), False),
    ]
    return Part.Face(loop_wire(segs, z))


def circle_face(x, y, diameter, z=0.0):
    return Part.Face(Part.Wire(Part.makeCircle(diameter / 2.0, V(x, y, z), V(0, 0, 1))))


def slot_face(start, end, diameter, z=0.0):
    r = diameter / 2.0
    if math.dist(start, end) < 1e-9:
        return circle_face(start[0], start[1], diameter, z)
    dx, dy = end[0] - start[0], end[1] - start[1]
    length = math.hypot(dx, dy)
    nx, ny = -dy / length * r, dx / length * r
    a = (start[0] + nx, start[1] + ny)
    b = (end[0] + nx, end[1] + ny)
    c = (end[0] - nx, end[1] - ny)
    d = (start[0] - nx, start[1] - ny)
    segs = [
        g.Segment("line", d, c),
        g.Segment("arc", c, b, end, False),
        g.Segment("line", b, a),
        g.Segment("arc", a, d, start, False),
    ]
    return Part.Face(loop_wire(segs, z))


def drill_faces(drill_files, z=0.0):
    faces = []
    for f in drill_files:
        faces.extend(circle_face(h.x, h.y, h.diameter, z) for h in f.holes)
        faces.extend(slot_face(s.start, s.end, s.diameter, z) for s in f.slots)
    return faces


def layer_preview(layer, z=0.0, tol=PREVIEW_TOL):
    """Compound of the dark feature faces of a layer, without booleans (fast
    for copper/silk). Clear-polarity features are skipped; the count of
    skipped features is returned for the caller to report."""
    faces = []
    skipped = 0
    for f in layer.features:
        if not f.dark:
            skipped += 1
            continue
        for exp, ring in f.shapes(tol):
            if exp and g.is_valid_ring(ring):
                try:
                    faces.append(ring_face(ring, z))
                except Part.OCCError:
                    skipped += 1
    return Part.makeCompound(faces), skipped


def mirror_x(shape, axis_x):
    """Mirror a shape about the plane x = axis_x (bottom-side stencils)."""
    return shape.mirror(V(axis_x, 0, 0), V(1, 0, 0))
