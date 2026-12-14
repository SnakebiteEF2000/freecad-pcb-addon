# SPDX-License-Identifier: LGPL-2.1-or-later
"""Slice exported Bambu Studio projects with the Bambu Studio command line
and check the result (plain Python, no FreeCAD, not part of pytest):

    python3 tests/bambu_slice_check.py $STENCIL_SMOKE_OUT/bambu_manifest.json
    python3 tests/bambu_slice_check.py stencil.3mf --layer-height 0.1 --layers 2 [--raft 3 --first-layer 0.2]

The manifest is written by tests/fc_smoke.py. For each project it checks that
the slicer succeeds, the layer count (raft + stencil layers), that every
stencil layer is printed at the layer height, the first layer height, top
ironing, that each stencil override reached the gcode settings, the build
plate and its bed temperature, and that the part sits centred on the bed at
z = 0.

Bambu Studio runs with a scratch --datadir, so its own settings and presets
are not touched. Set BAMBU_STUDIO to the executable if it is not in the
default place. Exit code: 0 all passed, 1 a check failed, 2 Bambu Studio not
found.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from freecad.stencil_workbench.core import bambu as bb  # noqa: E402

DEFAULT_BINARIES = (
    "/Applications/BambuStudio.app/Contents/MacOS/BambuStudio",
    "bambu-studio",
    "BambuStudio",
)


def find_binary():
    env = os.environ.get("BAMBU_STUDIO")
    for cand in ([env] if env else []) + list(DEFAULT_BINARIES):
        path = cand if os.path.isabs(cand) else shutil.which(cand)
        if path and os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    return None


def slice_project(binary, project, outdir, datadir):
    os.makedirs(outdir, exist_ok=True)
    cmd = [binary, "--datadir", datadir, "--debug", "2", "--slice", "0", "--outputdir", outdir, project]
    with open(os.path.join(outdir, "cli.log"), "w") as log:
        code = subprocess.call(cmd, stdout=log, stderr=subprocess.STDOUT, timeout=900)
    result = {}
    path = os.path.join(outdir, "result.json")
    if os.path.isfile(path):
        with open(path) as fh:
            result = json.load(fh)
    return code, result


def check_plate(text, project):
    """The gcode heats the bed to the project's temperature for its build plate."""
    with zipfile.ZipFile(project) as zf:
        cfg = json.loads(zf.read("Metadata/project_settings.config"))
    plate = cfg.get("curr_bed_type")
    key = bb.PLATES.get(plate)
    if key is None:
        return ["unknown build plate %r in the project" % plate]
    want = cfg[key][0] if isinstance(cfg[key], list) else cfg[key]
    used = bb.gcode_config(text).get("curr_bed_type")
    heat = re.search(r"^M190 S(\d+)", text, re.M)
    problems = []
    if used != plate:
        problems.append("gcode build plate %r, project %r" % (used, plate))
    if heat is None or heat.group(1) != want:
        problems.append("bed heated to %s, expected %s for the %s" % (heat and heat.group(1), want, plate))
    return problems


def check_entry(binary, entry, workdir, datadir):
    project = entry["path"]
    outdir = os.path.join(workdir, os.path.splitext(os.path.basename(project))[0])
    code, result = slice_project(binary, project, outdir, datadir)
    problems = []
    if code != 0 or result.get("return_code") != 0:
        problems.append("slicer exit %s, %s" % (code, result.get("error_string")))
        return problems, outdir, None
    gcode_path = os.path.join(outdir, "plate_1.gcode")
    with open(gcode_path) as fh:
        text = fh.read()
    problems += bb.check_slice(
        text,
        entry["layer_height"],
        entry["object_layers"],
        raft_layers=entry.get("raft_layers", 0),
        first_layer_height=entry.get("first_layer_height"),
        ironing=entry.get("ironing"),
        overrides=entry.get("overrides"),
    )
    problems += check_plate(text, project)
    plates = result.get("sliced_plates") or [{}]
    objects = plates[0].get("objects") or []
    if len(objects) != 1:
        problems.append("%d objects on the plate" % len(objects))
    else:
        box = objects[0]["bbox"]
        cx, cy = box["x"] + box["width"] / 2.0, box["y"] + box["depth"] / 2.0
        if abs(cx - 128) > 0.05 or abs(cy - 128) > 0.05 or abs(box["z"]) > 1e-3:
            problems.append("part at (%.2f, %.2f, %.3f), expected centred at (128, 128, 0)" % (cx, cy, box["z"]))
        size = entry.get("size")
        if size and (abs(box["width"] - size[0]) > 0.05 or abs(box["depth"] - size[1]) > 0.05):
            problems.append("part %.2f x %.2f mm, exported %.2f x %.2f" % (box["width"], box["depth"], size[0], size[1]))
    layers = bb.gcode_layers(text)
    summary = "%d layers, z %s, first object layer %s" % (
        len(layers),
        " ".join(bb.num(la.z) for la in layers[:6]) + (" ..." if len(layers) > 6 else ""),
        next(("z %s height %s" % (bb.num(la.z),
                                  bb.num(max(h for f, h in la.features.items() if f in bb.FULL_HEIGHT_FEATURES)))
              for la in layers if bb.FULL_HEIGHT_FEATURES & set(la.features)), "none"),
    )
    return problems, outdir, summary


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("input", help="bambu_manifest.json from fc_smoke.py, or a .3mf project")
    ap.add_argument("--layer-height", type=float, help="stencil layer height (for a .3mf)")
    ap.add_argument("--layers", type=int, help="stencil layer count (for a .3mf)")
    ap.add_argument("--raft", type=int, default=0, help="raft layers (for a .3mf)")
    ap.add_argument("--first-layer", type=float, help="first layer height (for a .3mf)")
    ap.add_argument("--workdir", help="where to slice (default: a new temporary directory)")
    args = ap.parse_args(argv)

    binary = find_binary()
    if binary is None:
        print("SKIPPED: Bambu Studio not found (set BAMBU_STUDIO)")
        return 2
    if args.input.endswith(".json"):
        with open(args.input) as fh:
            entries = json.load(fh)
        base = os.path.dirname(os.path.abspath(args.input))
        for entry in entries:  # relative paths are relative to the manifest
            entry["path"] = os.path.join(base, entry["path"])
    else:
        if args.layer_height is None or args.layers is None:
            ap.error("--layer-height and --layers are needed for a .3mf")
        entries = [{"path": os.path.abspath(args.input), "layer_height": args.layer_height, "object_layers": args.layers,
                    "raft_layers": args.raft, "first_layer_height": args.first_layer}]
    workdir = args.workdir or tempfile.mkdtemp(prefix="bambu-slice-")
    datadir = os.path.join(workdir, "datadir")
    os.makedirs(datadir, exist_ok=True)
    print("Bambu Studio %s\nwork dir %s" % (binary, workdir))
    failed = 0
    for entry in entries:
        problems, outdir, summary = check_entry(binary, entry, workdir, datadir)
        name = os.path.basename(entry["path"])
        if problems:
            failed += 1
            print("[FAIL] %s (%s)" % (name, outdir))
            for p in problems:
                print("       %s" % p)
        else:
            print("[PASS] %s: %s" % (name, summary))
    print("BAMBU SLICE %s: %d of %d projects passed" % ("FAIL" if failed else "OK", len(entries) - failed, len(entries)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
