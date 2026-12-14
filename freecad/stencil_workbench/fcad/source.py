# SPDX-License-Identifier: LGPL-2.1-or-later
"""PcbSource: the imported fabrication files, and LayerPreview objects.

PcbSource stores file paths (re-exported Gerbers update on recompute); its
Shape is the bare board (top surface at z = 0, extruded down by the board
thickness, drill holes cut). LayerPreview shows one copper/silk/paste layer as
a flat, non-solid compound of faces.

Model coordinates are the file coordinates shifted by origin_offset() (the
board centre moves to the origin when CenterOnOrigin is set). The shift is
applied only here, where layers and drills leave this module (board_data,
pad_shapes, LayerPreview), so stencils, jigs and exports follow it.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

import FreeCAD as App
import Part

from ..core import excellon, gerber, layers
from ..core import geometry as g
from . import shapes
from .props import StatelessProxy, add_property, set_if_changed

V = App.Vector

FILE_PROPS = (
    ("PasteTop", "paste_top"),
    ("PasteBottom", "paste_bottom"),
    ("Outline", "outline"),
    ("DrillPTH", "drill_pth"),
    ("DrillNPTH", "drill_npth"),
    ("DrillMixed", "drill"),
    ("CopperTop", "copper_top"),
    ("CopperBottom", "copper_bottom"),
    ("SilkTop", "silk_top"),
    ("SilkBottom", "silk_bottom"),
)
ROLE_TO_PROP = {role: prop for prop, role in FILE_PROPS}
DRILL_PLATING = {"DrillPTH": True, "DrillNPTH": False, "DrillMixed": None}
PREVIEW_ROLES = ("copper_top", "copper_bottom", "silk_top", "silk_bottom", "paste_top", "paste_bottom")
NO_OUTLINE_MARGIN = 2.0  # board = pad/hole bbox + margin when there is no outline file

# ------------------------------------------------------------------ cache

_CACHE = {}


def _cached(path, kind, loader):
    st = os.stat(path)
    key = (os.path.abspath(path), st.st_mtime_ns, st.st_size, kind)
    hit = _CACHE.get(key)
    if hit is None:
        hit = loader(path)
        _CACHE[key] = hit
    return hit


def load_gerber(path):
    return _cached(path, "gerber", gerber.parse_gerber_file)


def load_drill(path, plated):
    return _cached(path, ("drill", plated), lambda p: excellon.parse_excellon_file(p, plated))


def origin_offset(src):
    """(dx, dy) added to every file coordinate of a PcbSource: minus the board
    centre (outline bbox, else the extent of all other layers) when
    CenterOnOrigin is set, otherwise (0, 0)."""
    if not getattr(src, "CenterOnOrigin", False):
        return (0.0, 0.0)
    outline_box = None
    if _existing(src.Outline):
        outline_box = _cached(src.Outline, "outline_bbox", lambda p: gerber.extract_outline(load_gerber(p)).bbox())
    extents = []
    if outline_box is None:
        for prop, role in FILE_PROPS:
            path = getattr(src, prop)
            if role == "outline" or not _existing(path):
                continue
            if prop in DRILL_PLATING:
                plated = DRILL_PLATING[prop]
                extents.append(_cached(path, ("drill_bbox", plated), lambda p, pl=plated: load_drill(p, pl).bbox()))
            else:
                extents.append(_cached(path, "bbox", lambda p: load_gerber(p).bbox()))
    return g.centering_offset(outline_box, extents)


def placed_gerber(path, offset):
    """Gerber layer in model coordinates (shifted by `offset`, cached)."""
    dx, dy = offset
    if not (dx or dy):
        return load_gerber(path)
    return _cached(path, ("gerber", dx, dy), lambda p: load_gerber(p).translated(dx, dy))


def placed_drill(path, plated, offset):
    """Drill file in model coordinates (shifted by `offset`, cached)."""
    dx, dy = offset
    if not (dx or dy):
        return load_drill(path, plated)
    return _cached(path, ("drill", plated, dx, dy), lambda p: load_drill(p, plated).translated(dx, dy))


def pad_shapes(src, side):
    """[(Pad, Part shape)] for the paste layer of one side in model
    coordinates, cached per file and offset. Callers must not modify the
    returned shapes in place."""
    prop = "PasteTop" if side == "Top" else "PasteBottom"
    path = getattr(src, prop)
    if not _existing(path):
        return []
    offset = origin_offset(src)

    def build(p):
        return [(pad, shapes.pad_shape(pad)) for pad in placed_gerber(p, offset).pads()]

    return _cached(path, ("pad_shapes",) + tuple(offset), build)


# -------------------------------------------------------------- board data


@dataclass
class BoardData:
    """Everything a stencil or jig needs from a PcbSource (unmirrored, in
    model coordinates)."""

    board_face: Part.Face
    thickness: float
    outline: gerber.Outline = None
    paste: dict = field(default_factory=dict)  # 'Top'/'Bottom' -> GerberLayer or None
    drills: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    offset: tuple = (0.0, 0.0)  # origin_offset() applied to the file coordinates

    @property
    def holes(self):
        return excellon.merged_holes(self.drills)

    @property
    def center_x(self):
        bb = self.board_face.BoundBox
        return (bb.XMin + bb.XMax) / 2.0

    def pads(self, side):
        layer = self.paste.get(side)
        return layer.pads() if layer is not None else []


def _existing(path):
    return bool(path) and os.path.isfile(path)


def board_data(src):
    """Parse (cached) the files of a PcbSource into BoardData."""
    offset = origin_offset(src)
    warnings = []
    paste = {}
    for side, prop in (("Top", "PasteTop"), ("Bottom", "PasteBottom")):
        path = getattr(src, prop)
        if _existing(path):
            layer = placed_gerber(path, offset)
            paste[side] = layer
            warnings.extend("%s: %s" % (os.path.basename(path), w) for w in layer.warnings)
        else:
            paste[side] = None
            if path:
                warnings.append("paste file not found: %s" % path)
    drills = []
    for prop, plated in DRILL_PLATING.items():
        path = getattr(src, prop)
        if _existing(path):
            d = placed_drill(path, plated, offset)
            drills.append(d)
            warnings.extend("%s: %s" % (os.path.basename(path), w) for w in d.warnings)
        elif path:
            warnings.append("drill file not found: %s" % path)
    outline = None
    face = None
    if _existing(src.Outline):
        outline = gerber.extract_outline(placed_gerber(src.Outline, offset))
        warnings.extend(outline.warnings)
        face = shapes.outline_face(outline)
        if face is None:
            warnings.append("outline file has no closed loop")
    elif src.Outline:
        warnings.append("outline file not found: %s" % src.Outline)
    if face is None:
        box = None
        for layer in paste.values():
            if layer is not None:
                box = g.bbox_union(box, layer.bbox())
        for d in drills:
            for h in d.holes:
                box = g.bbox_union(box, (h.x - h.diameter / 2, h.y - h.diameter / 2, h.x + h.diameter / 2, h.y + h.diameter / 2))
        if box is None:
            raise ValueError("no board outline and no paste or drill data to derive one from")
        m = NO_OUTLINE_MARGIN
        face = shapes.rect_face(box[0] - m, box[1] - m, box[2] + m, box[3] + m)
        warnings.append("no board outline: using the paste/drill extent + %.1f mm" % m)
    thickness = float(src.BoardThickness.Value) if hasattr(src.BoardThickness, "Value") else float(src.BoardThickness)
    return BoardData(face, thickness, outline, paste, drills, warnings, offset)


# ------------------------------------------------------------- PcbSource


class PcbSource(StatelessProxy):
    """Proxy for the imported fabrication data (Part::FeaturePython)."""

    TYPE = "StencilPcbSource"

    def __init__(self, obj):
        obj.Proxy = self
        self.ensure_properties(obj, center_on_origin=True)

    @staticmethod
    def ensure_properties(obj, center_on_origin=False):
        """center_on_origin: default for a missing CenterOnOrigin. Off for
        documents saved before it existed, so they keep their coordinates."""
        add_property(obj, "App::PropertyString", "Type", "Base", "Object type", PcbSource.TYPE, mode=2)
        for prop, role in FILE_PROPS:
            add_property(obj, "App::PropertyFile", prop, "Files", "%s file" % layers.ROLE_LABELS[role])
        add_property(obj, "App::PropertyPath", "Directory", "Files", "Directory the files were detected in")
        add_property(obj, "App::PropertyLength", "BoardThickness", "Board", "PCB thickness", 1.6)
        add_property(obj, "App::PropertyString", "Project", "Board", "Project name (job file or file names)")
        add_property(obj, "App::PropertyBool", "CenterOnOrigin", "Board",
                     "Move the board centre (outline bounding box, else the extent of all layers) to the origin; "
                     "off: Gerber coordinates", center_on_origin)
        add_property(obj, "App::PropertyVector", "OriginOffset", "Board",
                     "Shift applied to the Gerber/Excellon XY coordinates (model = file + offset)",
                     mode=1, output=True)
        for name, doc in (
            ("PadCountTop", "Paste pads on the top side"),
            ("PadCountBottom", "Paste pads on the bottom side"),
            ("HoleCount", "Drill holes (PTH + NPTH)"),
        ):
            add_property(obj, "App::PropertyInteger", name, "Info", doc, mode=1, output=True)
        add_property(obj, "App::PropertyStringList", "Warnings", "Info", "Parser and detection warnings",
                     mode=1, output=True)

    def execute(self, obj):
        data = board_data(obj)
        face = data.board_face
        hole_faces = shapes.drill_faces(data.drills)
        if hole_faces:
            cut = face.cut(hole_faces)
            if cut.Faces:
                face = cut.Faces[0] if len(cut.Faces) == 1 else Part.makeCompound(cut.Faces)
        obj.Shape = face.extrude(V(0, 0, -data.thickness))
        set_if_changed(obj, "OriginOffset", V(data.offset[0], data.offset[1], 0))
        set_if_changed(obj, "PadCountTop", len(data.pads("Top")))
        set_if_changed(obj, "PadCountBottom", len(data.pads("Bottom")))
        set_if_changed(obj, "HoleCount", len(data.holes))
        set_if_changed(obj, "Warnings", list(data.warnings))

    def onDocumentRestored(self, obj):
        self.ensure_properties(obj)


def make_pcb_source(doc, layerset=None, name="PCB", center_on_origin=True):
    """Create a PcbSource from a core.layers.LayerSet (or empty)."""
    obj = doc.addObject("Part::FeaturePython", name)
    PcbSource(obj)
    obj.CenterOnOrigin = center_on_origin
    if layerset is not None:
        apply_layerset(obj, layerset)
    _attach_view(obj, "source")
    return obj


def apply_layerset(obj, layerset):
    for prop, role in FILE_PROPS:
        setattr(obj, prop, layerset.files.get(role, ""))
    if layerset.board_thickness:
        obj.BoardThickness = layerset.board_thickness
    if layerset.project:
        obj.Project = layerset.project
        obj.Label = layerset.project
    first = next(iter(layerset.files.values()), None)
    if first:
        obj.Directory = os.path.dirname(first)


# ----------------------------------------------------------- LayerPreview


def preview_z(role, thickness):
    """Preview height: just above the board top or just below its bottom."""
    order = {"copper": 0.01, "paste": 0.02, "silk": 0.03}[role.split("_")[0]]
    return order if role.endswith("_top") else -thickness - order


class LayerPreview(StatelessProxy):
    """Flat colored preview of one copper/silk/paste layer (not a solid)."""

    TYPE = "StencilLayerPreview"

    def __init__(self, obj):
        obj.Proxy = self
        self.ensure_properties(obj)

    @staticmethod
    def ensure_properties(obj):
        add_property(obj, "App::PropertyString", "Type", "Base", "Object type", LayerPreview.TYPE, mode=2)
        add_property(obj, "App::PropertyLink", "Source", "Preview", "PcbSource providing the file")
        if "Role" not in obj.PropertiesList:
            add_property(obj, "App::PropertyEnumeration", "Role", "Preview", "Layer shown", list(PREVIEW_ROLES))
        add_property(obj, "App::PropertyInteger", "SkippedClear", "Preview",
                     "Clear-polarity features not shown", mode=1, output=True)

    def execute(self, obj):
        src = obj.Source
        if src is None:
            raise ValueError("LayerPreview has no Source")
        path = getattr(src, ROLE_TO_PROP[obj.Role])
        if not _existing(path):
            obj.Shape = Part.Shape()
            return
        comp, skipped = shapes.layer_preview(placed_gerber(path, origin_offset(src)))
        thickness = float(src.BoardThickness.Value)
        comp.translate(V(0, 0, preview_z(obj.Role, thickness)))
        obj.Shape = comp
        set_if_changed(obj, "SkippedClear", skipped)

    def onDocumentRestored(self, obj):
        self.ensure_properties(obj)


def make_layer_preview(doc, source, role):
    name = "Preview_" + "".join(p.capitalize() for p in role.split("_"))
    obj = doc.addObject("Part::FeaturePython", name)
    LayerPreview(obj)
    obj.Source = source
    obj.Role = role
    obj.Label = "%s %s" % (source.Label, layers.ROLE_LABELS[role])
    _attach_view(obj, "preview")
    return obj


def import_directory(doc, path, preview_roles=(), layerset=None, center_on_origin=True):
    """Detect layers in `path` (unless a LayerSet is given), create a PcbSource
    (board centre at the origin unless center_on_origin is False) and the
    requested previews. Returns (source, previews, layerset)."""
    ls = layerset or layers.detect_layers(path)
    src = make_pcb_source(doc, ls, center_on_origin=center_on_origin)
    previews = [make_layer_preview(doc, src, r) for r in preview_roles if ls.files.get(r)]
    return src, previews, ls


def is_type(obj, type_name):
    return obj is not None and getattr(obj, "Type", None) == type_name


def _attach_view(obj, kind):
    if App.GuiUp:
        from ..gui import viewproviders

        viewproviders.attach(obj, kind)
