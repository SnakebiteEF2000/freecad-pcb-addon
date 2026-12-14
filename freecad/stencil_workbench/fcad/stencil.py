# SPDX-License-Identifier: LGPL-2.1-or-later
"""Parametric solder-paste stencil (Part::FeaturePython).

Coordinates: Gerber XY (mm). The stencil plate lies on the board top: its
underside at z = 0, its top at z = Thickness. Bottom-side stencils are
mirrored about the board's vertical centre line (paste, outline, holes); the
label is not mirrored so it reads correctly on the stencil.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

import FreeCAD as App
import Part

from ..core import apertures as ap
from . import shapes, source
from .props import StatelessProxy, add_property, set_if_changed

V = App.Vector
MIN_FACE_AREA = 1e-6


@dataclass
class StencilBuild:
    """Result of one stencil build; 2D items lie at z = 0."""

    shape: Part.Shape = None
    outer_face: Part.Face = None
    board_face: Part.Face = None
    apertures: list = field(default_factory=list)  # final aperture faces
    holes: list = field(default_factory=list)  # [(x, y, diameter)] mounting holes
    label_faces: list = field(default_factory=list)
    rows: list = field(default_factory=list)  # per-pad report rows (dicts)
    warnings: list = field(default_factory=list)
    pad_count: int = 0
    opening_count: int = 0


# ------------------------------------------------------------------ fonts


def default_font():
    """A TrueType font for labels: FreeCAD's bundled fonts first."""
    home = App.getHomePath()
    try:
        res = App.getResourceDir()
    except AttributeError:
        res = home
    candidates = [
        os.path.join(home, "fonts", "DejaVuSans.ttf"),
        os.path.join(res, "fonts", "DejaVuSans.ttf"),
        os.path.join(res, "Mod", "TechDraw", "Resources", "fonts", "osifont-lgpl3fe.ttf"),
        os.path.join(home, "Mod", "TechDraw", "Resources", "fonts", "osifont-lgpl3fe.ttf"),
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/Library/Fonts/Arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/TTF/DejaVuSans.ttf",
        "C:/Windows/Fonts/arial.ttf",
    ]
    for c in candidates:
        if os.path.isfile(c):
            return c
    return ""


def text_faces(text, font, size):
    """Faces of a text line (baseline at y = 0), holes in letters kept."""
    faces = []
    for char_wires in Part.makeWireString(text, font, size, 0.0):
        if not char_wires:
            continue
        face = Part.makeFace(char_wires, "Part::FaceMakerBullseye")
        faces.extend(face.Faces)
    return faces


# --------------------------------------------------------------- 2D helpers


def offset_shape(shape, offset):
    """Grow (offset > 0) or shrink (offset < 0) planar faces; None when the
    shape vanishes."""
    if shape is None or abs(offset) < 1e-9:
        return shape
    faces = []
    for f in shape.Faces:
        try:
            res = f.makeOffset2D(offset, 0, False, False, False)
        except Exception:  # OCC raises on full collapse
            continue
        faces.extend(x for x in res.Faces if x.Area > MIN_FACE_AREA)
    if not faces:
        return None
    if offset > 0 and len(faces) > 1:
        return shapes.fuse_faces(faces)
    return faces[0] if len(faces) == 1 else Part.makeCompound(faces)


def windowpane_split(shape, web, grid_x, grid_y, max_cell):
    """Split a pad shape into panes separated by webs. Returns the pane faces."""
    bb = shape.BoundBox
    box = (bb.XMin, bb.YMin, bb.XMax, bb.YMax)
    nx, ny = ap.windowpane_grid(bb.XLength, bb.YLength, web, grid_x, grid_y, max_cell)
    webs = ap.windowpane_webs(box, web, nx, ny)
    if not webs:
        return list(shape.Faces)
    res = shape.cut([shapes.rect_face(*w) for w in webs])
    return [f for f in res.Faces if f.Area > MIN_FACE_AREA]


def _bbox_tuple(face):
    bb = face.BoundBox
    return (bb.XMin, bb.YMin, bb.XMax, bb.YMax)


# ------------------------------------------------------------------- build


def _value(q):
    return float(q.Value) if hasattr(q, "Value") else float(q)


def build(obj, solids=True):
    """Compute the stencil. With solids=False only the 2D layout is built
    (used by the DXF/SVG exporters)."""
    out = StencilBuild()
    src = obj.Source
    if src is None:
        raise ValueError("Stencil has no Source (PcbSource) linked")
    data = source.board_data(src)
    out.warnings.extend(data.warnings)
    side = obj.Side
    mirror = side == "Bottom"
    axis = data.center_x
    thickness = _value(obj.Thickness)
    if thickness <= 0:
        raise ValueError("Thickness must be > 0")

    board_box = _bbox_tuple(data.board_face)
    outer, warns = ap.outer_rect(
        board_box, obj.SizeMode, _value(obj.Border), _value(obj.OuterSizeX), _value(obj.OuterSizeY)
    )
    out.warnings.extend(warns)
    out.outer_face = shapes.rect_face(*outer, radius=_value(obj.CornerRadius))
    out.board_face = shapes.mirror_x(data.board_face, axis) if mirror else data.board_face

    # ---- apertures
    overrides, errors = ap.parse_overrides(obj.PadOverrides)
    out.warnings.extend(errors)
    global_offset = _value(obj.GlobalApertureOffset)
    pads = source.pad_shapes(src, side)
    out.pad_count = len(pads)
    if not pads:
        out.warnings.append("no paste pads on the %s side: the stencil has no apertures" % side.lower())
    for pad, base in pads:
        ov = ap.override_for(overrides, pad.id, pad.component)
        row = {
            "id": pad.id,
            "component": pad.component or "",
            "x": pad.position[0],
            "y": pad.position[1],
            "override": ap.format_override(ov),
            "warnings": [],
        }
        out.rows.append(row)
        if base is None:
            row["warnings"].append("pad image is empty")
            continue
        row["area"] = base.Area
        if ov is not None and ov.disabled:
            row["warnings"].append("disabled by override")
            row["final_area"] = 0.0
            continue
        offset = ov.offset if ov is not None and ov.offset is not None else global_offset
        shape = offset_shape(base, offset)
        if shape is None:
            row["warnings"].append("aperture vanished after offset %.3f mm" % offset)
            row["final_area"] = 0.0
            continue
        pieces = list(shape.Faces)
        if obj.WindowpaneEnabled and shape.Area >= obj.WindowpaneMinArea:
            pieces = windowpane_split(
                shape,
                _value(obj.WindowpaneWebWidth),
                obj.WindowpaneGridX,
                obj.WindowpaneGridY,
                _value(obj.WindowpaneMaxCell),
            )
            row["panes"] = len(pieces)
        row["final_area"] = sum(f.Area for f in pieces)
        out.apertures.extend(pieces)
    if mirror:
        out.apertures = [shapes.mirror_x(f, axis) for f in out.apertures]

    # ---- mounting holes and label (plate frame, symmetric, not mirrored)
    if obj.MountingHoles:
        d = _value(obj.MountingHoleDiameter)
        pts, warns = ap.mounting_holes(outer, board_box, d, _value(obj.MountingHoleInset))
        out.warnings.extend(warns)
        out.holes = [(x, y, d) for x, y in pts]
    text = ap.expand_label(
        obj.LabelText or "",
        project=src.Project or src.Label,
        side=side.upper(),
        thickness="%.2f" % thickness,
    ).strip()
    if text:
        out.label_faces = _label_faces(obj, text, outer, board_box, out)

    # ---- 2D plate: openings and mounting holes cut in one boolean (cheaper than in 3D)
    hole_faces = [shapes.circle_face(x, y, d) for x, y, d in out.holes]
    plate2d = out.outer_face
    if out.apertures or hole_faces:
        plate2d = out.outer_face.cut(out.apertures + hole_faces)
        if len(plate2d.Faces) != 1:
            out.warnings.append("apertures split the plate into %d pieces" % len(plate2d.Faces))
    out.opening_count = sum(len(f.Wires) - 1 for f in plate2d.Faces) - len(hole_faces)
    if not solids:
        return out

    body = plate2d.extrude(V(0, 0, thickness))
    tools = []
    if out.label_faces:
        depth = min(_value(obj.LabelDepth), 0.8 * thickness)
        if depth < _value(obj.LabelDepth):
            out.warnings.append("label depth limited to %.3f mm (80 %% of the plate)" % depth)
        for f in out.label_faces:
            tools.append(f.translated(V(0, 0, thickness - depth)).extrude(V(0, 0, depth + 1.0)))
    if tools:
        body = body.cut(tools)
    out.shape = body
    return out


def _label_faces(obj, text, outer, board_box, out):
    font = obj.LabelFont or default_font()
    if not font or not os.path.isfile(font):
        out.warnings.append("label skipped: no font file found (set LabelFont)")
        return []
    size = _value(obj.LabelSize)
    hole_d = _value(obj.MountingHoleDiameter)
    slot, reason = ap.label_slot(outer, board_box, size, [(x, y) for x, y, _ in out.holes], hole_d)
    if slot is None:
        out.warnings.append("label skipped: " + reason)
        return []
    xc, yc, max_w = slot
    try:
        faces = text_faces(text, font, size)
    except Exception as exc:  # bad font file
        out.warnings.append("label skipped: %s" % exc)
        return []
    if not faces:
        return []
    comp = Part.makeCompound(faces)
    bb = comp.BoundBox
    if bb.XLength > max_w:
        factor = max_w / bb.XLength
        if size * factor < 1.5:
            out.warnings.append("label skipped: %r does not fit in %.1f mm" % (text, max_w))
            return []
        comp.scale(factor, V(bb.XMin, bb.YMin, 0))
        out.warnings.append("label scaled to %.1f mm to fit" % (size * factor))
        bb = comp.BoundBox
    comp.translate(V(xc - (bb.XMin + bb.XMax) / 2.0, yc - (bb.YMin + bb.YMax) / 2.0, 0))
    return list(comp.Faces)


# ------------------------------------------------------------------- proxy


class Stencil(StatelessProxy):
    TYPE = "StencilStencil"

    def __init__(self, obj):
        obj.Proxy = self
        self.ensure_properties(obj)

    @staticmethod
    def ensure_properties(obj):
        a = add_property
        a(obj, "App::PropertyString", "Type", "Base", "Object type", Stencil.TYPE, mode=2)
        a(obj, "App::PropertyLink", "Source", "Stencil", "PcbSource with the paste, outline and drill files")
        if "Side" not in obj.PropertiesList:
            a(obj, "App::PropertyEnumeration", "Side", "Stencil", "Board side (Bottom is mirrored)", ["Top", "Bottom"])
        a(obj, "App::PropertyLength", "Thickness", "Stencil", "Plate thickness", 0.2)

        if "SizeMode" not in obj.PropertiesList:
            a(obj, "App::PropertyEnumeration", "SizeMode", "Size",
              "Border: board + border on each side; Fixed: OuterSizeX x OuterSizeY centred on the board",
              ["Border", "Fixed"])
        a(obj, "App::PropertyLength", "Border", "Size", "Plate margin around the board (SizeMode Border)", 10.0)
        a(obj, "App::PropertyLength", "OuterSizeX", "Size", "Plate width (SizeMode Fixed)", 100.0)
        a(obj, "App::PropertyLength", "OuterSizeY", "Size", "Plate height (SizeMode Fixed)", 100.0)
        a(obj, "App::PropertyLength", "CornerRadius", "Size", "Plate corner radius", 3.0)

        a(obj, "App::PropertyDistance", "GlobalApertureOffset", "Apertures",
          "Offset of every aperture outline in mm (negative shrinks)", 0.0)
        a(obj, "App::PropertyStringList", "PadOverrides", "Apertures",
          "Per-pad overrides, one per line: PADID=off or PADID=<offset mm>; "
          "a component name (e.g. U1=-0.05) applies to all its pads")

        a(obj, "App::PropertyBool", "WindowpaneEnabled", "Windowpane", "Split large apertures into panes", False)
        a(obj, "App::PropertyFloat", "WindowpaneMinArea", "Windowpane", "Split apertures at least this large (mm^2)", 4.0)
        a(obj, "App::PropertyLength", "WindowpaneWebWidth", "Windowpane", "Width of the webs between panes", 0.4)
        a(obj, "App::PropertyInteger", "WindowpaneGridX", "Windowpane", "Panes in X (0 = automatic)", 0)
        a(obj, "App::PropertyInteger", "WindowpaneGridY", "Windowpane", "Panes in Y (0 = automatic)", 0)
        a(obj, "App::PropertyLength", "WindowpaneMaxCell", "Windowpane", "Largest pane edge for the automatic grid", 2.0)

        a(obj, "App::PropertyBool", "MountingHoles", "Mounting", "Holes at the four plate corners", True)
        a(obj, "App::PropertyLength", "MountingHoleDiameter", "Mounting", "Mounting hole diameter", 3.2)
        a(obj, "App::PropertyLength", "MountingHoleInset", "Mounting", "Hole centre distance from the plate edges", 5.0)

        a(obj, "App::PropertyString", "LabelText", "Label",
          "Engraved text; {project}, {side} and {thickness} are filled in (empty = no label)",
          "{project} {side} {thickness}")
        a(obj, "App::PropertyLength", "LabelSize", "Label", "Text height", 3.5)
        a(obj, "App::PropertyLength", "LabelDepth", "Label", "Engraving depth (at most 80 % of the plate)", 0.1)
        a(obj, "App::PropertyFile", "LabelFont", "Label", "TrueType font (empty = bundled default)", "")

        a(obj, "App::PropertyInteger", "PadCount", "Result", "Paste pads on this side", mode=1, output=True)
        a(obj, "App::PropertyInteger", "ApertureCount", "Result", "Aperture faces cut (after windowpanes)",
          mode=1, output=True)
        a(obj, "App::PropertyInteger", "OpeningCount", "Result", "Openings in the plate (overlaps merged)",
          mode=1, output=True)
        a(obj, "App::PropertyStringList", "Warnings", "Result", "Build warnings", mode=1, output=True)

    def execute(self, obj):
        result = build(obj)
        obj.Shape = result.shape
        set_if_changed(obj, "PadCount", result.pad_count)
        set_if_changed(obj, "ApertureCount", len(result.apertures))
        set_if_changed(obj, "OpeningCount", result.opening_count)
        set_if_changed(obj, "Warnings", list(result.warnings))

    def onDocumentRestored(self, obj):
        self.ensure_properties(obj)


def make_stencil(doc, src, side="Top", name="Stencil"):
    obj = doc.addObject("Part::FeaturePython", name)
    Stencil(obj)
    obj.Source = src
    obj.Side = side
    obj.Label = "%s stencil %s" % (src.Label, side.lower())
    if App.GuiUp:
        from ..gui import viewproviders

        viewproviders.attach(obj, "stencil")
    return obj


def find_sources(doc):
    return [o for o in doc.Objects if source.is_type(o, source.PcbSource.TYPE)]
