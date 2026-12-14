# SPDX-License-Identifier: LGPL-2.1-or-later
import xml.etree.ElementTree as ET

import pytest

from freecad.stencil_workbench.core import geometry as g
from freecad.stencil_workbench.core import writers

SQUARE = [(0.0, 0.0), (10.0, 0.0), (10.0, 5.0), (0.0, 5.0)]
HOLE = g.circle_ring(2.0, 2.0, 0.5)
PAD = [(4.0, 1.0), (6.0, 1.0), (6.0, 2.0), (4.0, 2.0)]
LAYERS = {"OUTLINE": [SQUARE], "APERTURES": [PAD], "HOLES": [HOLE], "LABEL": []}


def test_svg_is_valid_and_has_layers():
    text = writers.svg(LAYERS, margin=1.0, title="t & <x>")
    root = ET.fromstring(text)
    ns = "{http://www.w3.org/2000/svg}"
    assert root.tag == ns + "svg"
    assert root.get("width") == "12mm" and root.get("height") == "7mm" and root.get("viewBox") == "0 0 12 7"
    groups = {grp.get("id"): grp for grp in root.iter(ns + "g")}
    assert set(groups) == {"OUTLINE", "APERTURES", "HOLES"}  # empty LABEL skipped
    assert len(list(groups["APERTURES"].iter(ns + "path"))) == 1
    d = next(groups["OUTLINE"].iter(ns + "path")).get("d")
    # Y is flipped into SVG coordinates: (0, 0) -> (1, 6), (10, 5) -> (11, 1)
    assert d.startswith("M 1,6 L 11,6 L 11,1 L 1,1 Z")


def test_dxf_r12_structure_and_roundtrip():
    text = writers.dxf_r12(LAYERS)
    lines = [ln.strip() for ln in text.splitlines()]
    assert lines[:4] == ["0", "SECTION", "2", "HEADER"]
    assert "AC1009" in lines and lines[-2:] == ["0", "EOF"]
    # group codes and values alternate
    assert all(lines[i].lstrip("-").isdigit() for i in range(0, len(lines), 2))
    assert lines.count("POLYLINE") == 3 and lines.count("SEQEND") == 3
    back = writers.read_dxf_polylines(text)
    assert set(back) == {"OUTLINE", "APERTURES", "HOLES"}
    assert back["OUTLINE"][0] == SQUARE
    assert g.ring_area(back["HOLES"][0]) == pytest.approx(g.ring_area(HOLE), rel=1e-4)
    # layer table lists the used layers with colours
    idx = lines.index("LAYER", lines.index("TABLES"))
    assert lines[idx + 2] == "3"  # 70: number of layers


def test_empty_layers():
    assert "<g" not in writers.svg({"OUTLINE": []})
    text = writers.dxf_r12({})
    assert "POLYLINE" not in text and "EOF" in text
