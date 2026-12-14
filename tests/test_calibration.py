# SPDX-License-Identifier: LGPL-2.1-or-later
import pytest

from freecad.stencil_workbench.core import calibration as cal


def test_nominal_widths_default_range():
    widths = cal.nominal_widths()
    assert widths == [0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.2]
    assert cal.nominal_widths(0.3, 0.5, 0.05) == [0.3, 0.35, 0.4, 0.45, 0.5]
    with pytest.raises(ValueError):
        cal.nominal_widths(0.5, 0.3, 0.1)


def test_labels_in_tenths_or_hundredths():
    assert cal.label_unit([0.3, 0.4, 1.2]) == 0.1
    assert cal.label_unit([0.3, 0.35]) == 0.01
    assert cal.width_label(0.3, 0.1) == "3" and cal.width_label(1.2, 0.1) == "12"
    assert cal.width_label(0.35, 0.01) == "35"


def test_layout_rows_columns_and_plate():
    widths = cal.nominal_widths()
    lay = cal.layout(widths, slot_length=5.0, label_size=3.5, gap=1.5, margin=3.0, title="XY")
    assert len(lay.features) == 3 * len(widths)
    xmin, ymin, xmax, ymax = lay.plate
    assert (xmin, ymin) == (0.0, 0.0)
    by_kind = {k: [f for f in lay.features if f.kind == k] for k in cal.KINDS}
    # rows: slots above squares above round holes; one column per width, left to right
    ys = {k: {round(f.y, 6) for f in fs} for k, fs in by_kind.items()}
    assert all(len(v) == 1 for v in ys.values())
    assert min(ys["slot"]) > min(ys["square"]) > min(ys["round"])
    xs = [f.x for f in by_kind["slot"]]
    assert xs == sorted(xs) and [f.nominal for f in by_kind["slot"]] == widths
    # every feature lies inside the plate with at least the margin
    for f in lay.features:
        assert f.x - f.w / 2 >= 3.0 - 1e-9 and f.x + f.w / 2 <= xmax - 3.0 + 1e-9
        assert f.y - f.h / 2 >= 3.0 - 1e-9 and f.y + f.h / 2 <= ymax - 3.0 + 1e-9
    slot = by_kind["slot"][0]
    assert (slot.w, slot.h) == (0.3, 5.0)
    rnd = by_kind["round"][-1]
    assert (rnd.w, rnd.h) == (1.2, 1.2)
    # neighbouring openings keep at least the gap between them
    assert xs[1] - xs[0] - widths[-1] >= 1.5 - 1e-9
    # a width label per column, centred above it, and the title last
    assert [t.text for t in lay.texts] == [cal.width_label(w, 0.1) for w in widths] + ["XY"]
    assert all(abs(t.x - x) < 1e-9 for t, x in zip(lay.texts, xs, strict=False))
    assert lay.texts[0].y > slot.y + slot.h / 2


def test_layout_needs_widths():
    with pytest.raises(ValueError):
        cal.layout([])


def test_parse_measurements():
    pairs, errors = cal.parse_measurements(["0.6=0.48", " slot 0.8 = 0.71mm", "", "# note", "0.3=0", "x=1", "0.5"])
    assert pairs == [(0.6, 0.48), (0.8, 0.71)]
    assert len(errors) == 3


def test_suggest_compensation():
    # the printer closes each side by 0.05: 0.6 -> 0.5, 0.8 -> 0.7
    assert cal.suggest_compensation([(0.6, 0.5), (0.8, 0.7)]) == pytest.approx(0.05)
    # a check print modelled with +0.05 (0.6 -> 0.7): 0.56 means the printer closes 0.07 per side,
    # 0.66 means only 0.02
    assert cal.suggest_compensation([(0.6, 0.56)], applied=0.05) == pytest.approx(0.07)
    assert cal.suggest_compensation([(0.6, 0.66)], applied=0.05) == pytest.approx(0.02)
    assert cal.suggest_compensation([]) is None
