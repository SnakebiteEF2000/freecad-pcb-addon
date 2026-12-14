# SPDX-License-Identifier: LGPL-2.1-or-later
import math

import pytest

from freecad.stencil_workbench.core import scaling as sc


def test_printed_thickness_defaults():
    assert sc.printed_thickness(sc.DEFAULT_LAYER_HEIGHT, sc.DEFAULT_LAYER_COUNT) == pytest.approx(0.2)
    assert sc.printed_thickness(0.08, 3) == pytest.approx(0.24)
    with pytest.raises(ValueError):
        sc.printed_thickness(0.1, 0)


def test_area_and_linear_scale():
    assert sc.area_scale(0.12, 0.2) == pytest.approx(0.6)
    assert sc.linear_scale(0.12, 0.2) == pytest.approx(math.sqrt(0.6))
    # equal volume: scaled area x thickness == original area x reference
    a = 1.5
    assert a * sc.linear_scale(0.12, 0.2) ** 2 * 0.2 == pytest.approx(a * 0.12)


def test_min_opening_and_area_ratio():
    assert sc.min_opening(0.4) == pytest.approx(0.8)
    assert sc.area_ratio(1.0, 4.0, 0.12) == pytest.approx(1.0 / 0.48)
    # 0.25 x 1.25 mm QFN-like aperture on a 0.2 mm printed stencil
    assert sc.area_ratio(0.3125, 3.0, 0.2) == pytest.approx(0.5208, abs=1e-4)
    assert sc.area_ratio(1.0, 0.0, 0.1) == 0.0


def test_clamp_linear_scale():
    assert sc.clamp_linear_scale(0.7746, 1.0, 0.8) == (pytest.approx(0.8), True)
    assert sc.clamp_linear_scale(0.7746, 2.0, 0.8) == (pytest.approx(0.7746), False)
    # already narrower than the minimum: not shrunk at all
    assert sc.clamp_linear_scale(0.7746, 0.5, 0.8) == (1.0, True)
    assert sc.clamp_linear_scale(1.1, 0.5, 0.8) == (1.1, False)
    assert sc.max_inset(1.0, 0.8) == pytest.approx(0.1)
    assert sc.max_inset(0.5, 0.8) == 0.0
    # a pad exactly at the min opening is not inset, whatever the float noise
    assert sc.max_inset(0.8 + 1e-14, 0.8) == 0.0
    assert sc.max_inset(0.1 + 0.7, 0.8) == 0.0  # 0.7999999999999999


def rect_area(w, h):
    return lambda d: max(w - 2 * d, 0.0) * max(h - 2 * d, 0.0)


def test_solve_inset_shrink_rectangle():
    d, a, ok = sc.solve_inset(rect_area(2.0, 1.0), 1.2, 0.0, 0.5)
    assert ok
    assert d == pytest.approx((6 - math.sqrt(36 - 12.8)) / 8, rel=1e-3)
    assert a == pytest.approx(1.2, rel=1e-4)


def test_solve_inset_grow_rectangle():
    d, a, ok = sc.solve_inset(rect_area(2.0, 1.0), 3.0, -1.0, 0.0)
    assert ok and d == pytest.approx(-(-6 + math.sqrt(52)) / 8, rel=1e-3)


def test_solve_inset_unreachable_target_returns_bound():
    d, a, ok = sc.solve_inset(rect_area(2.0, 1.0), 0.5, 0.0, 0.1)
    assert not ok and d == 0.1 and a == pytest.approx(1.8 * 0.8)


def test_solve_inset_counts_calls():
    calls = []

    def f(d):
        calls.append(d)
        return rect_area(3.0, 1.0)(d)

    target = 3.0 * 0.6
    guess = sc.inset_guess(3.0, 8.0, target, corner=4.0)  # exact model for a rectangle
    d, a, ok = sc.solve_inset(f, target, 0.0, 0.5, guess=guess)
    assert ok and len(calls) <= 4


def test_inset_guess_exact_for_circle():
    r = 1.0
    d = sc.inset_guess(math.pi * r * r, 2 * math.pi * r, math.pi * 0.25)
    assert d == pytest.approx(0.5)
    g = sc.inset_guess(math.pi, 2 * math.pi, math.pi * 4)
    assert g == pytest.approx(-1.0)


def test_check_aperture_warnings():
    s = sc.ScalingSettings(printed=True, thickness=0.2)
    pieces = [sc.ApertureMetrics(area=0.3125, perimeter=3.0, min_width=0.25)]
    ar, width, warns = sc.check_aperture(pieces, s)
    assert ar == pytest.approx(0.5208, abs=1e-4) and width == 0.25
    assert len(warns) == 2
    metal = sc.ScalingSettings(printed=False, thickness=0.12)
    ar, width, warns = sc.check_aperture(pieces, metal)
    assert warns == []  # AR 0.87 and no nozzle limit for metal
    assert metal.target_area_scale == 1.0 and not metal.scaling_active
    assert s.target_area_scale == pytest.approx(0.6)


def test_volume_pct():
    assert sc.volume_pct(1.0, 0.6, 0.2, 0.12) == pytest.approx(100.0)
    assert sc.volume_pct(1.0, 1.0, 0.2, 0.12) == pytest.approx(166.67, rel=1e-3)


def test_report_roundtrip_and_summary():
    rows = [
        sc.ReportRow("U1#1", "U1", 1, 2, 0.5, 0.3, 100, 0.5, 0.25, "x0.775", "", ["area ratio 0.50 < 0.66 (IPC-7525)"]),
        sc.ReportRow("R1#1", "R1", 3, 4, 1.0, 0.6, 100, 1.2, 0.9, "x0.775", "-0.05", []),
    ]
    lines = sc.report_lines(rows)
    assert lines[0].split("\t") == list(sc.REPORT_COLUMNS)
    parsed = sc.parse_report_lines(lines)
    assert parsed[0]["pad"] == "U1#1" and parsed[1]["override"] == "-0.05"
    assert parsed[0]["warnings"].startswith("area ratio")
    summary = sc.summarize(rows, sc.ScalingSettings())
    assert summary == ["1 pad(s) below the IPC-7525 area ratio 0.66"]


def test_xy_compensation_only_for_printed_stencils():
    printed = sc.ScalingSettings(printed=True, xy_compensation=0.05)
    metal = sc.ScalingSettings(printed=False, xy_compensation=0.05)
    assert printed.compensation == pytest.approx(0.05)
    assert metal.compensation == 0.0
    assert sc.ScalingSettings().compensation == 0.0
    assert sc.DEFAULT_XY_COMPENSATION == pytest.approx(0.05)


def test_report_keeps_designed_metrics_and_adds_model_area():
    # 1.0 x 0.5 mm designed opening, modelled 0.05 mm larger per side
    c = 0.05
    model = (1.0 + 2 * c) * (0.5 + 2 * c) - (4 - math.pi) * c * c  # arc-joined offset
    row = sc.ReportRow("R1#1", "R1", 0, 0, 0.8, 0.5, 125, 0.833, 0.5, "x0.775", "", [], model)
    assert sc.REPORT_COLUMNS[-1] == "model_mm2" and sc.REPORT_COLUMNS[-2] == "warnings"
    parsed = sc.parse_report_lines(sc.report_lines([row]))[0]
    assert parsed["final_mm2"] == "0.5000" and parsed["min_width"] == "0.500"
    assert float(parsed["model_mm2"]) == pytest.approx(model, abs=1e-4)
    # no compensation: the modelled area is the final area
    plain = sc.parse_report_lines(sc.report_lines([sc.ReportRow("R2#1", final_area=0.25)]))[0]
    assert plain["model_mm2"] == "0.2500"
