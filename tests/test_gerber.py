# SPDX-License-Identifier: LGPL-2.1-or-later
import math
import os

import pytest
from conftest import FIXTURE_DIR

from freecad.stencil_workbench.core import geometry as g
from freecad.stencil_workbench.core import gerber

HEADER = "%FSLAX46Y46*%\n%MOMM*%\n%LPD*%\nG01*\n"

# Arcs become inscribed polygons with <= 1 um chord deviation, so circle areas
# come out up to ~0.4 % low for the radii used here.
POLY_REL = 4e-3


def parse(body, header=HEADER):
    return gerber.parse_gerber(header + body + "M02*\n")


def image_area(shapes, step=0.004):
    """Area of an ordered (exposure, ring) image by grid sampling (the last
    ring containing a point decides), to check unions independent of FreeCAD."""
    box = None
    for _, ring in shapes:
        box = g.bbox_union(box, g.bbox(ring))
    x0, y0, x1, y1 = box
    nx = int(math.ceil((x1 - x0) / step))
    ny = int(math.ceil((y1 - y0) / step))
    hits = 0
    for i in range(nx):
        x = x0 + (i + 0.5) * step
        for j in range(ny):
            y = y0 + (j + 0.5) * step
            inside = False
            for exp, ring in shapes:
                if g.point_in_ring((x, y), ring):
                    inside = exp
            hits += inside
    return hits * step * step


def fixture(name):
    return os.path.join(FIXTURE_DIR, "flarm-bridge-" + name)


# ------------------------------------------------------------- expressions


@pytest.mark.parametrize(
    "expr,vars,expected",
    [
        ("1.5", {}, 1.5),
        ("$1+$1", {1: 0.225}, 0.45),
        ("-$2x(3+1)/2", {2: 1.5}, -3.0),
        ("$1X2-0.5", {1: 2}, 3.5),
        ("--1", {}, 1.0),
        ("$9", {}, 0.0),
        ("2x3+4x5", {}, 26.0),
        ("10/4/5", {}, 0.5),
        ("(1+2)x(3-1)", {}, 6.0),
    ],
)
def test_eval_expr(expr, vars, expected):
    assert gerber.eval_expr(expr, vars) == pytest.approx(expected)


def test_eval_expr_rejects_garbage():
    with pytest.raises(gerber.GerberError):
        gerber.eval_expr("1+", {})
    with pytest.raises(gerber.GerberError):
        gerber.eval_expr("1/0", {})


# ------------------------------------------------------- format and units


def test_format_leading_zero_omission_mm():
    layer = parse("%ADD10C,0.5*%\nD10*\nX1500000Y-2250000D03*\n")
    assert layer.features[0].position == pytest.approx((1.5, -2.25))
    assert layer.warnings == []


def test_format_trailing_zero_omission_and_inches():
    layer = gerber.parse_gerber("%FSTAX24Y24*MOIN*%\n%ADD10C,0.01*%\nD10*\nX01Y005D03*\nM02*\n")
    f = layer.features[0]
    # trailing zeros omitted: X01 -> 01.0000 in, Y005 -> 00.5000 in
    assert f.position == pytest.approx((25.4, 12.7))
    assert f.aperture.params[0] == pytest.approx(0.254)


def test_decimal_point_coordinates_and_incremental():
    layer = gerber.parse_gerber("%FSLIX33Y33*%%MOMM*%%ADD10C,1*%D10*X1000Y1000D03*X2000Y0D03*M02*")
    assert [f.position for f in layer.flashes()] == [pytest.approx((1.0, 1.0)), pytest.approx((3.0, 1.0))]


def test_modal_coordinates_and_deprecated_forms():
    layer = parse("%ADD10C,1*%\nG54D10*\nX1000000Y2000000D03*\nX3000000D03*\nY0*\n")
    # 'Y0*' repeats the last operation (D03) per the deprecated modal rule
    assert [f.position for f in layer.flashes()] == [(1.0, 2.0), (3.0, 2.0), (3.0, 0.0)]


# ------------------------------------------------------ standard apertures


def test_circle_aperture_with_hole():
    layer = parse("%ADD10C,1.0X0.4*%\nD10*\nX0Y0D03*\n")
    shapes = layer.features[0].shapes()
    assert [e for e, _ in shapes] == [True, False]
    assert g.ring_area(shapes[0][1]) == pytest.approx(math.pi * 0.25, rel=POLY_REL)
    assert image_area(shapes, 0.01) == pytest.approx(math.pi * (0.25 - 0.04), rel=0.02)


def test_rect_obround_polygon_apertures():
    layer = parse(
        "%ADD10R,2X1*%\n%ADD11O,2X1*%\n%ADD12P,2X4X45*%\n"
        "D10*\nX0Y0D03*\nD11*\nX5000000Y0D03*\nD12*\nX10000000Y0D03*\n"
    )
    rect, obround, poly = (f.shapes()[0][1] for f in layer.features)
    assert g.ring_area(rect) == pytest.approx(2.0)
    assert g.ring_area(obround) == pytest.approx(1.0 + math.pi * 0.25, rel=POLY_REL)
    assert g.bbox(obround) == pytest.approx((4.0, -0.5, 6.0, 0.5), abs=1e-6)
    # square with circumradius 1, rotated 45 deg -> axis-aligned, side sqrt(2)
    assert g.ring_area(poly) == pytest.approx(2.0)
    assert g.bbox(poly) == pytest.approx((10 - 0.7071068, -0.7071068, 10 + 0.7071068, 0.7071068))


# --------------------------------------------------------- aperture macros


def test_macro_primitives_and_rotation():
    body = (
        "%AMTEST*\n0 comment line*\n$3=$1x2*\n"
        "21,1,$3,$2,0,0,30*\n"  # centre line 2 x 0.5, rotated 30 deg about origin
        "1,0,0.2,0,0*\n"  # clear hole
        "%\n%ADD10TEST,1X0.5*%\nD10*\nX0Y0D03*\n"
    )
    shapes = parse(body).features[0].shapes()
    assert [e for e, _ in shapes] == [True, False]
    rect = shapes[0][1]
    assert g.ring_area(rect) == pytest.approx(1.0)
    angle = math.degrees(math.atan2(rect[1][1] - rect[0][1], rect[1][0] - rect[0][0]))
    assert angle == pytest.approx(30.0)


def test_macro_vector_line_outline_polygon():
    body = (
        "%AMVL*20,1,0.5,0,0,2,0,90*%\n"
        "%AMOUT*4,1,3,0,0,1,0,1,1,0,0,0*%\n"
        "%AMPOLY*5,1,6,0,0,2,0*%\n"
        "%ADD10VL*%\n%ADD11OUT*%\n%ADD12POLY*%\n"
        "D10*\nX0Y0D03*\nD11*\nX0Y0D03*\nD12*\nX0Y0D03*\n"
    )
    v, o, p = (f.shapes()[0][1] for f in parse(body).features)
    assert g.ring_area(v) == pytest.approx(1.0)
    assert g.bbox(v) == pytest.approx((-0.25, 0.0, 0.25, 2.0), abs=1e-9)  # rotated 90 deg
    assert g.ring_area(o) == pytest.approx(0.5)
    assert len(o) == 3  # closing point dropped
    assert g.ring_area(p) == pytest.approx(3 * math.sqrt(3) / 2.0)


def test_macro_thermal():
    body = "%AMT*7,0,0,2,1,0.2,0*%\n%ADD10T*%\nD10*\nX0Y0D03*\n"
    shapes = parse(body).features[0].shapes()
    assert len(shapes) == 4
    ring_area = math.pi * (1.0 - 0.25)
    # two gap strips (width 0.2) cross the annulus (r 0.5..1) on both sides
    gap_area = 2 * 2 * 0.2 * (1.0 - 0.5)
    total = sum(g.ring_area(r) for _, r in shapes)
    assert total == pytest.approx(ring_area - gap_area, rel=0.01)


def test_fixture_roundrect_macro_union_area():
    layer = gerber.parse_gerber_file(fixture("F_Paste.gtp"))
    pad = layer.pads()[0]  # D10: RoundRect r=0.225, corners +-0.225/+-0.425
    assert pad.aperture == "D10"
    shapes = pad.feature.shapes()
    assert len(shapes) == 9 and all(e for e, _ in shapes)
    box = None
    for _, r in shapes:
        box = g.bbox_union(box, g.bbox(r))
    assert box == pytest.approx((125.65 - 0.45, -130.55 - 0.65, 125.65 + 0.45, -130.55 + 0.65), abs=1e-6)
    expected = 0.9 * 1.3 - (4 - math.pi) * 0.225**2
    assert image_area(shapes, 0.004) == pytest.approx(expected, rel=0.01)


def test_fixture_freepoly_with_rotation_parameter():
    layer = gerber.parse_gerber_file(fixture("F_Paste.gtp"))
    pad = layer.pads()[1]
    assert pad.id == "U3#2" and pad.aperture == "D11"
    (exp, ring), = pad.feature.shapes()
    assert exp and len(ring) == 8  # the repeated closing vertex is dropped
    assert g.ring_area(ring) == pytest.approx(3.125 * 1.733 + 1.475 * 0.9)
    # rotated 90 deg about the flash point (127.15, -130.4625)
    assert g.bbox(ring) == pytest.approx((127.15 - 0.8665, -130.4625 - 0.7375, 127.15 + 0.8665, -130.4625 + 3.8625))
    # off-centre shape: centroid is not the flash point
    cx, cy = g.ring_centroid(ring)
    assert cx == pytest.approx(127.15) and cy > -130.4625 + 1.0


# --------------------------------------------------------- draws and arcs


def test_linear_draw_with_circle_aperture_is_stadium():
    layer = parse("%ADD10C,0.5*%\nD10*\nX0Y0D02*\nX2000000Y0D01*\n")
    f = layer.features[0]
    assert f.kind == "line"
    assert f.segments[0] == g.Segment("line", (0.0, 0.0), (2.0, 0.0))
    assert g.ring_area(f.shapes()[0][1]) == pytest.approx(2 * 0.5 + math.pi * 0.0625, rel=1e-3)


def test_linear_draw_with_rect_aperture():
    layer = parse("%ADD10R,0.5X0.5*%\nD10*\nX0Y0D02*\nX2000000Y2000000D01*\n")
    ring = layer.features[0].shapes()[0][1]
    # hexagon: two squares plus the swept band between them
    assert g.ring_area(ring) == pytest.approx(0.25 + 2 * 0.5 * 2.0)


def test_multi_quadrant_arc_draw():
    layer = parse("%ADD10C,0.2*%\nD10*\nG75*\nX1000000Y0D02*\nG03*\nX0Y1000000I-1000000J0D01*\n")
    f = layer.features[0]
    seg = f.segments[0]
    assert f.kind == "arc" and seg.center == pytest.approx((0.0, 0.0)) and not seg.clockwise
    assert seg.length() == pytest.approx(math.pi / 2)
    # quarter annulus (r 0.9..1.1) plus two round caps
    expected = math.pi / 4 * (1.1**2 - 0.9**2) + math.pi * 0.01
    assert g.ring_area(f.shapes()[0][1]) == pytest.approx(expected, rel=POLY_REL)


def test_full_circle_arc_stroke_is_annulus():
    layer = parse("%ADD10C,0.2*%\nD10*\nG75*\nX1000000Y0D02*\nG02*\nX1000000Y0I-1000000J0D01*\n")
    shapes = layer.features[0].shapes()
    assert [e for e, _ in shapes] == [True, False]


def test_single_quadrant_arc():
    layer = parse("%ADD10C,0.1*%\nD10*\nG74*\nX1000000Y0D02*\nG03*\nX0Y1000000I1000000J0D01*\n")
    seg = layer.features[0].segments[0]
    assert seg.center == pytest.approx((0.0, 0.0))  # unsigned I/J resolved


def test_region_with_arcs_full_circle():
    body = "G36*\nG75*\nX1000000Y0D02*\nG03*\nX1000000Y0I-1000000J0D01*\nG37*\n"
    f = parse(body).features[0]
    assert f.kind == "region"
    (exp, ring), = f.shapes()
    assert g.ring_area(ring) == pytest.approx(math.pi, rel=POLY_REL)


def test_region_multiple_contours_and_polarity():
    body = (
        "G36*\nX0Y0D02*\nX2000000Y0D01*\nX2000000Y2000000D01*\nX0Y2000000D01*\nX0Y0D01*\n"
        "X5000000Y0D02*\nX6000000Y0D01*\nX6000000Y1000000D01*\nX5000000Y0D01*\nG37*\n"
        "%LPC*%\n%ADD10C,0.5*%\nD10*\nX1000000Y1000000D03*\n%LPD*%\nX9000000Y0D03*\n"
    )
    layer = parse(body)
    region, clear, dark = layer.features
    assert [g.ring_area(r) for _, r in region.shapes()] == pytest.approx([4.0, 0.5])
    assert (region.dark, clear.dark, dark.dark) == (True, False, True)
    pads = layer.pads()
    assert [p.id for p in pads] == ["P1", "P2"]
    assert pads[0].clears == [clear] and pads[1].clears == []
    assert [d for d, _ in layer.polygons()] == [True, False, True]


def test_unclosed_region_is_closed_with_warning():
    layer = parse("G36*\nX0Y0D02*\nX1000000Y0D01*\nX1000000Y1000000D01*\nG37*\n")
    assert g.ring_area(layer.features[0].shapes()[0][1]) == pytest.approx(0.5)
    assert any("not closed" in w for w in layer.warnings)


# ------------------------------------------------------------ step repeat


def test_step_and_repeat():
    body = "%SRX3Y2I5.0J4.0*%\n%ADD10C,1*%\nD10*\nX0Y0D03*\n%SR*%\nX100000000Y0D03*\n"
    layer = parse(body)
    pos = [f.position for f in layer.flashes()]
    assert len(pos) == 7
    assert sorted(pos[:6]) == sorted((5.0 * i, 4.0 * j) for i in range(3) for j in range(2))
    assert pos[6] == (100.0, 0.0)


def test_step_and_repeat_closed_at_end_of_file():
    layer = parse("%SRX2Y1I1J0*%\n%ADD10C,0.1*%\nD10*\nX0Y0D03*\n")
    assert len(layer.features) == 2


# -------------------------------------------------------------- attributes


def test_attributes_do_not_change_geometry_and_label_pads():
    body = (
        "%TF.FileFunction,Paste,Top*%\n%TA.AperFunction,SMDPad,CuDef*%\n%ADD10C,1*%\n%TD*%\n"
        "D10*\n%TO.C,R1*%\nX0Y0D03*\nX1000000Y0D03*\n%TD*%\nX2000000Y0D03*\n"
    )
    layer = parse(body)
    assert layer.file_function == "Paste,Top"
    assert [p.id for p in layer.pads()] == ["R1#1", "R1#2", "P3"]
    assert layer.warnings == []


def test_unknown_commands_are_warnings():
    layer = parse("%XXFOO*%\nG99*\n")
    assert len(layer.warnings) == 2


def test_errors():
    with pytest.raises(gerber.GerberError):
        parse("D11*\n")  # undefined aperture
    with pytest.raises(gerber.GerberError):
        parse("%ADD10NOPE,1*%\n")  # undefined macro


# ---------------------------------------------------------------- fixture


@pytest.mark.parametrize(
    "name",
    [
        "F_Paste.gtp",
        "B_Paste.gbp",
        "Edge_Cuts.gm1",
        "F_Cu.gtl",
        "B_Cu.gbl",
        "F_Mask.gts",
        "B_Mask.gbs",
        "F_Silkscreen.gto",
        "B_Silkscreen.gbo",
    ],
)
def test_fixture_files_parse_without_warnings(name):
    layer = gerber.parse_gerber_file(fixture(name))
    assert layer.warnings == []
    for _dark, shapes in layer.polygons():
        for _, ring in shapes:
            assert len(ring) >= 3


def test_fixture_paste_top_has_116_pads():
    layer = gerber.parse_gerber_file(fixture("F_Paste.gtp"))
    pads = layer.pads()
    assert len(layer.flashes()) == 116 and len(pads) == 116
    ids = [p.id for p in pads]
    assert len(set(ids)) == 116
    assert ids[:3] == ["U3#1", "U3#2", "U3#3"]
    assert all(p.component for p in pads)
    assert layer.file_function == "Paste,Top"


def test_fixture_paste_bottom_is_empty():
    layer = gerber.parse_gerber_file(fixture("B_Paste.gbp"))
    assert layer.features == [] and layer.pads() == []
    assert layer.file_function == "Paste,Bot"


def test_fixture_outline():
    outline = gerber.extract_outline(gerber.parse_gerber_file(fixture("Edge_Cuts.gm1")))
    assert len(outline.loops) == 1 and outline.warnings == []
    assert len(outline.loops[0]) == 8
    assert outline.bbox() == pytest.approx((100.0, -148.4, 146.6, -99.85))
    expected = 46.6 * 48.55 - (4 - math.pi) * 1.0**2
    assert g.ring_area(outline.outer_ring()) == pytest.approx(expected, rel=1e-4)



def test_fixture_layer_translated_keeps_pad_ids():
    layer = gerber.parse_gerber_file(fixture("F_Paste.gtp"))
    dx, dy = -123.3, 124.125
    moved = layer.translated(dx, dy)
    pads, moved_pads = layer.pads(), moved.pads()
    assert [p.id for p in moved_pads] == [p.id for p in pads]
    assert [p.component for p in moved_pads] == [p.component for p in pads]
    for p, q in zip(pads, moved_pads):
        assert q.position == pytest.approx((p.position[0] + dx, p.position[1] + dy))
    box, mbox = layer.bbox(), moved.bbox()
    assert mbox == pytest.approx((box[0] + dx, box[1] + dy, box[2] + dx, box[3] + dy))
    assert layer.pads()[0].position == pytest.approx(pads[0].position)  # original untouched


def test_fixture_outline_translated_and_centring_offset():
    layer = gerber.parse_gerber_file(fixture("Edge_Cuts.gm1"))
    dx, dy = g.centering_offset(gerber.extract_outline(layer).bbox())
    assert (dx, dy) == pytest.approx((-123.3, 124.125))
    centred = gerber.extract_outline(layer.translated(dx, dy))
    assert centred.bbox() == pytest.approx((-23.3, -24.275, 23.3, 24.275))


def test_translated_region_line_and_arc():
    layer = parse(
        "%ADD10C,0.2*%\nG36*\nX0Y0D02*\nX1000000Y0D01*\nX1000000Y1000000D01*\nX0Y1000000D01*\nX0Y0D01*\nG37*\n"
        "D10*\nX3000000Y0D02*\nX4000000Y0D01*\nG75*\nG03X5000000Y1000000I0J1000000D01*\n"
    )
    moved = layer.translated(2.0, -3.0)
    assert [f.kind for f in moved.features] == ["region", "line", "arc"]
    for f, m in zip(layer.features, moved.features):
        box = f.bbox()
        assert m.bbox() == pytest.approx((box[0] + 2.0, box[1] - 3.0, box[2] + 2.0, box[3] - 3.0))
    assert moved.features[2].segments[0].center == pytest.approx((6.0, -2.0))


def test_fixture_centring_offset_without_outline():
    """Without an outline the centre is that of every other layer's extent
    (paste, copper, silk, drills): here x from silk top/copper, y from silk top."""
    from freecad.stencil_workbench.core import excellon

    boxes = [gerber.parse_gerber_file(fixture(n)).bbox()
             for n in ("F_Paste.gtp", "B_Paste.gbp", "F_Cu.gtl", "B_Cu.gbl", "F_Silkscreen.gto", "B_Silkscreen.gbo")]
    boxes += [excellon.parse_excellon_file(fixture(n)).bbox() for n in ("PTH.drl", "NPTH.drl")]
    assert boxes[1] is None  # empty bottom paste is skipped
    assert g.centering_offset(None, boxes) == pytest.approx(((-100.19 - 146.0995) / 2, (148.185 + 100.065) / 2))

def test_outline_chaining_reverses_segments():
    segs = [
        g.Segment("line", (0, 0), (1, 0)),
        g.Segment("line", (1, 1), (1, 0)),  # reversed on purpose
        g.Segment("line", (0, 1), (1, 1)),
        g.Segment("line", (0, 1), (0, 0)),
    ]
    loops, chains = g.chain_segments(segs)
    assert len(loops) == 1 and chains == []
    assert g.ring_area(g.path_ring(loops[0])) == pytest.approx(1.0)
