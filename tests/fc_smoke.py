# SPDX-License-Identifier: LGPL-2.1-or-later
"""Headless end-to-end check, run by FreeCAD (not pytest):

    STENCIL_SMOKE_OUT=/tmp/stencil-smoke \
        freecadcmd -M <repo> <repo>/tests/fc_smoke.py

Prints one line per check and 'SMOKE OK' / 'SMOKE FAIL'; the process exit
code is 0 on success and 1 on failure. Exports go to $STENCIL_SMOKE_OUT
(default: a new temporary directory).
"""

import os
import re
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

from freecad.stencil_workbench.core import bambu as bb  # noqa: E402
from freecad.stencil_workbench.core import excellon, gerber, layers  # noqa: E402
from freecad.stencil_workbench.core import writers  # noqa: E402
from freecad.stencil_workbench.fcad import bambu, calibration, export, jig, shapes, source, stencil  # noqa: E402

RESULTS = []
BOARD_CENTRE = (123.3, -124.125)  # centre of the fixture's Edge.Cuts bbox (100.0, -148.4)..(146.6, -99.85)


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

    # CenterOnOrigin (default on): the outline bbox centre is moved to the origin
    off = src.OriginOffset
    bb = src.Shape.BoundBox
    check("centred on import: OriginOffset = -board centre",
          src.CenterOnOrigin and near((off.x, off.y, off.z), (-BOARD_CENTRE[0], -BOARD_CENTRE[1], 0.0)), off)
    check("centred on import: board bbox centre at the origin, top at z = 0, bottom at -1.6",
          near((bb.Center.x, bb.Center.y), (0.0, 0.0)) and near((bb.ZMax, bb.ZMin), (0.0, -1.6)),
          "%s, z %.3f..%.3f" % (bb.Center, bb.ZMin, bb.ZMax))
    shown = [p for p in previews if p.Shape.Faces]
    before = {p.Name: bbox6(p) for p in shown}
    src.CenterOnOrigin = False
    doc.recompute()
    bb = src.Shape.BoundBox
    check("CenterOnOrigin off: Gerber coordinates, OriginOffset 0",
          near((bb.XMin, bb.Center.x, bb.Center.y, bb.ZMax), (100.0, BOARD_CENTRE[0], BOARD_CENTRE[1], 0.0))
          and src.OriginOffset.Length == 0 and src.isValid(), "%s, offset %s" % (bb.Center, src.OriginOffset))
    check("CenterOnOrigin off: previews follow",
          all(p.isValid() and shifted(before[p.Name], bbox6(p), BOARD_CENTRE) for p in shown), [p.Name for p in shown])
    print("   %.2fs" % (time.time() - t))
    return doc


def warning_kinds(text):
    return re.sub(r"\s*\([^)]*\)", "", text)


def near(a, b, tol=1e-4):
    return all(abs(x - y) < tol for x, y in zip(a, b))


def bbox6(obj):
    bb = obj.Shape.BoundBox
    return (bb.XMin, bb.YMin, bb.ZMin, bb.XMax, bb.YMax, bb.ZMax)


def shifted(before, after, d, tol=1e-4):
    """after == before moved by (dx, dy) in XY, same Z."""
    return near(after, (before[0] + d[0], before[1] + d[1], before[2], before[3] + d[0], before[4] + d[1], before[5]), tol)


def solid_ok(obj):
    shp = obj.Shape
    return obj.isValid() and not shp.isNull() and shp.isValid() and len(shp.Solids) == 1


def describe(obj):
    shp = obj.Shape
    return "valid=%s solids=%d pads=%d apertures=%d openings=%d vol=%.1f warnings=%s" % (
        shp.isValid(), len(shp.Solids), obj.PadCount, obj.ApertureCount, obj.OpeningCount, shp.Volume,
        list(obj.Warnings))


def report_rows(obj):
    lines = list(obj.Report)
    header = lines[0].split("\t")
    return {r["pad"]: r for r in (dict(zip(header, line.split("\t"))) for line in lines[1:])}


def scaling_stage(doc):
    t = stage("print scaling and report")
    src = stencil.find_sources(doc)[0]
    st = stencil.make_stencil(doc, src, "Top", "StencilScaling")
    doc.recompute()
    check("printed defaults: 0.1 x 2 = 0.2 mm, min opening 0.8",
          abs(st.Thickness.Value - 0.2) < 1e-9 and abs(st.MinOpening.Value - 0.8) < 1e-9 and st.ScalingMode == "Area",
          (st.Thickness.Value, st.MinOpening.Value))
    rows = report_rows(st)
    check("report has a row per pad", len(rows) == 116 and solid_ok(st), len(rows))
    d1 = rows["D1#1"]  # 2.5 x 2.3 mm pad: wide enough to scale fully
    ratio = float(d1["final_mm2"]) / float(d1["area_mm2"])
    check("Area mode: wide pad area x0.6 (0.12/0.2)", abs(ratio - 0.6) < 0.005 and d1["scale"] == "x0.775", d1)
    check("Area mode: equal paste volume", abs(float(d1["volume_pct"]) - 100) <= 1, d1["volume_pct"])
    narrow = rows["U1#1"]  # 0.5 mm wide QFN pad: below the 0.8 mm minimum, not shrunk
    check("narrow pad not shrunk, flagged", narrow["scale"] == "x1.000" and "min 0.80" in narrow["warnings"]
          and "clamped" in narrow["warnings"] and float(narrow["volume_pct"]) > 150, narrow)
    clamped = [r for r in rows.values() if "clamped" in r["warnings"]]
    print("   report: %d pads with warnings, %d clamped; summary: %s"
          % (sum(1 for r in rows.values() if r["warnings"]), len(clamped), list(st.Warnings)))

    st.ScalingMode = "UniformOffset"
    doc.recompute()
    rows = report_rows(st)
    d1 = rows["D1#1"]
    ratio = float(d1["final_mm2"]) / float(d1["area_mm2"])
    check("UniformOffset: wide pad area x0.6", solid_ok(st) and abs(ratio - 0.6) < 0.005 and d1["scale"].startswith("inset"),
          d1)
    st.StencilType = "Metal"
    doc.recompute()
    rows = report_rows(st)
    d1 = rows["D1#1"]
    check("Metal: thickness = reference 0.12, no scaling",
          solid_ok(st) and abs(st.Thickness.Value - 0.12) < 1e-9 and d1["scale"] == ""
          and abs(float(d1["final_mm2"]) - float(d1["area_mm2"])) < 1e-3, (st.Thickness.Value, d1))
    st.StencilType = "Printed"
    st.LayerHeight = 0.08
    st.LayerCount = 3
    doc.recompute()
    check("Printed again: 0.08 x 3", abs(st.Thickness.Value - 0.24) < 1e-9 and solid_ok(st), st.Thickness.Value)
    print("   %.2fs" % (time.time() - t))
    return st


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


def inside(shape, x, y, z):
    return shape.isInside(App.Vector(x, y, z), 1e-6, True)


def alignment_stage(doc):
    t = stage("alignment: pocket, rim, pins, jig")
    src = stencil.find_sources(doc)[0]
    st = stencil.make_stencil(doc, src, "Top", "StencilAlign")
    st.AlignmentMode = "Pocket"
    doc.recompute()
    shp = st.Shape
    cx, cy = 123.3, -124.125  # board centre
    check("pocket: single valid solid", solid_ok(st), describe(st))
    check("pocket: frame reaches z = -1.6", abs(shp.BoundBox.ZMin + 1.6) < 1e-6, shp.BoundBox.ZMin)
    check("pocket: recess empty, frame solid",
          not inside(shp, cx, cy, -0.8) and inside(shp, 100.0 - 0.1 - 2.0, cy, -0.8) and not inside(shp, 100.0 - 0.05, cy, -0.8))
    check("pocket: 116 apertures", st.ApertureCount == 116 and st.OpeningCount == 116, describe(st))

    st.AlignmentMode = "Rim"
    doc.recompute()
    shp = st.Shape
    rim_x = 100.0 - st.RimClearance.Value - st.RimWidth.Value / 2.0
    check("rim: single valid solid", solid_ok(st), describe(st))
    check("rim: wall at the board edge, open inside and outside",
          inside(shp, rim_x, cy, -0.6) and not inside(shp, 100.0 + 1.0, cy, -0.6) and not inside(shp, rim_x - 3.0, cy, -0.6)
          and abs(shp.BoundBox.ZMin + st.RimHeight.Value) < 1e-6)

    st.AlignmentMode = "None"
    st.AlignmentPins = True
    doc.recompute()
    holes = source.board_data(src).holes
    used = list(st.PinHolesUsed)
    check("pins: auto-selected two NPTH holes", solid_ok(st) and len(used) == 2 and all(holes[i].plated is False for i in used),
          [(i, holes[i].diameter, holes[i].x, holes[i].y) for i in used])
    h = holes[used[0]]
    check("pins: peg below the plate in the hole", inside(st.Shape, h.x, h.y, -0.8) and not inside(st.Shape, h.x + h.diameter / 2 - 0.05, h.y, -0.8))

    st.AlignmentMode = "Pocket"
    st.PinHoles = [210, 211]  # H1, H2 (3.2 mm NPTH)
    doc.recompute()
    check("pocket + selected pins combined", solid_ok(st) and list(st.PinHolesUsed) == [210, 211], describe(st))

    st.AlignmentMode = "None"
    jg = jig.make_jig(doc, st)
    doc.recompute()
    shp = jg.Shape
    check("jig: single valid solid", jg.isValid() and shp.isValid() and len(shp.Solids) == 1, list(jg.Warnings))
    check("jig: pocket flush with the board (1.6 deep), floor below",
          not inside(shp, cx, cy, -0.8) and inside(shp, cx, cy, -2.6) and abs(shp.BoundBox.ZMin + 3.6) < 1e-6)
    x, y, _ = (st.Shape.BoundBox.XMin + st.MountingHoleInset.Value, st.Shape.BoundBox.YMin + st.MountingHoleInset.Value, 0)
    check("jig: pins in the stencil mounting holes", inside(shp, x, y, 1.5) and abs(shp.BoundBox.ZMax - 3.0) < 1e-6)
    hx, hy = holes[210].x, holes[210].y
    check("jig: relief hole under the stencil peg", not inside(shp, hx, hy, -2.6))
    check("jig: no warnings", list(jg.Warnings) == [], list(jg.Warnings))

    bot = stencil.make_stencil(doc, src, "Bottom", "StencilAlignBottom")
    bot.AlignmentMode = "Rim"
    bot.AlignmentPins = True
    bot.PinHoles = [209]  # 3.0 mm NPTH at x 117.8: mirrored to 2 * 123.3 - 117.8 = 128.8
    doc.recompute()
    check("bottom: rim + mirrored peg", solid_ok(bot) and inside(bot.Shape, 128.8, -143.4, -0.8)
          and not inside(bot.Shape, 117.8, -143.4, -0.8), describe(bot))
    print("   %.2fs" % (time.time() - t))


def origin_stage(doc):
    """Flip CenterOnOrigin back on with every kind of object in the document:
    each must recompute valid and move by exactly the offset, with pad ids,
    overrides, pin holes and the report (apart from x/y) unchanged."""
    import Part

    t = stage("center on origin: flip with previews, stencils, pocket, rim, pins and jig")
    src = stencil.find_sources(doc)[0]
    st = doc.getObject("Stencil")
    st.PadOverrides = ["U3#2=off", "C8#1=-0.05"]
    align = doc.getObject("StencilAlign")  # None + pins 210/211 after the alignment stage; pocket + pins here
    align.AlignmentMode = "Pocket"
    doc.recompute()
    objs = [o for o in doc.Objects if getattr(o, "Type", "").startswith("Stencil") and hasattr(o, "Shape")]
    objs = [o for o in objs if not o.Shape.isNull() and o.Shape.Faces]
    stencils = [o for o in objs if o.Type == stencil.Stencil.TYPE]

    def snapshot(o):
        shp = o.Shape
        snap = {"bbox": bbox6(o), "solids": len(shp.Solids), "size": shp.Volume if shp.Solids else shp.Area}
        if o in stencils:
            snap.update(counts=(o.PadCount, o.ApertureCount, o.OpeningCount, len(o.Warnings)),
                        pins=list(o.PinHolesUsed), report=report_rows(o))
        return snap

    before = {o.Name: snapshot(o) for o in objs}
    check("off: override U3#2=off applied", st.ApertureCount == 115, describe(st))
    check("off: StencilAlign pocket + pins, StencilAlignBottom rim + peg",
          align.AlignmentMode == "Pocket" and list(align.PinHolesUsed) == [210, 211] and solid_ok(align)
          and doc.getObject("StencilAlignBottom").AlignmentMode == "Rim", describe(align))
    src.CenterOnOrigin = True
    doc.recompute()
    d = (src.OriginOffset.x, src.OriginOffset.y)
    check("on again: OriginOffset", near(d, (-BOARD_CENTRE[0], -BOARD_CENTRE[1]), 1e-9), d)
    for o in objs:
        b, a = before[o.Name], snapshot(o)
        ok = (o.isValid() and o.Shape.isValid() and a["solids"] == b["solids"]
              and abs(a["size"] - b["size"]) <= 1e-6 * max(b["size"], 1.0) and shifted(b["bbox"], a["bbox"], d))
        check("%s: valid, moved by the offset, same size" % o.Name, ok,
              "solids %d, size %.4f -> %.4f" % (a["solids"], b["size"], a["size"]))
    for o in stencils:
        b, a = before[o.Name], snapshot(o)
        same = a["counts"] == b["counts"] and a["pins"] == b["pins"] and list(a["report"]) == list(b["report"])
        diffs = []
        for pad, row in a["report"].items():
            old = b["report"][pad]
            if not near((float(row["x"]), float(row["y"])), (float(old["x"]) + d[0], float(old["y"]) + d[1]), 2e-3):
                diffs.append((pad, "x/y", old["x"], old["y"], row["x"], row["y"]))
            diffs.extend((pad, k, old[k], row[k]) for k in row if k not in ("x", "y", "warnings") and row[k] != old[k])
            # Warnings are compared without their (details): pads exactly as wide as the min opening
            # (0.8 mm) measure 0.8 +- 1e-14 depending on position, and UniformOffset then words the same
            # "not inset" result as "(not inset)" or "(inset 0.000 mm, ...)"; every number above must match.
            if warning_kinds(row["warnings"]) != warning_kinds(old["warnings"]):
                diffs.append((pad, "warnings", old["warnings"], row["warnings"]))
        check("%s: pad ids, counts, pins, overrides unchanged; report x/y shifted" % o.Name, same and not diffs,
              (b["counts"], a["counts"], a["pins"], diffs[:6]))
    bot = doc.getObject("StencilAlignBottom")
    check("bottom: mirrored peg moved with the board",
          inside(bot.Shape, 128.8 + d[0], -143.4 + d[1], -0.8) and not inside(bot.Shape, 128.8, -143.4, -0.8))
    holes = source.board_data(src).holes
    check("drill holes in model coordinates", near((holes[210].x, holes[210].y), (103.9 + d[0], -144.55 + d[1]), 1e-9))

    # exports are written in the same, centred coordinates
    dxf = export.export(st, "DXF", os.path.join(OUT, "StencilCentred.dxf"))
    with open(dxf) as fh:
        rings = writers.read_dxf_polylines(fh.read())

    def ring_centre(ring):
        xs, ys = [p[0] for p in ring], [p[1] for p in ring]
        return ((min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0)

    check("DXF: board and plate outline centred on the origin",
          near(ring_centre(rings["BOARD"][0]), (0.0, 0.0), 1e-3) and near(ring_centre(rings["OUTLINE"][0]), (0.0, 0.0), 1e-3),
          (ring_centre(rings["BOARD"][0]), ring_centre(rings["OUTLINE"][0])))
    step = export.export(st, "STEP", os.path.join(OUT, "StencilCentred.step"))
    bb = Part.read(step).BoundBox
    check("STEP: plate centred on the origin, z 0..thickness",
          near((bb.Center.x, bb.Center.y, bb.ZMin, bb.ZMax), (0.0, 0.0, 0.0, st.Thickness.Value), 1e-3), bb)
    st.PadOverrides = []
    align.AlignmentMode = "None"  # the state the export stage expects
    doc.recompute()

    # pre-feature documents: a restored PcbSource without the property stays in Gerber coordinates
    ls = layers.detect_layers(FIXTURE)
    ldoc = App.newDocument("LegacySource")
    legacy = source.make_pcb_source(ldoc, ls)
    for name in ("CenterOnOrigin", "OriginOffset"):
        legacy.removeProperty(name)
    legacy.Proxy.onDocumentRestored(legacy)
    # without an outline the extent of all other layers is centred (copper/silk/paste/drills, from the fixture)
    bare = source.make_pcb_source(ldoc, ls, name="NoOutline")
    bare.Outline = ""
    ldoc.recompute()
    bb = legacy.Shape.BoundBox
    check("restored pre-feature source: CenterOnOrigin off, Gerber coordinates",
          legacy.CenterOnOrigin is False and legacy.isValid() and near((bb.XMin, bb.Center.y), (100.0, BOARD_CENTRE[1])),
          (legacy.CenterOnOrigin, bb.XMin))
    off = bare.OriginOffset
    check("no outline: centre of all layer extents",
          bare.isValid() and near((off.x, off.y), ((-100.19 - 146.0995) / 2, (148.185 + 100.065) / 2), 1e-9), off)
    App.closeDocument(ldoc.Name)
    App.setActiveDocument(doc.Name)
    print("   %.2fs" % (time.time() - t))


def export_stage(doc):
    import xml.etree.ElementTree as ET

    import Mesh
    import Part

    def export_solids(obj, tag):
        for fmt in ("STEP", "STL", "3MF"):
            path = os.path.join(OUT, "%s%s" % (tag, export.EXTENSIONS[fmt]))
            export.export(obj, fmt, path)
            if fmt == "STEP":
                back = Part.read(path)
                ok = back.isValid() and len(back.Solids) == 1 and abs(back.Volume - obj.Shape.Volume) < 1e-3 * obj.Shape.Volume
                detail = "%d bytes, volume %.2f vs %.2f" % (os.path.getsize(path), back.Volume, obj.Shape.Volume)
            else:
                m = Mesh.Mesh(path)
                ok = m.CountFacets > 0 and m.isSolid() and not m.hasNonManifolds()
                detail = "%d bytes, %d facets, closed=%s" % (os.path.getsize(path), m.CountFacets, m.isSolid())
            check("%s %s" % (tag, fmt), ok, detail)

    t = stage("exports to %s" % OUT)
    export_solids(doc.getObject("Stencil"), "Stencil")
    export_solids(doc.getObject("StencilJig"), "StencilJig")
    align = doc.getObject("StencilAlign")  # alignment pins on; every mode in turn, then back to None for the jig
    for mode in ("None", "Pocket", "Rim"):
        align.AlignmentMode = mode
        doc.recompute()
        export_solids(align, "StencilAlign_%s_pins" % mode)
    align.AlignmentMode = "None"
    doc.recompute()
    st = doc.getObject("Stencil")
    dxf = export.export(st, "DXF", os.path.join(OUT, "Stencil.dxf"))
    with open(dxf) as fh:
        layers = writers.read_dxf_polylines(fh.read())
    counts = {k: len(v) for k, v in layers.items()}
    check("DXF layers: 1 outline, %d openings, 4 holes" % st.OpeningCount,
          counts.get("OUTLINE") == 1 and counts.get("APERTURES") == st.OpeningCount and counts.get("HOLES") == 4
          and counts.get("BOARD") == 1 and counts.get("LABEL", 0) > 0, counts)
    svg = export.export(st, "SVG", os.path.join(OUT, "Stencil.svg"))
    root = ET.parse(svg).getroot()
    ns = "{http://www.w3.org/2000/svg}"
    groups = {grp.get("id"): len(list(grp.iter(ns + "path"))) for grp in root.iter(ns + "g")}
    check("SVG layers match DXF", groups == counts, groups)
    try:
        import importDXF

        rdoc = App.newDocument("DxfRead")
        importDXF.insert(dxf, rdoc.Name)
        n = len(rdoc.Objects)
        App.closeDocument(rdoc.Name)
        check("FreeCAD importDXF reads the DXF", n >= sum(counts.values()) or n > 0, "%d objects" % n)
    except Exception as exc:  # importer availability differs between builds
        print("   (importDXF cross-check skipped: %s)" % exc)
    print("   %.2fs" % (time.time() - t))


def compensation_stage(doc):
    import math

    t = stage("XY compensation")
    src = stencil.find_sources(doc)[0]
    st = stencil.make_stencil(doc, src, "Top", "StencilComp")
    check("new stencils default to PrintXYCompensation 0.05", abs(st.PrintXYCompensation.Value - 0.05) < 1e-12)
    st.PrintXYCompensation = 0.0
    doc.recompute()
    base, vol0 = report_rows(st), st.Shape.Volume
    st.PrintXYCompensation = 0.05
    doc.recompute()
    rows, vol1 = report_rows(st), st.Shape.Volume
    check("compensated stencil: valid, 116 openings", solid_ok(st) and st.OpeningCount == 116, describe(st))
    designed = ("final_mm2", "volume_pct", "area_ratio", "min_width", "scale")
    same = [p for p in rows if any(rows[p][k] != base[p][k] for k in designed)]
    check("report: paste %, area ratio, width unchanged (designed opening)", not same, same[:5])
    grown = [p for p in rows if float(rows[p]["model_mm2"]) <= float(rows[p]["final_mm2"])]
    check("report: model_mm2 > final_mm2 for every pad", not grown, grown[:5])
    d1 = rows["D1#1"]
    final, ar = float(d1["final_mm2"]), float(d1["area_ratio"])
    perimeter = final / (ar * st.Thickness.Value)
    expected = final + perimeter * 0.05 + math.pi * 0.05 ** 2  # convex outline offset with arc joins
    check("D1#1 modelled area = final + P c + pi c^2", abs(float(d1["model_mm2"]) - expected) < 0.01 * expected,
          (d1["final_mm2"], d1["model_mm2"], "%.4f" % expected))
    removed = sum(float(r["model_mm2"]) - float(r["final_mm2"]) for r in rows.values()) * st.Thickness.Value
    check("plate volume shrinks by the extra opening area x thickness", abs((vol0 - vol1) - removed) < 0.01 * removed,
          "%.4f vs %.4f mm3" % (vol0 - vol1, removed))
    st.StencilType = "Metal"
    doc.recompute()
    rows = report_rows(st)
    check("metal stencil ignores the compensation", all(r["model_mm2"] == r["final_mm2"] for r in rows.values()))
    doc.removeObject(st.Name)
    doc.recompute()
    print("   %.2fs" % (time.time() - t))


def hole_widths(shape, z=0.0):
    """(x, y) extents of the openings in the face at height z, sorted."""
    faces = [f for f in shape.Faces if abs(f.BoundBox.ZMin - z) < 1e-6 and abs(f.BoundBox.ZMax - z) < 1e-6]
    out = []
    for f in faces:
        for w in f.Wires:
            if not w.isSame(f.OuterWire):
                out.append((round(w.BoundBox.XLength, 4), round(w.BoundBox.YLength, 4)))
    return sorted(out)


def calibration_stage(doc):
    t = stage("calibration plate")
    cal = calibration.make_calibration(doc)
    doc.recompute()
    shp = cal.Shape
    check("calibration: single valid solid, 0.2 mm, 30 openings",
          cal.isValid() and shp.isValid() and len(shp.Solids) == 1 and abs(cal.Thickness.Value - 0.2) < 1e-9
          and cal.FeatureCount == 30 and abs(shp.BoundBox.ZMin) < 1e-9 and abs(shp.BoundBox.ZMax - 0.2) < 1e-9,
          (cal.FeatureCount, list(cal.Warnings), "%.1f x %.1f" % (shp.BoundBox.XLength, shp.BoundBox.YLength)))
    holes = hole_widths(shp)
    slots = sorted(w for w, h in holes if h > 4.0)
    widths = [0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.2]
    check("calibration: 30 openings through the plate, slots 0.3 to 1.2 mm",
          len(holes) == 30 and all(abs(a - b) < 1e-3 for a, b in zip(slots, widths)) and len(slots) == 10, holes[:6])
    engraved = [f for f in shp.Faces if abs(f.BoundBox.ZMax - 0.1) < 1e-6 and abs(f.BoundBox.ZMin - 0.1) < 1e-6]
    check("calibration: labels engraved", len(engraved) >= 11, "%d engraved floor faces" % len(engraved))
    cal.PrintXYCompensation = 0.05
    cal.Measurements = ["0.6=0.48", "slot 0.8 = 0.70"]
    doc.recompute()
    slots = sorted(w for w, h in hole_widths(cal.Shape) if h > 4.0)
    check("calibration: openings modelled 2 x 0.05 wider",
          len(slots) == 10 and all(abs(a - b - 0.1) < 1e-3 for a, b in zip(slots, widths)), slots[:3])
    # measured on a plate modelled with +0.05: ((0.7 - 0.48) / 2 + (0.9 - 0.70) / 2) / 2 = 0.105
    check("calibration: suggested compensation from measurements",
          abs(cal.SuggestedCompensation.Value - 0.105) < 1e-9, cal.SuggestedCompensation.Value)
    st = doc.getObject("StencilScaling")  # printed, 0.08 x 3
    linked = calibration.make_calibration(doc, st, "StencilCalibrationLinked")
    doc.recompute()
    check("calibration linked to a stencil uses its layers (0.08 x 3)",
          abs(linked.Thickness.Value - 0.24) < 1e-9 and abs(linked.Shape.BoundBox.ZMax - 0.24) < 1e-9
          and "Hidden" in linked.getEditorMode("Printer") and "Hidden" in linked.getEditorMode("LayerHeight"),
          (linked.Thickness.Value, linked.getEditorMode("Printer")))
    print("   %.2fs" % (time.time() - t))


def bambu_stage(doc):
    import json
    import zipfile

    t = stage("Bambu Studio projects")
    try:
        profiles = bb.find_profiles()
    except bb.ProfileError as exc:
        print("   SKIPPED: %s" % exc)
        return
    print("   profiles %s (%s)" % (profiles.root, profiles.version))
    manifest = []

    def export_one(obj, tag, flipped=False):
        path = os.path.join(OUT, "bambu_%s.3mf" % tag)
        info = bambu.export_project(obj, path)
        with zipfile.ZipFile(path) as zf:
            names = set(zf.namelist())
            cfg = json.loads(zf.read("Metadata/project_settings.config"))
            main = zf.read("3D/3dmodel.model").decode()
        lh = bb.num(info["layer_height"])
        ok = ({"Metadata/project_settings.config", "Metadata/model_settings.config", "Metadata/slice_info.config",
               "3D/3dmodel.model", bb.OBJECT_PATH} <= names
              and cfg["layer_height"] == lh and cfg["initial_layer_print_height"] == bb.num(info["first_layer_height"])
              and cfg["raft_layers"] == str(info["raft_layers"]) and info["flipped"] == flipped
              and 'transform="1 0 0 0 1 0 0 0 1 128 128 ' in main and not info["warnings"])
        check("bambu %s: %s" % (tag, bambu.describe(info)), ok, info["warnings"] or path)
        manifest.append({k: info[k] for k in ("path", "layer_height", "object_layers", "raft_layers",
                                              "first_layer_height", "ironing", "overrides", "size")})
        return info

    st = doc.getObject("Stencil")  # printed 0.1 x 2, PrintXYCompensation 0.05, AlignmentMode None
    info = export_one(st, "p1s_petg_textured")
    check("bambu: plain plate = LayerCount layers", info["object_layers"] == 2 and info["size"][2] < 0.2 + 1e-6,
          info["size"])
    st.UseRaft = True
    export_one(st, "p1s_raft")
    st.UseRaft = False
    st.BuildPlate = "Cool Plate"
    try:
        bambu.export_project(st, os.path.join(OUT, "bambu_cool.3mf"))
        check("bambu: PETG on the Cool Plate refused", False)
    except bb.ProfileError as exc:
        check("bambu: PETG on the Cool Plate refused", "Cool Plate" in str(exc), exc)
    st.BuildPlate = "Textured PEI Plate"

    sc_st = doc.getObject("StencilScaling")  # printed 0.08 x 3
    sc_st.Printer, sc_st.Filament, sc_st.BuildPlate = "P1P", "Generic PETG", "High Temp Plate"
    sc_st.Ironing, sc_st.Brim = False, True
    export_one(sc_st, "p1p_generic_hightemp")

    align = doc.getObject("StencilAlign")  # pins on
    align.AlignmentMode = "Pocket"
    doc.recompute()
    info = export_one(align, "pocket_turned_over", flipped=True)
    check("bambu: pocket stencil turned over, 18 layers (0.2 plate + 1.6 frame)", info["object_layers"] == 18,
          info["size"])
    align.AlignmentMode = "None"
    doc.recompute()

    export_one(doc.getObject("StencilCalibration"), "calibration")
    linked = export_one(doc.getObject("StencilCalibrationLinked"), "calibration_linked")
    check("bambu: linked calibration exported with the stencil's settings",
          linked["machine"] == "Bambu Lab P1P 0.4 nozzle" and abs(linked["layer_height"] - 0.08) < 1e-12
          and linked["layer_count"] == 3)
    st.StencilType = "Metal"
    try:
        bambu.options(st)
        check("bambu: metal stencil refused", False)
    except ValueError as exc:
        check("bambu: metal stencil refused", "printed" in str(exc), exc)
    st.StencilType = "Printed"
    doc.recompute()
    with open(os.path.join(OUT, "bambu_manifest.json"), "w") as fh:
        json.dump(manifest, fh, indent=2)
    print("   slice them: python3 %s %s" % (os.path.join(REPO, "tests", "bambu_slice_check.py"),
                                           os.path.join(OUT, "bambu_manifest.json")))
    print("   %.2fs" % (time.time() - t))


def persistence_stage(doc):
    t = stage("save, reopen, recompute")
    metal = stencil.make_stencil(doc, stencil.find_sources(doc)[0], "Top", "StencilMetal")
    metal.StencilType = "Metal"
    metal.Thickness = 0.15
    old = stencil.make_stencil(doc, stencil.find_sources(doc)[0], "Top", "StencilOld")
    doc.recompute()
    for name in ("PrintXYCompensation",) + bambu.PROPERTY_NAMES:  # saved as before bambu-export, not recomputed
        old.removeProperty(name)
    path = os.path.join(OUT, "smoke.FCStd")
    doc.saveAs(path)
    App.closeDocument(doc.Name)
    doc = App.openDocument(path)
    objs = [o for o in doc.Objects if getattr(o, "Type", "").startswith("Stencil")]
    check("proxies restored", all(o.Proxy is not None for o in objs), [(o.Name, type(o.Proxy).__name__) for o in objs])
    for o in objs:
        o.touch()
    doc.recompute()
    bad = [o.Name for o in objs if not o.isValid() or (hasattr(o, "Shape") and o.Shape.Solids and not o.Shape.isValid())]
    check("all objects valid after reopen + recompute", not bad, bad)
    m = doc.getObject("StencilMetal")
    check("metal thickness kept across save/load", abs(m.Thickness.Value - 0.15) < 1e-9, m.Thickness.Value)
    src = stencil.find_sources(doc)[0]
    bb = src.Shape.BoundBox
    check("CenterOnOrigin kept across save/load", src.CenterOnOrigin and near((bb.Center.x, bb.Center.y), (0.0, 0.0)),
          (src.CenterOnOrigin, bb.Center))
    old = doc.getObject("StencilOld")
    check("older document: PrintXYCompensation 0 (geometry unchanged), Bambu properties added",
          old.PrintXYCompensation.Value == 0.0 and all(n in old.PropertiesList for n in bambu.PROPERTY_NAMES)
          and old.Printer == "P1S" and old.OpeningCount == 116,
          [n for n in bambu.PROPERTY_NAMES if n not in old.PropertiesList])
    print("   %.2fs" % (time.time() - t))
    return doc


def main():
    print("repo %s\nout  %s\nFreeCAD %s" % (REPO, OUT, ".".join(App.Version()[:3])))
    os.makedirs(OUT, exist_ok=True)
    try:
        geometry_stage()
        doc = document_stage()
        stencil_stage(doc)
        scaling_stage(doc)
        alignment_stage(doc)
        origin_stage(doc)
        export_stage(doc)
        compensation_stage(doc)
        calibration_stage(doc)
        bambu_stage(doc)
        doc = persistence_stage(doc)
    except Exception:
        traceback.print_exc()
        RESULTS.append(("exception", False))
    failed = [n for n, ok in RESULTS if not ok]
    print("\n%d checks, %d failed%s" % (len(RESULTS), len(failed), (": " + ", ".join(failed)) if failed else ""))
    print("SMOKE %s" % ("FAIL" if failed else "OK"))
    sys.stdout.flush()
    os._exit(1 if failed else 0)


main()
