# SPDX-License-Identifier: LGPL-2.1-or-later
import os

import pytest
from conftest import FIXTURE_DIR

from freecad.stencil_workbench.core import layers


def test_detect_fixture_directory():
    ls = layers.detect_layers(FIXTURE_DIR)
    names = {role: os.path.basename(p) for role, p in ls.files.items()}
    assert names == {
        "paste_top": "flarm-bridge-F_Paste.gtp",
        "paste_bottom": "flarm-bridge-B_Paste.gbp",
        "outline": "flarm-bridge-Edge_Cuts.gm1",
        "copper_top": "flarm-bridge-F_Cu.gtl",
        "copper_bottom": "flarm-bridge-B_Cu.gbl",
        "silk_top": "flarm-bridge-F_Silkscreen.gto",
        "silk_bottom": "flarm-bridge-B_Silkscreen.gbo",
        "mask_top": "flarm-bridge-F_Mask.gts",
        "mask_bottom": "flarm-bridge-B_Mask.gbs",
        "drill_pth": "flarm-bridge-PTH.drl",
        "drill_npth": "flarm-bridge-NPTH.drl",
    }
    assert ls.how["paste_top"] == "gbrjob"
    assert ls.how["drill_pth"] == "x2"  # drills are not listed in the job file
    assert ls.board_thickness == pytest.approx(1.6)
    assert ls.project == "flarm-bridge"
    assert ls.warnings == []
    assert ls.drill_files() == [(ls.files["drill_pth"], True), (ls.files["drill_npth"], False)]


def test_detect_from_job_file_path():
    ls = layers.detect_layers(os.path.join(FIXTURE_DIR, "flarm-bridge-job.gbrjob"))
    assert os.path.basename(ls.files["outline"]) == "flarm-bridge-Edge_Cuts.gm1"


def test_detect_by_kicad_filenames_without_job_or_x2(tmp_path):
    for name in (
        "brd-F_Paste.gbr",
        "brd-B_Paste.gbr",
        "brd-Edge_Cuts.gbr",
        "brd-F_Cu.gbr",
        "brd-F_SilkS.gbr",
        "brd-PTH.drl",
        "brd-NPTH.drl",
        "brd-drill-report.txt",
        "brd-PTH-drl_map.svg",
    ):
        (tmp_path / name).write_text("G04 no attributes*\n")
    ls = layers.detect_layers(str(tmp_path))
    names = {role: os.path.basename(p) for role, p in ls.files.items()}
    assert names == {
        "paste_top": "brd-F_Paste.gbr",
        "paste_bottom": "brd-B_Paste.gbr",
        "outline": "brd-Edge_Cuts.gbr",
        "copper_top": "brd-F_Cu.gbr",
        "silk_top": "brd-F_SilkS.gbr",
        "drill_pth": "brd-PTH.drl",
        "drill_npth": "brd-NPTH.drl",
    }
    assert set(ls.how.values()) == {"filename"}
    assert ls.board_thickness is None
    assert ls.project == "brd"


def test_detect_by_protel_extensions(tmp_path):
    for name in ("board.gtp", "board.gbp", "board.gko", "board.gtl", "board.gbo", "board.drl"):
        (tmp_path / name).write_text("")
    ls = layers.detect_layers(str(tmp_path))
    assert {r: os.path.basename(p) for r, p in ls.files.items()} == {
        "paste_top": "board.gtp",
        "paste_bottom": "board.gbp",
        "outline": "board.gko",
        "copper_top": "board.gtl",
        "silk_bottom": "board.gbo",
        "drill": "board.drl",
    }


def test_x2_attribute_beats_filename(tmp_path):
    (tmp_path / "weird-name.gbr").write_text("%TF.FileFunction,Paste,Bot*%\n")
    ls = layers.detect_layers(str(tmp_path))
    assert ls.how["paste_bottom"] == "x2"


@pytest.mark.parametrize(
    "ff,role",
    [
        ("Paste,Top", "paste_top"),
        ("SolderPaste,Bot", "paste_bottom"),
        ("Profile,NP", "outline"),
        ("Copper,L1,Top", "copper_top"),
        ("Copper,L4,Bot", "copper_bottom"),
        ("Copper,L2,Inr", None),
        ("Legend,Top", "silk_top"),
        ("Soldermask,Bot", "mask_bottom"),
        ("Plated,1,2,PTH", "drill_pth"),
        ("NonPlated,1,2,NPTH", "drill_npth"),
        ("MixedPlating,1,2", "drill"),
        ("Other,Comment", None),
    ],
)
def test_role_from_file_function(ff, role):
    assert layers.role_from_file_function(ff) == role
