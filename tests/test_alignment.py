# SPDX-License-Identifier: LGPL-2.1-or-later
import os

import pytest
from conftest import FIXTURE_DIR

from freecad.stencil_workbench.core import alignment as al
from freecad.stencil_workbench.core import excellon
from freecad.stencil_workbench.core.excellon import Hole


def test_peg_diameter():
    assert al.peg_diameter(3.2, 0.1) == pytest.approx(3.0)
    assert al.peg_diameter(0.4, 0.1) is None


def fixture_holes():
    files = [
        excellon.parse_excellon_file(os.path.join(FIXTURE_DIR, "flarm-bridge-PTH.drl"), True),
        excellon.parse_excellon_file(os.path.join(FIXTURE_DIR, "flarm-bridge-NPTH.drl"), False),
    ]
    return excellon.merged_holes(files)


def test_auto_pin_holes_prefers_farthest_npth():
    holes = fixture_holes()
    picked = al.auto_pin_holes(holes)
    assert len(picked) == 2
    assert all(holes[i].plated is False for i in picked)
    a, b = (holes[i] for i in picked)
    # H1 (103.9, -144.55) and the far J2 peg (142.72, -105.46) are the diagonal pair
    assert {(a.x, a.y), (b.x, b.y)} == {(103.9, -144.55), (142.72, -105.46)}


def test_auto_pin_holes_falls_back_to_plated():
    holes = [Hole(0, 0, 0.3, True, 1), Hole(10, 0, 1.0, True, 2), Hole(0, 5, 1.0, True, 2), Hole(30, 30, 1.2, True, 3)]
    assert al.auto_pin_holes(holes) == [2, 3]  # 39.05 mm apart, all plated
    assert al.auto_pin_holes([Hole(0, 0, 0.3, True, 1)]) == []


def test_validate_pin_holes():
    holes = fixture_holes()
    valid, errors = al.validate_pin_holes([209, 209, 500, -1], holes)
    assert valid == [209] and len(errors) == 2
    assert al.describe_hole(209, holes[209]) == "#209 NPTH 3.00 mm at (117.80, -143.40)"
