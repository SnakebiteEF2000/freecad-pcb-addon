# SPDX-License-Identifier: LGPL-2.1-or-later
import json
import os
import xml.etree.ElementTree as ET
import zipfile

import pytest
from conftest import REPO_ROOT

from freecad.stencil_workbench.core import bambu as bb

FIXTURE = os.path.join(REPO_ROOT, "tests", "fixtures", "bambu-profiles")
NS = {"m": bb.NS_CORE, "p": bb.NS_PROD}
P1S, P1P = "Bambu Lab P1S 0.4 nozzle", "Bambu Lab P1P 0.4 nozzle"


@pytest.fixture()
def profiles():
    return bb.find_profiles(FIXTURE)


def box(w=40.0, h=30.0, t=0.2, x0=100.0, y0=-120.0, z0=0.0):
    v = [(x0 + x, y0 + y, z0 + z) for z in (0.0, t) for x, y in ((0, 0), (w, 0), (w, h), (0, h))]
    f = [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6),
         (3, 0, 4), (3, 4, 7)]
    return v, f


# ---------------------------------------------------------------- profiles


def test_find_profiles_explicit_root_or_vendor_folder(tmp_path):
    assert bb.find_profiles(FIXTURE).version == "01.02.03.04"
    assert bb.find_profiles(os.path.join(FIXTURE, "BBL")).root == FIXTURE
    with pytest.raises(bb.ProfileError):
        bb.find_profiles(str(tmp_path))


def test_resolve_inherits_then_include_then_own(profiles):
    m = profiles.resolve("machine", P1S)
    assert m["machine_start_gcode"] == "START P1"  # include overrides the parent
    assert m["printable_area"][1] == "256x0"  # own key overrides the parent
    assert m["nozzle_diameter"] == ["0.4"]  # inherited
    assert not {"name", "inherits", "include", "setting_id", "instantiation", "from", "type"} & set(m)
    assert profiles.resolve("machine", P1P)["machine_start_gcode"] == "START P1"  # include given as a string
    f = profiles.resolve("filament", "Bambu PETG Basic @BBL X1C")
    assert f["filament_extruder_variant"] == ["Direct Drive Standard", "Direct Drive High Flow"]
    assert f["nozzle_temperature"] == ["255", "255"] and f["filament_type"] == ["PETG"]
    assert "filament_id" not in f and profiles.lookup("filament", "Bambu PETG Basic @BBL X1C", "filament_id") == "GFG00"
    p = profiles.resolve("process", "0.20mm Standard @BBL X1C")
    assert "description" not in p and p["outer_wall_speed"] == ["200", "350"]


def test_find_filament_by_printer(profiles):
    assert profiles.find_filament("Bambu PETG Basic", P1P) == "Bambu PETG Basic @BBL X1C"
    assert profiles.find_filament("Generic PETG", P1S) == "Generic PETG"
    assert profiles.find_filament("Generic PETG HF", P1P) == "Generic PETG HF @BBL P1P"
    with pytest.raises(bb.ProfileError, match="Generic PETG"):
        profiles.find_filament("Generic PETG", P1P)  # 'Generic PETG HF ...' is another filament


# ---------------------------------------------------------------- config


def test_project_config_stencil_profile(profiles):
    opts = bb.BambuOptions(printer="P1S", filament="Bambu PETG Basic", layer_height=0.1, layer_count=2)
    cfg, info = bb.project_config(profiles, opts)
    assert (cfg["printer_settings_id"], cfg["print_settings_id"], cfg["filament_settings_id"]) == (
        P1S, "0.20mm Standard @BBL X1C", ["Bambu PETG Basic @BBL X1C"])
    assert cfg["filament_ids"] == ["GFG00"] and cfg["version"] == "01.02.03.04" and cfg["from"] == "project"
    assert cfg["layer_height"] == "0.1" and cfg["initial_layer_print_height"] == "0.1"
    assert cfg["sparse_infill_density"] == "100%" and cfg["wall_generator"] == "arachne"
    assert cfg["xy_hole_compensation"] == "0" and cfg["elefant_foot_compensation"] == "0"
    assert cfg["enable_support"] == "0" and cfg["raft_layers"] == "0" and cfg["brim_type"] == "no_brim"
    assert cfg["ironing_type"] == "top" and cfg["seam_position"] == "back"
    assert cfg["outer_wall_speed"] == ["60", "60"]  # per extruder variant, like the preset
    assert cfg["machine_start_gcode"] == "START P1" and cfg["printable_area"][2] == "256x256"
    assert cfg["filament_self_index"] == ["1", "1"]  # one per filament variant
    assert cfg["curr_bed_type"] == "Textured PEI Plate"
    assert cfg["print_compatible_printers"] == [P1S]
    # every override is listed in the process slot of different_settings_to_system
    diff = cfg["different_settings_to_system"]
    assert len(diff) == 3 and diff[1:] == ["", ""]
    assert set(diff[0].split(";")) == set(info["overrides"]) >= {"layer_height", "ironing_type", "raft_layers"}
    assert "raft_contact_distance" not in cfg  # raft settings only with a raft


def test_project_config_raft_and_options(profiles):
    opts = bb.BambuOptions(printer="P1P", filament="Bambu PETG Basic", layer_height=0.08, layer_count=3, raft=True,
                           raft_layers=2, raft_first_layer_height=0.25, raft_contact_distance=0.2, ironing=False,
                           brim=True, plate="High Temp Plate")
    cfg, info = bb.project_config(profiles, opts)
    assert info["machine"] == P1P and cfg["print_settings_id"] == "0.20mm Standard @BBL P1P"
    assert cfg["layer_height"] == "0.08" and cfg["initial_layer_print_height"] == "0.25"
    assert cfg["raft_layers"] == "2" and cfg["raft_contact_distance"] == "0.2"
    assert cfg["support_interface_spacing"] == "0" and cfg["ironing_type"] == "no ironing"
    assert cfg["brim_type"] == "outer_only" and cfg["brim_width"] == "3"
    assert cfg["curr_bed_type"] == "High Temp Plate"
    assert opts.first_layer_height == 0.25


def test_cool_plate_petg_is_refused(profiles):
    opts = bb.BambuOptions(plate="Cool Plate")
    with pytest.raises(bb.ProfileError, match="Cool Plate"):
        bb.project_config(profiles, opts)


@pytest.mark.parametrize("kwargs", [dict(printer="X1"), dict(plate="Glass"), dict(layer_count=0),
                                    dict(raft=True, raft_layers=0), dict(raft=True, raft_first_layer_height=1.0)])
def test_invalid_options(profiles, kwargs):
    with pytest.raises(bb.ProfileError):
        bb.project_config(profiles, bb.BambuOptions(**kwargs))


def test_num_formatting():
    assert [bb.num(v) for v in (0.1, 0.25, 3.0, 0, -0.0, 1e-7, 128.0000001)] == ["0.1", "0.25", "3", "0", "0", "0", "128"]


# ---------------------------------------------------------------- writer


def read_zip(path):
    with zipfile.ZipFile(path) as zf:
        return {n: zf.read(n).decode("utf-8") for n in zf.namelist()}


def test_write_project_structure(profiles, tmp_path):
    cfg, _ = bb.project_config(profiles, bb.BambuOptions())
    v, f = box()
    path = str(tmp_path / "stencil.3mf")
    size, warnings = bb.write_project(path, v, f, cfg, "Stencil <top> & co")
    assert size == pytest.approx((40.0, 30.0, 0.2)) and warnings == []
    files = read_zip(path)
    assert set(files) == {
        "[Content_Types].xml", "_rels/.rels", "3D/3dmodel.model", "3D/_rels/3dmodel.model.rels", bb.OBJECT_PATH,
        "Metadata/project_settings.config", "Metadata/model_settings.config", "Metadata/slice_info.config",
    }
    for name, text in files.items():
        if name != "Metadata/project_settings.config":
            ET.fromstring(text)  # every XML part parses
    assert json.loads(files["Metadata/project_settings.config"]) == cfg
    rels = ET.fromstring(files["_rels/.rels"])
    assert rels[0].get("Target") == "/3D/3dmodel.model"
    main = ET.fromstring(files["3D/3dmodel.model"])
    meta = {m.get("name"): m.text for m in main.findall("m:metadata", NS)}
    assert meta["Application"] == "BambuStudio-01.02.03.04" and meta["Title"] == "Stencil <top> & co"
    comp = main.find("m:resources/m:object/m:components/m:component", NS)
    assert comp.get("{%s}path" % bb.NS_PROD) == "/" + bb.OBJECT_PATH and comp.get("objectid") == "1"
    item = main.find("m:build/m:item", NS)
    assert item.get("objectid") == "2" and item.get("printable") == "1"
    assert [float(x) for x in item.get("transform").split()] == pytest.approx([1, 0, 0, 0, 1, 0, 0, 0, 1, 128, 128, 0.1])
    obj = ET.fromstring(files[bb.OBJECT_PATH])
    verts = [(float(e.get("x")), float(e.get("y")), float(e.get("z")))
             for e in obj.findall("m:resources/m:object/m:mesh/m:vertices/m:vertex", NS)]
    tris = obj.findall("m:resources/m:object/m:mesh/m:triangles/m:triangle", NS)
    assert len(verts) == 8 and len(tris) == 12
    # the mesh is stored about its bounding-box centre; the item puts it on the bed centre, flat at z = 0
    assert min(p[0] for p in verts) == pytest.approx(-20) and max(p[2] for p in verts) == pytest.approx(0.1)
    ms = ET.fromstring(files["Metadata/model_settings.config"])
    assert ms.find("object").get("id") == "2" and ms.find("object/part").get("subtype") == "normal_part"
    inst = {m.get("key"): m.get("value") for m in ms.findall("plate/model_instance/metadata")}
    assert inst["object_id"] == "2"
    si = ET.fromstring(files["Metadata/slice_info.config"])
    assert si.find("header/header_item[@key='X-BBL-Client-Version']").get("value") == "01.02.03.04"


def test_place_mesh_flip_is_a_rotation():
    v, _ = box(w=10, h=20, t=2.0, z0=-1.6)  # a part reaching below the plate
    flat, size = bb.place_mesh(v)
    flipped, size2 = bb.place_mesh(v, flip=True)
    assert size == size2 == pytest.approx((10, 20, 2.0))
    # (x, y, z) -> (x, -y, -z): the old top (z = 0.4) is now the lowest face
    top = [i for i, p in enumerate(v) if abs(p[2] - 0.4) < 1e-9]
    assert all(abs(flipped[i][2] + 1.0) < 1e-9 for i in top)
    assert all(abs(flipped[i][0] - flat[i][0]) < 1e-9 and abs(flipped[i][1] + flat[i][1]) < 1e-9 for i in range(8))


def test_bed_fit_warning(profiles):
    cfg, _ = bb.project_config(profiles, bb.BambuOptions())
    assert bb.printable_area(cfg) == (0.0, 0.0, 256.0, 256.0)
    assert bb.fit_warnings((300.0, 10.0, 0.2), bb.printable_area(cfg))
    assert not bb.fit_warnings((256.0, 256.0, 0.2), bb.printable_area(cfg))


# ---------------------------------------------------------------- gcode


def gcode(layers, ironing=True):
    """Synthetic Bambu-style gcode: layers = [(z, step, [(feature, height)])]."""
    out = ["; HEADER_BLOCK_START", "; total layer number: %d" % len(layers), "; HEADER_BLOCK_END",
           "; CONFIG_BLOCK_START", "; layer_height = 0.1", "; outer_wall_speed = 60", "; CONFIG_BLOCK_END",
           "; FEATURE: Custom", "G1 X1 Y1 E5"]
    for z, step, feats in layers:
        out += ["; CHANGE_LAYER", "; Z_HEIGHT: %g" % z, "; LAYER_HEIGHT: %g" % step, "G1 E.4 F1800"]
        for name, h in feats:
            if name:
                out += ["; FEATURE: %s" % name, "; LINE_WIDTH: 0.42"]
            if h != step:
                out.append("; LAYER_HEIGHT: %g" % h)
            out += ["G1 X10 Y10 E.5", "G1 X20 Y10 E-.2"]
    return "\n".join(out) + "\n"


PLAIN = [(0.1, 0.1, [("Outer wall", 0.1), ("Bottom surface", 0.1)]),
         (0.2, 0.1, [("Outer wall", 0.1), ("Top surface", 0.1), ("Ironing", 0.00375)])]  # ironing: flow height
RAFT = [(0.25, 0.25, [("Support", 0.25)]), (0.55, 0.3, [("Support interface", 0.3)]),
        (0.85, 0.3, [(None, 0.3)]),  # the interface continues without a new FEATURE comment
        (1.1, 0.25, [("Inner wall", 0.1), ("Bottom surface", 0.1)]),
        (1.2, 0.1, [("Outer wall", 0.1), ("Top surface", 0.1)])]


def test_gcode_layers_feature_heights():
    layers = bb.gcode_layers(gcode(RAFT))
    assert [la.z for la in layers] == [0.25, 0.55, 0.85, 1.1, 1.2]
    assert layers[2].features == {"Support interface": 0.3}
    assert layers[3].height == 0.25 and layers[3].features == {"Inner wall": 0.1, "Bottom surface": 0.1}
    assert bb.gcode_header_layers(gcode(RAFT)) == 5
    assert bb.gcode_config(gcode(RAFT)) == {"layer_height": "0.1", "outer_wall_speed": "60"}


def test_check_slice_accepts_intended_prints():
    assert bb.check_slice(gcode(PLAIN), 0.1, 2, 0, 0.1, ironing=True,
                          overrides={"layer_height": "0.1", "outer_wall_speed": ["60", "60"]}) == []
    assert bb.check_slice(gcode(RAFT), 0.1, 2, raft_layers=3, first_layer_height=0.25) == []


def test_check_slice_reports_mismatches():
    bad = [(0.2, 0.2, [("Outer wall", 0.2)]), (0.3, 0.1, [("Top surface", 0.1)])]
    problems = bb.check_slice(gcode(bad), 0.1, 2, 0, 0.1, ironing=True, overrides={"layer_height": "0.08"})
    text = "\n".join(problems)
    assert "first layer at z 0.200" in text and "heights {'Outer wall': 0.2}" in text
    assert "ironing False" in text and "config layer_height" in text
    assert bb.check_slice(gcode(RAFT), 0.1, 2, raft_layers=0)  # raft not expected


# ------------------------------------------------- installed Bambu Studio

try:
    INSTALLED = bb.find_profiles()
except bb.ProfileError:
    INSTALLED = None
# stencil override keys that the presets leave at Bambu Studio's built-in default
DEFAULT_ONLY_KEYS = {"brim_type", "raft_contact_distance"}


@pytest.mark.skipif(INSTALLED is None, reason="Bambu Studio profiles not installed")
@pytest.mark.parametrize("printer", sorted(bb.PRINTERS))
@pytest.mark.parametrize("filament", bb.FILAMENTS)
def test_installed_profiles(printer, filament):
    opts = bb.BambuOptions(printer=printer, filament=filament, raft=True, brim=True)
    cfg, info = bb.project_config(INSTALLED, opts)
    assert info["filament"].startswith(filament)
    assert INSTALLED.is_compatible("filament", info["filament"], info["machine"])
    process = INSTALLED.resolve("process", info["process"])
    unknown = set(info["overrides"]) - set(process) - DEFAULT_ONLY_KEYS
    assert not unknown, "override keys not in Bambu's process presets: %s" % sorted(unknown)
    assert len(cfg["filament_self_index"]) == len(cfg["filament_extruder_variant"])
    assert cfg["machine_start_gcode"] and cfg["printer_model"] == "Bambu Lab " + printer
    for key in ("textured_plate_temp", "hot_plate_temp", "eng_plate_temp"):
        assert all(t != "0" for t in cfg[key])
