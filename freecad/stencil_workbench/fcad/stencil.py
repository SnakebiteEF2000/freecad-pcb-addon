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

from ..core import alignment as al
from ..core import apertures as ap
from ..core import geometry as g
from ..core import scaling as sc
from . import bambu, shapes, source
from .props import StatelessProxy, add_property, set_if_changed

V = App.Vector
MIN_FACE_AREA = 1e-6
XY_COMPENSATION_DOC = (
    "Mm per side the printer closes an opening (measure it with the calibration plate). Every final aperture "
    "is modelled this much larger; the report's paste %, area ratio and width stay on the designed size"
)


@dataclass
class StencilBuild:
    """Result of one stencil build; 2D items lie at z = 0."""

    shape: Part.Shape = None
    outer_face: Part.Face = None
    plate2d: Part.Shape = None  # outer face minus openings and mounting holes
    board_face: Part.Face = None
    apertures: list = field(default_factory=list)  # final aperture faces
    holes: list = field(default_factory=list)  # [(x, y, diameter)] mounting holes
    label_faces: list = field(default_factory=list)
    pins: list = field(default_factory=list)  # [(x, y, peg diameter, hole index)] alignment pegs
    rows: list = field(default_factory=list)  # per-pad core.scaling.ReportRow
    settings: object = None  # core.scaling.ScalingSettings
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


def centroid(shape):
    """Area centroid of the faces of a planar shape."""
    total = 0.0
    x = y = 0.0
    for f in shape.Faces:
        c = f.CenterOfMass
        total += f.Area
        x += c.x * f.Area
        y += c.y * f.Area
    if total <= 0:
        bb = shape.BoundBox
        return V(bb.Center.x, bb.Center.y, 0)
    return V(x / total, y / total, 0)


def face_min_width(face, deflection=0.002):
    """Caliper width of the outer boundary (convex hull; see core.geometry)."""
    pts = face.OuterWire.discretize(Deflection=deflection)
    return g.min_width([(p.x, p.y) for p in pts])


def shape_min_width(shape):
    return min((face_min_width(f) for f in shape.Faces), default=0.0)


def effective_thickness(obj):
    """Printed: LayerHeight x LayerCount; Metal: the Thickness property."""
    if obj.StencilType == "Printed":
        return sc.printed_thickness(_value(obj.LayerHeight), obj.LayerCount)
    return _value(obj.Thickness)


def scaling_settings(obj, thickness):
    return sc.ScalingSettings(
        printed=obj.StencilType == "Printed",
        mode=obj.ScalingMode,
        thickness=thickness,
        reference_thickness=_value(obj.ReferenceThickness),
        nozzle=_value(obj.NozzleDiameter),
        min_opening_factor=float(obj.MinOpeningFactor),
        min_area_ratio=float(obj.MinAreaRatio),
        xy_compensation=_value(obj.PrintXYCompensation),
    )


def print_scale(shape, settings):
    """Apply print auto-scaling to one aperture. Returns (shape, scale text,
    warnings); the shape may be None if it vanished."""
    if not settings.scaling_active:
        return shape, "", []
    k = settings.target_area_scale
    width = shape_min_width(shape)
    min_open = settings.min_opening
    warns = []
    if settings.mode == "Area":
        s = sc.linear_scale(settings.reference_thickness, settings.thickness)
        s_used, clamped = sc.clamp_linear_scale(s, width, min_open)
        if clamped:
            warns.append("clamped to min opening (x%.3f instead of x%.3f)" % (s_used, s))
        if s_used > 1.0:
            warns.append("enlarged beyond the pad (thickness < reference)")
        if abs(s_used - 1.0) < 1e-9:
            return shape, "x1.000", warns
        scaled = shape.copy()
        scaled.scale(s_used, centroid(shape))
        return scaled, "x%.3f" % s_used, warns
    # UniformOffset: inset d so that area(d) = k * area
    area, perimeter = shape.Area, shape.Length
    target = area * k

    def area_fn(d):
        res = offset_shape(shape, -d)
        return None if res is None else res.Area

    if k < 1.0:
        lo, hi = 0.0, sc.max_inset(width, min_open)
        if hi <= 0.0:
            warns.append("clamped to min opening (not inset)")
            return shape, "inset 0.000", warns
    else:
        lo, hi = 2.0 * sc.inset_guess(area, perimeter, target) - 0.05, 0.0
    guess = sc.inset_guess(area, perimeter, target)
    d, _, reached = sc.solve_inset(area_fn, target, lo, hi, guess=guess)
    if not reached:
        warns.append("clamped to min opening (inset %.3f mm, area x%.2f instead of x%.2f)"
                     % (d, (area_fn(d) or 0.0) / area, k))
    if d < 0:
        warns.append("enlarged beyond the pad (thickness < reference)")
    return offset_shape(shape, -d), "inset %.3f" % d, warns


def compensate(pieces, offset, row=None):
    """Grow each final aperture piece by the XY compensation (per side).
    Pieces that vanish (negative offset) are dropped with a row warning."""
    if abs(offset) < 1e-9:
        return pieces
    out = []
    for f in pieces:
        res = offset_shape(f, offset)
        if res is None:
            if row is not None:
                row.warnings.append("aperture piece vanished with XY compensation %.3f mm" % offset)
            continue
        out.extend(res.Faces)
    return out


def _bbox_tuple(face):
    bb = face.BoundBox
    return (bb.XMin, bb.YMin, bb.XMax, bb.YMax)


# ------------------------------------------------------------------- build


def _value(q):
    return float(q.Value) if hasattr(q, "Value") else float(q)


@dataclass
class PlateLayout:
    """Plate outline, board and mounting holes of a stencil (mirrored for the
    bottom side), shared by the stencil and its jig."""

    outer: tuple
    outer_face: Part.Face
    board_face: Part.Face
    board_box: tuple
    axis: float
    mirror: bool
    holes: list  # [(x, y, diameter)]
    warnings: list


def plate_layout(obj, data):
    mirror = obj.Side == "Bottom"
    axis = data.center_x
    board_box = _bbox_tuple(data.board_face)  # symmetric about axis, so also valid mirrored
    warnings = []
    outer, warns = ap.outer_rect(
        board_box, obj.SizeMode, _value(obj.Border), _value(obj.OuterSizeX), _value(obj.OuterSizeY)
    )
    warnings.extend(warns)
    holes = []
    if obj.MountingHoles:
        d = _value(obj.MountingHoleDiameter)
        pts, warns = ap.mounting_holes(outer, board_box, d, _value(obj.MountingHoleInset))
        warnings.extend(warns)
        holes = [(x, y, d) for x, y in pts]
    return PlateLayout(
        outer,
        shapes.rect_face(*outer, radius=_value(obj.CornerRadius)),
        shapes.mirror_x(data.board_face, axis) if mirror else data.board_face,
        board_box,
        axis,
        mirror,
        holes,
        warnings,
    )


def board_offset_face(board_face, offset):
    """Board outline (outer boundary only) grown by `offset`."""
    outline = Part.Face(board_face.OuterWire)
    if abs(offset) < 1e-9:
        return outline
    return outline.makeOffset2D(offset, 0, False, False, False)


def alignment_pins(obj, data, layout, apertures=()):
    """Pegs for the selected (or automatically chosen) drill holes.
    Returns (pins [(x, y, peg_d, index)], warnings)."""
    holes = data.holes
    warnings = []
    if list(obj.PinHoles):
        indices, errors = al.validate_pin_holes(list(obj.PinHoles), holes)
        warnings.extend(errors)
    else:
        indices = al.auto_pin_holes(holes)
        if not indices:
            warnings.append("alignment pins: no drill hole >= 1 mm to use")
    pins = []
    for i in indices:
        h = holes[i]
        d = al.peg_diameter(h.diameter, _value(obj.PinClearance))
        if d is None:
            warnings.append("alignment pin skipped: hole %s too small for clearance %.2f mm"
                            % (al.describe_hole(i, h), _value(obj.PinClearance)))
            continue
        x = 2.0 * layout.axis - h.x if layout.mirror else h.x
        peg = shapes.circle_face(x, h.y, d)
        if any(peg.BoundBox.intersect(f.BoundBox) and peg.common(f).Area > 1e-6 for f in apertures):
            warnings.append("alignment pin skipped: %s overlaps a paste aperture" % al.describe_hole(i, h))
            continue
        pins.append((x, h.y, d, i))
    return pins, warnings


def underside_solids(obj, data, layout, hole_faces, out):
    """Pocket frame or rim, and alignment pegs, below the plate (z < 0)."""
    solids = []
    mode = obj.AlignmentMode
    if obj.StencilType != "Printed":
        if mode != "None" or obj.AlignmentPins:
            out.warnings.append("alignment pocket/rim/pins are only built for printed stencils")
        return solids
    if mode == "Pocket":
        depth = _value(obj.PocketDepth)
        if depth > data.thickness + 1e-6:
            out.warnings.append("PocketDepth %.2f > board thickness %.2f: the board will hang below the plate"
                                % (depth, data.thickness))
        pocket = board_offset_face(layout.board_face, _value(obj.PocketClearance))
        frame = layout.outer_face.cut([pocket] + hole_faces)
        if not frame.Faces:
            out.warnings.append("pocket leaves no frame: increase the border")
        else:
            solids.append(frame.extrude(V(0, 0, -depth)))
    elif mode == "Rim":
        c = _value(obj.RimClearance)
        inner = board_offset_face(layout.board_face, c)
        outer = board_offset_face(layout.board_face, c + _value(obj.RimWidth))
        ring = outer.cut([inner] + hole_faces).common(layout.outer_face)
        if ring.Area < outer.Area - inner.Area - 1e-3:
            out.warnings.append("rim clipped by the plate outline: increase the border")
        if _value(obj.RimHeight) > data.thickness:
            out.warnings.append("RimHeight > board thickness: the stencil rests on the rim, not on the board")
        if ring.Faces:
            solids.append(ring.extrude(V(0, 0, -_value(obj.RimHeight))))
    if obj.AlignmentPins:
        pins, warns = alignment_pins(obj, data, layout, out.apertures)
        out.warnings.extend(warns)
        out.pins = pins
        length = _value(obj.PinLength)
        for x, y, d, _ in pins:
            solids.append(shapes.circle_face(x, y, d).extrude(V(0, 0, -length)))
    return solids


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
    layout = plate_layout(obj, data)
    out.warnings.extend(layout.warnings)
    mirror, axis, outer, board_box = layout.mirror, layout.axis, layout.outer, layout.board_box
    thickness = effective_thickness(obj)
    if thickness <= 0:
        raise ValueError("Thickness must be > 0")
    settings = scaling_settings(obj, thickness)
    out.settings = settings

    out.outer_face = layout.outer_face
    out.board_face = layout.board_face
    out.holes = layout.holes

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
        row = sc.ReportRow(pad.id, pad.component or "", pad.position[0], pad.position[1],
                           override=ap.format_override(ov))
        out.rows.append(row)
        if base is None:
            row.warnings.append("pad image is empty")
            continue
        row.area = base.Area
        if ov is not None and ov.disabled:
            row.warnings.append("disabled by override")
            continue
        offset = ov.offset if ov is not None and ov.offset is not None else global_offset
        shape = offset_shape(base, offset)
        if shape is not None:
            shape, row.scale, warns = print_scale(shape, settings)
            row.warnings.extend(warns)
        if shape is None:
            row.warnings.append("aperture vanished (offset %.3f mm)" % offset)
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
            row.scale = (row.scale + " " if row.scale else "") + "%d panes" % len(pieces)
        # report metrics describe the designed opening, before XY compensation
        metrics = [sc.ApertureMetrics(f.Area, f.Length, face_min_width(f)) for f in pieces]
        row.area_ratio, row.min_width, warns = sc.check_aperture(metrics, settings)
        row.warnings.extend(warns)
        row.final_area = sum(m.area for m in metrics)
        row.volume_pct = sc.volume_pct(row.area, row.final_area, thickness, settings.reference_thickness)
        pieces = compensate(pieces, settings.compensation, row)
        row.model_area = sum(f.Area for f in pieces)
        out.apertures.extend(pieces)
    out.warnings.extend(sc.summarize(out.rows, settings))
    if mirror:
        out.apertures = [shapes.mirror_x(f, axis) for f in out.apertures]

    # ---- label (plate frame, not mirrored)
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
    if out.opening_count < len(out.apertures):
        hint = " (XY compensation %.3f mm)" % settings.compensation if settings.compensation > 0 else ""
        out.warnings.append("%d apertures cut only %d openings: some overlap or touch%s"
                            % (len(out.apertures), out.opening_count, hint))
    out.plate2d = plate2d
    if not solids:
        return out

    body = plate2d.extrude(V(0, 0, thickness))
    below = underside_solids(obj, data, layout, hole_faces, out)
    if below:
        body = body.fuse(below)
        if len(body.Solids) != 1:
            out.warnings.append("stencil body has %d solids" % len(body.Solids))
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
        if "StencilType" not in obj.PropertiesList:
            a(obj, "App::PropertyEnumeration", "StencilType", "Stencil",
              "Printed: thickness = LayerHeight x LayerCount and print auto-scaling; Metal: Thickness as set, "
              "no scaling", ["Printed", "Metal"])
        a(obj, "App::PropertyLength", "Thickness", "Stencil",
          "Plate thickness (Printed: computed from LayerHeight x LayerCount)", 0.2)

        a(obj, "App::PropertyLength", "LayerHeight", "Print", "Print layer height", sc.DEFAULT_LAYER_HEIGHT)
        a(obj, "App::PropertyInteger", "LayerCount", "Print", "Number of layers in the plate", sc.DEFAULT_LAYER_COUNT)
        a(obj, "App::PropertyLength", "ReferenceThickness", "Print",
          "Stencil thickness the paste layer was designed for", sc.DEFAULT_REFERENCE_THICKNESS)
        if "ScalingMode" not in obj.PropertiesList:
            a(obj, "App::PropertyEnumeration", "ScalingMode", "Print",
              "Area: scale apertures by sqrt(ref/t); UniformOffset: inset outlines to area x ref/t; None: off",
              ["Area", "UniformOffset", "None"])
        a(obj, "App::PropertyLength", "NozzleDiameter", "Print", "Printer nozzle diameter", sc.DEFAULT_NOZZLE)
        a(obj, "App::PropertyFloat", "MinOpeningFactor", "Print",
          "Minimum printable opening = factor x nozzle", sc.DEFAULT_MIN_OPENING_FACTOR)
        a(obj, "App::PropertyLength", "MinOpening", "Print", "Minimum printable opening (computed)",
          mode=1, output=True)
        a(obj, "App::PropertyDistance", "PrintXYCompensation", "Print", XY_COMPENSATION_DOC,
          sc.DEFAULT_XY_COMPENSATION)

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
        a(obj, "App::PropertyFloat", "MinAreaRatio", "Apertures",
          "Warn below this IPC-7525 area ratio (area / (perimeter x thickness))", sc.IPC7525_MIN_AREA_RATIO)
        a(obj, "App::PropertyStringList", "PadOverrides", "Apertures",
          "Per-pad overrides, one per line: PADID=off or PADID=<offset mm>; "
          "a component name (e.g. U1=-0.05) applies to all its pads")

        a(obj, "App::PropertyBool", "WindowpaneEnabled", "Windowpane", "Split large apertures into panes", False)
        a(obj, "App::PropertyFloat", "WindowpaneMinArea", "Windowpane", "Split apertures at least this large (mm^2)", 4.0)
        a(obj, "App::PropertyLength", "WindowpaneWebWidth", "Windowpane", "Width of the webs between panes", 0.4)
        a(obj, "App::PropertyInteger", "WindowpaneGridX", "Windowpane", "Panes in X (0 = automatic)", 0)
        a(obj, "App::PropertyInteger", "WindowpaneGridY", "Windowpane", "Panes in Y (0 = automatic)", 0)
        a(obj, "App::PropertyLength", "WindowpaneMaxCell", "Windowpane", "Largest pane edge for the automatic grid", 2.0)

        if "AlignmentMode" not in obj.PropertiesList:
            a(obj, "App::PropertyEnumeration", "AlignmentMode", "Alignment",
              "None; Pocket: underside frame with a board-shaped recess; Rim: walls around the board outline",
              list(al.ALIGNMENT_MODES))
        a(obj, "App::PropertyLength", "PocketClearance", "Alignment", "Gap between board edge and pocket wall", 0.1)
        a(obj, "App::PropertyLength", "PocketDepth", "Alignment",
          "Pocket depth = frame height below the plate (default: board thickness)", 1.6)
        a(obj, "App::PropertyLength", "RimHeight", "Alignment", "Rim wall height below the plate", 1.2)
        a(obj, "App::PropertyLength", "RimWidth", "Alignment", "Rim wall width", 1.2)
        a(obj, "App::PropertyLength", "RimClearance", "Alignment", "Gap between board edge and rim", 0.1)
        a(obj, "App::PropertyBool", "AlignmentPins", "Alignment", "Pegs into board drill holes", False)
        a(obj, "App::PropertyIntegerList", "PinHoles", "Alignment",
          "Drill hole indices for pegs (PTH file first, then NPTH; empty = two farthest NPTH holes >= 1 mm)")
        a(obj, "App::PropertyLength", "PinClearance", "Alignment", "Peg clearance per side", 0.1)
        a(obj, "App::PropertyLength", "PinLength", "Alignment", "Peg length below the plate", 1.6)
        a(obj, "App::PropertyIntegerList", "PinHolesUsed", "Result", "Drill holes that got a peg",
          mode=1, output=True)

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
        a(obj, "App::PropertyStringList", "Report", "Result",
          "Per-pad report, tab separated: " + ", ".join(sc.REPORT_COLUMNS), mode=1, output=True)
        bambu.ensure_properties(obj)
        Stencil.update_modes(obj)

    @staticmethod
    def update_modes(obj):
        """Thickness is derived for printed stencils; print settings are
        hidden for metal ones."""
        needed = ("StencilType", "Thickness", "LayerHeight", "LayerCount")
        if not all(n in obj.PropertiesList for n in needed):
            return
        printed = obj.StencilType == "Printed"
        obj.setEditorMode("Thickness", 1 if printed else 0)
        for name in ("LayerHeight", "LayerCount", "ReferenceThickness", "ScalingMode", "NozzleDiameter",
                     "MinOpeningFactor", "MinOpening", "PrintXYCompensation"):
            if name in obj.PropertiesList:
                obj.setEditorMode(name, (1 if name == "MinOpening" else 0) if printed else 2)
        bambu.set_modes(obj, hidden=not printed)

    def onChanged(self, obj, prop):
        if "Restore" in obj.State:
            return  # loading a document: keep the saved values
        if prop in ("StencilType", "LayerHeight", "LayerCount", "UseRaft"):
            Stencil.update_modes(obj)
            if "LayerCount" in obj.PropertiesList and "Thickness" in obj.PropertiesList:
                if obj.StencilType == "Printed" and obj.LayerCount >= 1 and _value(obj.LayerHeight) > 0:
                    set_if_changed(obj, "Thickness", effective_thickness(obj))
                elif prop == "StencilType" and "ReferenceThickness" in obj.PropertiesList:
                    obj.Thickness = obj.ReferenceThickness  # metal default: the design thickness

    def execute(self, obj):
        result = build(obj)
        obj.Shape = result.shape
        thickness = effective_thickness(obj)
        if abs(_value(obj.Thickness) - thickness) > 1e-12:
            obj.Thickness = thickness
        set_if_changed(obj, "MinOpening", result.settings.min_opening)
        set_if_changed(obj, "Report", sc.report_lines(result.rows))
        set_if_changed(obj, "PinHolesUsed", [p[3] for p in result.pins])
        set_if_changed(obj, "PadCount", result.pad_count)
        set_if_changed(obj, "ApertureCount", len(result.apertures))
        set_if_changed(obj, "OpeningCount", result.opening_count)
        set_if_changed(obj, "Warnings", list(result.warnings))

    def onDocumentRestored(self, obj):
        if "PrintXYCompensation" not in obj.PropertiesList:
            # documents from before XY compensation keep their geometry
            add_property(obj, "App::PropertyDistance", "PrintXYCompensation", "Print", XY_COMPENSATION_DOC, 0.0)
        self.ensure_properties(obj)


def make_stencil(doc, src, side="Top", name="Stencil"):
    obj = doc.addObject("Part::FeaturePython", name)
    Stencil(obj)
    obj.Source = src
    obj.Side = side
    board = _value(src.BoardThickness)
    obj.PocketDepth = board
    obj.PinLength = board
    obj.Label = "%s stencil %s" % (src.Label, side.lower())
    if App.GuiUp:
        from ..gui import viewproviders

        viewproviders.attach(obj, "stencil")
    return obj


def find_sources(doc):
    return [o for o in doc.Objects if source.is_type(o, source.PcbSource.TYPE)]
