# SPDX-License-Identifier: LGPL-2.1-or-later
"""XY calibration plate (Part::FeaturePython): a plate as thick as the
stencil with slots, square and round holes of labelled nominal widths (see
core/calibration.py). Linked to a stencil, it uses that stencil's layer
height, layer count and Bambu settings, so it prints like the stencil."""

from __future__ import annotations

import os

import FreeCAD as App
import Part

from ..core import calibration as cal
from ..core import scaling as sc
from . import bambu, shapes, stencil
from .props import StatelessProxy, add_property, set_if_changed

V = App.Vector
PLATE_CORNER = 1.0
LINKED = ("LayerHeight", "LayerCount")  # taken from the linked stencil


def _value(q):
    return float(q.Value) if hasattr(q, "Value") else float(q)


def layer_settings(obj):
    """(layer height, layer count) from the linked stencil or the plate."""
    src = bambu.settings_source(obj)
    return _value(src.LayerHeight), int(src.LayerCount)


def feature_face(f):
    if f.kind == "round":
        return shapes.circle_face(f.x, f.y, f.w)
    return shapes.rect_face(f.x - f.w / 2.0, f.y - f.h / 2.0, f.x + f.w / 2.0, f.y + f.h / 2.0)


def text_compound(text, font, size, x, y, max_width):
    """Text faces centred on (x, y), shrunk to max_width if needed."""
    faces = stencil.text_faces(text, font, size)
    if not faces:
        return None
    comp = Part.makeCompound(faces)
    bb = comp.BoundBox
    if bb.XLength > max_width > 0:
        comp.scale(max_width / bb.XLength, V(bb.XMin, bb.YMin, 0))
        bb = comp.BoundBox
    comp.translate(V(x - (bb.XMin + bb.XMax) / 2.0, y - (bb.YMin + bb.YMax) / 2.0, 0))
    return comp


def build(obj):
    """Returns (shape, thickness, feature count, warnings)."""
    warnings = []
    src = bambu.settings_source(obj)
    if src is not obj and getattr(src, "StencilType", "Printed") != "Printed":
        warnings.append("the linked stencil is not a printed stencil; its layer settings are used anyway")
    layer_height, layer_count = layer_settings(obj)
    thickness = sc.printed_thickness(layer_height, layer_count)
    widths = cal.nominal_widths(_value(obj.MinWidth), _value(obj.MaxWidth), _value(obj.WidthStep))
    comp = _value(obj.PrintXYCompensation)
    unit = cal.label_unit(widths)
    title = "t%.2f c%+.2f  x%gmm" % (thickness, comp, unit)
    lay = cal.layout(widths, _value(obj.SlotLength), _value(obj.LabelSize), title=title)

    plate = shapes.rect_face(*lay.plate, radius=PLATE_CORNER)
    holes = []
    for f in lay.features:
        face = stencil.offset_shape(feature_face(f), comp)
        if face is None:
            warnings.append("%s %g mm vanished with PrintXYCompensation %.3f" % (f.kind, f.nominal, comp))
            continue
        holes.append(face)
    body = plate.cut(holes).extrude(V(0, 0, thickness))

    font = obj.LabelFont or stencil.default_font()
    if not font or not os.path.isfile(font):
        warnings.append("labels skipped: no font file found (set LabelFont)")
    else:
        depth = min(_value(obj.LabelDepth), 0.8 * thickness)
        tools = []
        for t in lay.texts:
            try:
                comp_text = text_compound(t.text, font, t.size, t.x, t.y, t.max_width)
            except Exception as exc:  # bad font file
                warnings.append("label %r skipped: %s" % (t.text, exc))
                continue
            if comp_text is None:
                continue
            for face in comp_text.Faces:
                tools.append(face.translated(V(0, 0, thickness - depth)).extrude(V(0, 0, depth + 1.0)))
        if tools:
            body = body.cut(tools)
    if len(body.Solids) != 1:
        warnings.append("calibration plate has %d solids" % len(body.Solids))
    return body, thickness, len(holes), warnings


class StencilCalibration(StatelessProxy):
    TYPE = "StencilCalibration"

    def __init__(self, obj):
        obj.Proxy = self
        self.ensure_properties(obj)

    @staticmethod
    def ensure_properties(obj):
        a = add_property
        g = "Calibration"
        a(obj, "App::PropertyString", "Type", "Base", "Object type", StencilCalibration.TYPE, mode=2)
        a(obj, "App::PropertyLink", "Stencil", g,
          "Printed stencil whose LayerHeight, LayerCount and Bambu settings the plate uses (empty: its own)")
        a(obj, "App::PropertyLength", "LayerHeight", g, "Print layer height", sc.DEFAULT_LAYER_HEIGHT)
        a(obj, "App::PropertyInteger", "LayerCount", g, "Number of layers in the plate", sc.DEFAULT_LAYER_COUNT)
        a(obj, "App::PropertyLength", "Thickness", g, "Plate thickness = layer height x layer count",
          mode=1, output=True)
        a(obj, "App::PropertyLength", "MinWidth", g, "Narrowest test opening", cal.DEFAULT_MIN_WIDTH)
        a(obj, "App::PropertyLength", "MaxWidth", g, "Widest test opening", cal.DEFAULT_MAX_WIDTH)
        a(obj, "App::PropertyLength", "WidthStep", g, "Width step between columns", cal.DEFAULT_WIDTH_STEP)
        a(obj, "App::PropertyLength", "SlotLength", g, "Slot length", cal.DEFAULT_SLOT_LENGTH)
        a(obj, "App::PropertyDistance", "PrintXYCompensation", g,
          "Offset per side of the test openings: 0 for the first print, the stencil's value for a check print",
          0.0)
        a(obj, "App::PropertyLength", "LabelSize", g, "Engraved digit height", cal.DEFAULT_LABEL_SIZE)
        a(obj, "App::PropertyLength", "LabelDepth", g, "Engraving depth (at most 80 % of the plate)", 0.1)
        a(obj, "App::PropertyFile", "LabelFont", g, "TrueType font (empty = bundled default)", "")
        a(obj, "App::PropertyStringList", "Measurements", "Measurements",
          "Measured openings, one per line: nominal=measured in mm (e.g. 0.6=0.48); leave out closed ones")
        a(obj, "App::PropertyDistance", "SuggestedCompensation", "Measurements",
          "PrintXYCompensation for the stencil from the measurements (0 without measurements)",
          mode=1, output=True)
        a(obj, "App::PropertyInteger", "FeatureCount", "Result", "Test openings cut", mode=1, output=True)
        a(obj, "App::PropertyStringList", "Warnings", "Result", "Build warnings", mode=1, output=True)
        bambu.ensure_properties(obj)
        StencilCalibration.update_modes(obj)

    @staticmethod
    def update_modes(obj):
        """A linked stencil's layer and Bambu settings replace the plate's own."""
        if "Stencil" not in obj.PropertiesList:
            return
        linked = obj.Stencil is not None
        for name in LINKED:
            if name in obj.PropertiesList:
                obj.setEditorMode(name, 2 if linked else 0)
        bambu.set_modes(obj, hidden=linked)

    def onChanged(self, obj, prop):
        if "Restore" in obj.State:
            return
        if prop in ("Stencil", "UseRaft"):
            StencilCalibration.update_modes(obj)

    def execute(self, obj):
        shape, thickness, count, warnings = build(obj)
        pairs, errors = cal.parse_measurements(list(obj.Measurements))
        warnings.extend(errors)
        suggested = cal.suggest_compensation(pairs, _value(obj.PrintXYCompensation))
        obj.Shape = shape
        set_if_changed(obj, "Thickness", thickness)
        set_if_changed(obj, "FeatureCount", count)
        set_if_changed(obj, "SuggestedCompensation", 0.0 if suggested is None else round(suggested, 4))
        set_if_changed(obj, "Warnings", warnings)

    def onDocumentRestored(self, obj):
        self.ensure_properties(obj)


def make_calibration(doc, stencil_obj=None, name="StencilCalibration"):
    """New calibration plate, linked to `stencil_obj` if given."""
    obj = doc.addObject("Part::FeaturePython", name)
    StencilCalibration(obj)
    if stencil_obj is not None:
        obj.Stencil = stencil_obj
        obj.Label = "%s XY calibration" % stencil_obj.Label
    else:
        obj.Label = "XY calibration"
    if App.GuiUp:
        from ..gui import viewproviders

        viewproviders.attach(obj, "calibration")
    return obj
