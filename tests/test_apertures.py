# SPDX-License-Identifier: LGPL-2.1-or-later
import pytest

from freecad.stencil_workbench.core import apertures as ap


def test_parse_overrides():
    table, errors = ap.parse_overrides(["U3#2=off", " R1#1 = -0.05 ", "C5=0.1mm", "D1#1=skip", "", "bad", "X=abc"])
    assert table["U3#2"] == ap.Override(disabled=True)
    assert table["R1#1"].offset == pytest.approx(-0.05)
    assert table["C5"].offset == pytest.approx(0.1)
    assert table["D1#1"].disabled
    assert len(errors) == 2


def test_override_precedence():
    table, _ = ap.parse_overrides(["U1=-0.1", "U1#3=off"])
    assert ap.override_for(table, "U1#3", "U1").disabled
    assert ap.override_for(table, "U1#4", "U1").offset == pytest.approx(-0.1)
    assert ap.override_for(table, "R1#1", "R1") is None
    assert ap.format_override(table["U1"]) == "-0.1"
    assert ap.format_override(table["U1#3"]) == "off"


def test_windowpane_grid_auto_and_explicit():
    assert ap.windowpane_grid(2.5, 2.3, 0.4, max_cell=2.0) == (2, 2)
    assert ap.windowpane_grid(1.9, 5.0, 0.4, max_cell=2.0) == (1, 3)
    assert ap.windowpane_grid(10, 10, 0.4, grid_x=3, grid_y=1) == (3, 1)


def test_windowpane_cells_and_webs_partition_the_box():
    box = (0.0, 0.0, 5.0, 3.0)
    cells = ap.windowpane_cells(box, 0.5, 2, 2)
    assert len(cells) == 4
    for x0, y0, x1, y1 in cells:
        assert x1 - x0 == pytest.approx(2.25) and y1 - y0 == pytest.approx(1.25)
    webs = ap.windowpane_webs(box, 0.5, 2, 2)
    assert len(webs) == 2
    vx = webs[0]
    assert (vx[0], vx[2]) == pytest.approx((2.25, 2.75))
    hy = webs[1]
    assert (hy[1], hy[3]) == pytest.approx((1.25, 1.75))
    assert ap.windowpane_webs(box, 0.5, 1, 1) == []


def test_outer_rect_border_and_fixed():
    board = (100.0, -148.4, 146.6, -99.85)
    rect, w = ap.outer_rect(board, "Border", border=10)
    assert rect == pytest.approx((90.0, -158.4, 156.6, -89.85)) and w == []
    rect, w = ap.outer_rect(board, "Fixed", size_x=100, size_y=80)
    assert rect[2] - rect[0] == pytest.approx(100) and rect[3] - rect[1] == pytest.approx(80)
    assert (rect[0] + rect[2]) / 2 == pytest.approx(123.3)
    rect, w = ap.outer_rect(board, "Fixed", size_x=40, size_y=40)
    assert rect[2] - rect[0] == pytest.approx(48.6) and len(w) == 1


def test_mounting_holes_kept_and_dropped():
    board = (0.0, 0.0, 40.0, 40.0)
    outer, _ = ap.outer_rect(board, "Border", border=10)
    pts, w = ap.mounting_holes(outer, board, 3.2, 5.0)
    assert sorted(pts) == sorted([(-5.0, -5.0), (45.0, -5.0), (45.0, 45.0), (-5.0, 45.0)]) and w == []
    outer, _ = ap.outer_rect(board, "Border", border=3)
    pts, w = ap.mounting_holes(outer, board, 3.2, 5.0)
    assert pts == [] and len(w) == 1


def test_label_slot():
    board = (0.0, 0.0, 40.0, 40.0)
    outer, _ = ap.outer_rect(board, "Border", border=10)
    holes, _ = ap.mounting_holes(outer, board, 3.2, 5.0)
    (x, y, width), reason = ap.label_slot(outer, board, 4.0, holes, 3.2)
    assert reason is None
    assert y == pytest.approx(-5.0) and x == pytest.approx(20.0)
    assert width == pytest.approx(50.0 - 2 * (1.6 + 0.5))  # between the corner holes
    slot, reason = ap.label_slot(ap.outer_rect(board, "Border", border=2)[0], board, 4.0)
    assert slot is None and "4.0 mm" in reason


def test_expand_label():
    assert ap.expand_label("{project} {side} {thickness}mm", project="fb", side="TOP", thickness="0.20") == "fb TOP 0.20mm"
    assert ap.expand_label("{unknown} x", project="p") == "{unknown} x"
    assert ap.expand_label("broken {", project="p") == "broken {"


def test_merge_overrides():
    lines = ["U1=-0.05", "R4#1=off", "C8#1=0.1"]
    new, errors = ap.merge_overrides(lines, {"R4#1": "", "C8#1": "-0.02", "D1#1": "off", "X#1": "bogus"})
    assert new == ["U1=-0.05", "C8#1=-0.02", "D1#1=off"]
    assert len(errors) == 1 and "bogus" in errors[0]
    assert ap.merge_overrides([], {})[0] == []
