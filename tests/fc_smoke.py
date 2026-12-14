# SPDX-License-Identifier: LGPL-2.1-or-later
"""Headless end-to-end check, run by FreeCAD (not pytest):

    STENCIL_SMOKE_OUT=/tmp/stencil-smoke \
        freecadcmd -M <repo> <repo>/tests/fc_smoke.py

Prints one line per check and 'SMOKE OK' / 'SMOKE FAIL'; the process exit
code is 0 on success and 1 on failure. Exports go to $STENCIL_SMOKE_OUT
(default: a new temporary directory).
"""

import os
import sys
import tempfile
import time
import traceback


def _repo_root():
    here = globals().get("__file__")
    if here:
        return os.path.dirname(os.path.dirname(os.path.abspath(here)))
    return os.environ.get("STENCIL_REPO", os.getcwd())


REPO = _repo_root()
FIXTURE = os.path.join(REPO, "tests", "fixtures", "flarm-bridge")
OUT = os.environ.get("STENCIL_SMOKE_OUT") or tempfile.mkdtemp(prefix="stencil-smoke-")

try:
    import freecad.stencil_workbench  # noqa: F401  (found via -M <repo>)
except ImportError:
    import freecad

    freecad.__path__.append(os.path.join(REPO, "freecad"))

import FreeCAD as App  # noqa: E402

from freecad.stencil_workbench.core import excellon, gerber, layers  # noqa: E402
from freecad.stencil_workbench.fcad import shapes, source, stencil  # noqa: E402

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond)))
    print("[%s] %s%s" % ("PASS" if cond else "FAIL", name, (" -- " + str(detail)) if detail else ""))
    return cond


def stage(title):
    print("\n== %s" % title)
    return time.time()


def geometry_stage():
    t = stage("layers and geometry")
    ls = layers.detect_layers(FIXTURE)
    check("layers detected", {"paste_top", "outline", "drill_pth", "drill_npth"} <= set(ls.files), sorted(ls.files))
    paste = gerber.parse_gerber_file(ls.files["paste_top"])
    pads = paste.pads()
    faces = [shapes.pad_shape(p) for p in pads]
    single = [f for f in faces if f is not None and len(f.Faces) == 1]
    check("116 pads -> 116 single faces", len(pads) == 116 and len(single) == 116, (len(pads), len(single)))
    d10 = faces[0].Area
    check("RoundRect D10 area", abs(d10 - 1.12655) < 0.005, "%.5f" % d10)
    outline = gerber.extract_outline(gerber.parse_gerber_file(ls.files["outline"]))
    board = shapes.outline_face(outline)
    check("board face valid", board is not None and board.isValid(), board and "%.4f mm2" % board.Area)
    check("board area", abs(board.Area - (46.6 * 48.55 - (4 - 3.14159265) * 1.0)) < 1e-3)
    drills = [excellon.parse_excellon_file(p, plated) for p, plated in ls.drill_files()]
    holes = shapes.drill_faces(drills)
    check("214 drill faces", len(holes) == 214, len(holes))
    for role in ("copper_top", "silk_top"):
        t1 = time.time()
        comp, skipped = shapes.layer_preview(gerber.parse_gerber_file(ls.files[role]))
        # KiCad subtracts the mask from silk with clear (LPC) flashes; previews skip them
        check("%s preview" % role, len(comp.Faces) > 0,
              "%d faces, %d clear features skipped, %.2fs" % (len(comp.Faces), skipped, time.time() - t1))
    print("   %.2fs" % (time.time() - t))


def document_stage():
    t = stage("document: PcbSource and previews")
    doc = App.newDocument("StencilSmoke")
    roles = ("copper_top", "silk_top", "paste_top", "paste_bottom")
    src, previews, ls = source.import_directory(doc, FIXTURE, roles)
    doc.recompute()
    check("PcbSource recomputed", src.isValid() and src.Shape.isValid(), src.getStatusString())
    check("board solid", len(src.Shape.Solids) == 1, "%d solids, %.1f mm3" % (len(src.Shape.Solids), src.Shape.Volume))
    check("pad/hole counts", (src.PadCountTop, src.PadCountBottom, src.HoleCount) == (116, 0, 214),
          (src.PadCountTop, src.PadCountBottom, src.HoleCount))
    check("thickness from job file", abs(src.BoardThickness.Value - 1.6) < 1e-9)
    check("no source warnings", list(src.Warnings) == [], list(src.Warnings))
    # paste_bottom is empty -> empty shape but valid object
    for p in previews:
        ok = p.isValid() and (len(p.Shape.Faces) > 0 or p.Role == "paste_bottom")
        check("preview %s" % p.Role, ok, "%d faces, z=%.2f" % (len(p.Shape.Faces), p.Shape.BoundBox.ZMin if p.Shape.Faces else 0))
    print("   %.2fs" % (time.time() - t))
    return doc


def solid_ok(obj):
    shp = obj.Shape
    return obj.isValid() and not shp.isNull() and shp.isValid() and len(shp.Solids) == 1


def describe(obj):
    shp = obj.Shape
    return "valid=%s solids=%d pads=%d apertures=%d openings=%d vol=%.1f warnings=%s" % (
        shp.isValid(), len(shp.Solids), obj.PadCount, obj.ApertureCount, obj.OpeningCount, shp.Volume,
        list(obj.Warnings))


def stencil_stage(doc):
    t = stage("stencil: plate, apertures, holes, label, overrides, windowpanes")
    src = stencil.find_sources(doc)[0]
    st = stencil.make_stencil(doc, src, "Top")
    doc.recompute()
    check("top stencil single valid solid", solid_ok(st), describe(st))
    check("116 apertures", st.PadCount == 116 and st.ApertureCount == 116, describe(st))
    # Overlapping apertures would merge into fewer openings; report the number.
    check("openings == apertures (no merged overlaps)", st.OpeningCount == 116, st.OpeningCount)
    top = [f for f in st.Shape.Faces if abs(f.BoundBox.ZMin - st.Thickness.Value) < 1e-6
           and abs(f.BoundBox.ZMax - st.Thickness.Value) < 1e-6]
    inner = sum(len(f.Wires) - 1 for f in top)
    engraved = [f for f in st.Shape.Faces if abs(f.BoundBox.ZMax - (st.Thickness.Value - st.LabelDepth.Value)) < 1e-6
                and abs(f.BoundBox.ZMin - f.BoundBox.ZMax) < 1e-9]
    check("label engraved", len(engraved) > 0, "%d engraved floor faces" % len(engraved))
    # each engraved letter floor is one more hole in the top face
    check("top face: 116 apertures + 4 mounting holes", inner - len(engraved) == 120,
          "%d holes in the top face, %d of them label" % (inner, len(engraved)))

    st.PadOverrides = ["U3#2=off", "R4=off", "C8#1=-0.05"]
    st.GlobalApertureOffset = -0.02
    doc.recompute()
    check("overrides: 3 pads disabled", solid_ok(st) and st.ApertureCount == 113, describe(st))
    st.PadOverrides = []
    st.GlobalApertureOffset = 0.0
    st.WindowpaneEnabled = True
    doc.recompute()
    # D1 pads (2.5 x 2.3 mm) and U3#2 (FreePoly, 6.7 mm^2) are >= 4 mm^2
    check("windowpanes split large pads", solid_ok(st) and st.ApertureCount > 116, describe(st))
    st.WindowpaneEnabled = False
    st.SizeMode = "Fixed"
    st.OuterSizeX = 120
    st.OuterSizeY = 100
    doc.recompute()
    bb = st.Shape.BoundBox
    check("fixed outer size", solid_ok(st) and abs(bb.XLength - 120) < 1e-6 and abs(bb.YLength - 100) < 1e-6,
          "%.2f x %.2f" % (bb.XLength, bb.YLength))
    st.SizeMode = "Border"
    doc.recompute()

    bot = stencil.make_stencil(doc, src, "Bottom", "StencilBottom")
    doc.recompute()
    check("bottom stencil (empty paste) builds", solid_ok(bot) and bot.ApertureCount == 0, describe(bot))
    check("bottom stencil warns about missing pads", any("no paste pads" in w for w in bot.Warnings))
    print("   %.2fs" % (time.time() - t))
    return st


def main():
    print("repo %s\nout  %s\nFreeCAD %s" % (REPO, OUT, ".".join(App.Version()[:3])))
    os.makedirs(OUT, exist_ok=True)
    try:
        geometry_stage()
        doc = document_stage()
        stencil_stage(doc)
    except Exception:
        traceback.print_exc()
        RESULTS.append(("exception", False))
    failed = [n for n, ok in RESULTS if not ok]
    print("\n%d checks, %d failed%s" % (len(RESULTS), len(failed), (": " + ", ".join(failed)) if failed else ""))
    print("SMOKE %s" % ("FAIL" if failed else "OK"))
    sys.stdout.flush()
    os._exit(1 if failed else 0)


main()
