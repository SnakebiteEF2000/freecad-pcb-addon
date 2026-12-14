# SPDX-License-Identifier: LGPL-2.1-or-later
import os

import pytest
from conftest import FIXTURE_DIR

from freecad.stencil_workbench.core import excellon


def fixture(name):
    return os.path.join(FIXTURE_DIR, "flarm-bridge-" + name)


def test_fixture_pth_matches_drill_report():
    f = excellon.parse_excellon_file(fixture("PTH.drl"))
    assert f.warnings == []
    assert f.plated is True and f.units == "MM"
    assert f.counts_by_diameter() == {0.3: 162, 0.8: 6, 1.0: 21, 1.02: 6, 1.1: 8, 1.5: 2, 1.8: 2, 1.9: 2}
    assert len(f.holes) == 209 and f.slots == []
    assert all(h.plated for h in f.holes)
    assert (f.holes[0].x, f.holes[0].y) == pytest.approx((101.27, -101.12))


def test_fixture_npth_matches_drill_report():
    f = excellon.parse_excellon_file(fixture("NPTH.drl"))
    assert f.warnings == []
    assert f.counts_by_diameter() == {3.0: 1, 3.2: 2, 3.3: 2}
    assert not any(h.plated for h in f.holes)
    h1 = [h for h in f.holes if h.diameter == pytest.approx(3.2)]
    assert [(h.x, h.y) for h in h1] == [pytest.approx((103.9, -144.55)), pytest.approx((143.0, -144.1))]


def test_merged_holes_order():
    pth = excellon.parse_excellon_file(fixture("PTH.drl"))
    npth = excellon.parse_excellon_file(fixture("NPTH.drl"))
    holes = excellon.merged_holes([pth, npth])
    assert len(holes) == 214
    assert holes[209].diameter == pytest.approx(3.0) and holes[209].plated is False


def test_inch_leading_zeros_implied_decimal():
    text = "M48\nINCH,LZ\nT1C0.0320\n%\nT1\nX01Y0025\nX-0125Y02\nM30\n"
    f = excellon.parse_excellon(text)
    # LZ, 2.4 format: X01 -> 01.0000 in, Y0025 -> 00.2500 in, Y02 -> 02.0000 in
    assert [(h.x, h.y) for h in f.holes] == [
        pytest.approx((25.4, 6.35)),
        pytest.approx((-1.25 * 25.4, 2.0 * 25.4)),
    ]
    assert f.holes[0].diameter == pytest.approx(0.032 * 25.4)


def test_metric_trailing_zeros_and_format_spec():
    text = "M48\nMETRIC,TZ,000.000\nT01F00S00C0.800\n%\nG90\nT01\nX12500Y-3000\nY-4000\nM30\n"
    f = excellon.parse_excellon(text)
    assert [(h.x, h.y) for h in f.holes] == [pytest.approx((12.5, -3.0)), pytest.approx((12.5, -4.0))]


def test_incremental_mode():
    text = "M48\nMETRIC\nT1C1.0\n%\nT1\nX1.0Y1.0\nG91\nX1.0Y0.0\nX1.0Y0.0\nG90\nX0.0Y0.0\nM30\n"
    f = excellon.parse_excellon(text)
    assert [(h.x, h.y) for h in f.holes] == [(1.0, 1.0), (2.0, 1.0), (3.0, 1.0), (0.0, 0.0)]


def test_g85_slot():
    text = "M48\nMETRIC\nT1C0.6\n%\nG90\nG05\nT1\nX1.0Y2.0G85X3.0Y2.0\nX5.0Y5.0\nM30\n"
    f = excellon.parse_excellon(text, plated=True)
    assert len(f.slots) == 1 and len(f.holes) == 1
    s = f.slots[0]
    assert (s.start, s.end, s.diameter, s.plated) == ((1.0, 2.0), (3.0, 2.0), 0.6, True)


def test_routed_slot():
    text = (
        "M48\nMETRIC\nT1C0.8\n%\nG90\nT1\n"
        "G00X10.0Y10.0\nM15\nG01X12.0Y10.0\nM16\nG05\nX20.0Y20.0\nM30\n"
    )
    f = excellon.parse_excellon(text)
    assert [(s.start, s.end) for s in f.slots] == [((10.0, 10.0), (12.0, 10.0))]
    assert [(h.x, h.y) for h in f.holes] == [(20.0, 20.0)]


def test_tool_level_plating_overrides_file_level():
    text = (
        "M48\n; #@! TF.FileFunction,MixedPlating,1,2\nMETRIC\n"
        "; #@! TA.AperFunction,Plated,PTH,ComponentDrill\nT1C1.0\n"
        "; #@! TA.AperFunction,NonPlated,NPTH,ComponentDrill\nT2C3.0\n%\n"
        "T1\nX0Y0\nT2\nX5.0Y5.0\nM30\n"
    )
    f = excellon.parse_excellon(text, plated=None)
    assert [h.plated for h in f.holes] == [True, False]


def test_m71_m72_and_header_end_m95():
    f = excellon.parse_excellon("M48\nM72\nT1C0.04\nM95\nT1\nX1.0Y1.0\nM71\nX1.0Y1.0\nM30\n")
    assert f.tools[1].diameter == pytest.approx(1.016)
    assert [(h.x, h.y) for h in f.holes] == [pytest.approx((25.4, 25.4)), pytest.approx((1.0, 1.0))]


def test_errors_and_warnings():
    with pytest.raises(excellon.ExcellonError):
        excellon.parse_excellon("M48\nMETRIC\n%\nT5\nX1Y1\nM30\n")
    f = excellon.parse_excellon("M48\nMETRIC\nT1C1\n%\nT1\nX1.0Y1.0\n")
    assert any("M30" in w for w in f.warnings)


def test_bbox_and_translated():
    text = "M48\nMETRIC\nT1C1.0\nT2C0.6\n%\nG90\nT1\nX1.0Y2.0\nT2\nX4.0Y2.0G85X6.0Y5.0\nM30\n"
    f = excellon.parse_excellon(text, plated=False)
    assert f.bbox() == pytest.approx((0.5, 1.5, 6.3, 5.3))
    assert excellon.DrillFile().bbox() is None
    t = f.translated(-3.0, 1.0)
    assert [(h.x, h.y, h.diameter, h.plated, h.tool) for h in t.holes] == [(-2.0, 3.0, 1.0, False, 1)]
    assert [(s.start, s.end, s.diameter) for s in t.slots] == [((1.0, 3.0), (3.0, 6.0), 0.6)]
    assert t.bbox() == pytest.approx((-2.5, 2.5, 3.3, 6.3))
    assert (f.holes[0].x, f.slots[0].start) == (1.0, (4.0, 2.0))  # original untouched
