# SPDX-License-Identifier: LGPL-2.1-or-later
import math

import pytest

from freecad.stencil_workbench.core import geometry as g

SQUARE = [(0.0, 0.0), (2.0, 0.0), (2.0, 2.0), (0.0, 2.0)]


def test_area_perimeter_centroid():
    assert g.ring_signed_area(SQUARE) == pytest.approx(4.0)
    assert g.ring_signed_area(list(reversed(SQUARE))) == pytest.approx(-4.0)
    assert g.ring_perimeter(SQUARE) == pytest.approx(8.0)
    assert g.ring_centroid(SQUARE) == pytest.approx((1.0, 1.0))
    tri = [(0, 0), (3, 0), (0, 3)]
    assert g.ring_centroid(tri) == pytest.approx((1.0, 1.0))


def test_clean_ring_drops_duplicates():
    assert g.clean_ring([(0, 0), (0, 0), (1, 0), (1, 1), (0, 0)]) == [(0, 0), (1, 0), (1, 1)]


def test_circle_ring_is_inscribed_and_symmetric():
    ring = g.circle_ring(1.0, 2.0, 0.5)
    assert len(ring) % 4 == 0
    assert all(math.dist(p, (1.0, 2.0)) == pytest.approx(0.5) for p in ring)
    assert g.bbox(ring) == pytest.approx((0.5, 1.5, 1.5, 2.5))
    # sagitta <= tol
    n = len(ring)
    assert 0.5 * (1 - math.cos(math.pi / n)) <= g.DEFAULT_TOL + 1e-12


def test_arc_points_hit_endpoints_exactly():
    pts = g.arc_points((1.0, 0.0), (0.0, 1.0), (0.0, 0.0), clockwise=False)
    assert pts[0] == (1.0, 0.0) and pts[-1] == (0.0, 1.0)
    assert all(math.hypot(*p) == pytest.approx(1.0) for p in pts)
    cw = g.arc_sweep((1.0, 0.0), (0.0, 1.0), (0.0, 0.0), clockwise=True)
    assert cw == pytest.approx(-1.5 * math.pi)


def test_min_width_rotated_rectangle():
    rect = [(-2.0, -0.5), (2.0, -0.5), (2.0, 0.5), (-2.0, 0.5)]
    for deg in (0, 17, 45, 90, 133):
        assert g.min_width(g.rotate_ring(rect, deg)) == pytest.approx(1.0)
    assert g.min_width([(0, 0), (1, 1)]) == 0.0


def test_clip_ring_to_rect():
    clipped = g.clip_ring_to_rect(SQUARE, 1.0, -1.0, 5.0, 1.5)
    assert g.ring_area(clipped) == pytest.approx(1.5)
    assert g.clip_ring_to_rect(SQUARE, 3.0, 3.0, 4.0, 4.0) == []
    # concave L shape keeps the right area
    ell = [(0, 0), (3, 0), (3, 1), (1, 1), (1, 3), (0, 3)]
    assert g.ring_area(g.clip_ring_to_rect(ell, 0, 0, 2, 2)) == pytest.approx(3.0)


def test_point_in_ring_and_mirror():
    assert g.point_in_ring((1.0, 1.0), SQUARE)
    assert not g.point_in_ring((3.0, 1.0), SQUARE)
    m = g.mirror_x_ring(SQUARE, 5.0)
    assert g.bbox(m) == pytest.approx((8.0, 0.0, 10.0, 2.0))
    assert g.ring_signed_area(m) == pytest.approx(4.0)  # orientation kept


def test_segment_mirror_keeps_arc_geometry():
    s = g.Segment("arc", (1.0, 0.0), (0.0, 1.0), (0.0, 0.0), False)
    m = s.mirrored_x(0.0)
    assert m.start == (-1.0, 0.0) and m.end == (0.0, 1.0) and m.clockwise
    assert m.length() == pytest.approx(s.length())


def test_centering_offset_uses_the_outline_bbox():
    outline = (100.0, -148.4, 146.6, -99.85)
    other = (0.0, 0.0, 500.0, 500.0)  # ignored while there is an outline
    assert g.centering_offset(outline, [other]) == pytest.approx((-123.3, 124.125))


def test_centering_offset_falls_back_to_all_extents():
    boxes = [None, (0.0, 0.0, 2.0, 1.0), (-4.0, 0.5, 1.0, 3.0), None]
    assert g.centering_offset(None, boxes) == pytest.approx((1.0, -1.5))
    assert g.centering_offset(None, []) == (0.0, 0.0)
    assert g.centering_offset(None, [None]) == (0.0, 0.0)
