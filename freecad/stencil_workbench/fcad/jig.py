# SPDX-License-Identifier: LGPL-2.1-or-later
"""Printing jig: a carrier plate with a board-shaped pocket so the PCB sits
flush with the jig top (z = 0), plus pins (or holes for dowels) at the
stencil's mounting holes. Linked to a Stencil, whose layout it shares."""

from __future__ import annotations

import FreeCAD as App

from ..core import alignment as al
from . import shapes, source, stencil
from .props import StatelessProxy, add_property, set_if_changed

V = App.Vector
MIN_FLOOR = 0.6  # thinnest jig floor under the pocket
RELIEF_EXTRA = 1.0  # relief hole diameter over the stencil peg diameter


def build(obj):
    """Returns (shape, warnings)."""
    st = obj.Stencil
    if st is None or not source.is_type(st, stencil.Stencil.TYPE):
        raise ValueError("StencilJig needs a linked Stencil")
    if st.Source is None:
        raise ValueError("the linked Stencil has no Source")
    data = source.board_data(st.Source)
    layout = stencil.plate_layout(st, data)
    warnings = list(layout.warnings)
    v = stencil._value
    thickness = v(obj.Thickness)
    depth = v(obj.PocketDepth)
    if thickness < depth + MIN_FLOOR:
        thickness = depth + MIN_FLOOR
        warnings.append("jig thickness raised to %.2f mm (pocket %.2f + floor %.2f)" % (thickness, depth, MIN_FLOOR))
    if st.AlignmentMode != "None":
        warnings.append("the stencil's %s sits below its plate and collides with the jig; "
                        "use AlignmentMode None with a jig" % st.AlignmentMode.lower())

    base = layout.outer_face.translated(V(0, 0, -thickness)).extrude(V(0, 0, thickness))
    pocket = stencil.board_offset_face(layout.board_face, v(obj.PocketClearance))
    tools = [pocket.translated(V(0, 0, -depth)).extrude(V(0, 0, depth + 1.0))]

    style = obj.PinStyle
    if style != "None" and not layout.holes:
        warnings.append("no pins/holes: the stencil has no mounting holes (enable MountingHoles)")
    pins = []
    for x, y, d in layout.holes:
        if style == "Holes":
            tools.append(shapes.circle_face(x, y, d, -thickness - 1.0).extrude(V(0, 0, thickness + 2.0)))
        elif style == "Pins":
            pd = al.peg_diameter(d, v(obj.PinClearance))
            if pd is None:
                warnings.append("jig pin skipped: mounting hole %.2f mm too small" % d)
                continue
            pins.append(shapes.circle_face(x, y, pd).extrude(V(0, 0, v(obj.PinHeight))))
    if obj.ReliefHoles and st.AlignmentPins:
        pegs, _ = stencil.alignment_pins(st, data, layout)
        for x, y, pd, _ in pegs:
            tools.append(shapes.circle_face(x, y, pd + RELIEF_EXTRA, -thickness - 1.0).extrude(V(0, 0, thickness + 2.0)))
    shape = base.cut(tools)
    if pins:
        shape = shape.fuse(pins)
    if len(shape.Solids) != 1:
        warnings.append("jig has %d solids" % len(shape.Solids))
    return shape, warnings


class StencilJig(StatelessProxy):
    TYPE = "StencilJig"

    def __init__(self, obj):
        obj.Proxy = self
        self.ensure_properties(obj)

    @staticmethod
    def ensure_properties(obj):
        a = add_property
        a(obj, "App::PropertyString", "Type", "Base", "Object type", StencilJig.TYPE, mode=2)
        a(obj, "App::PropertyLink", "Stencil", "Jig", "Stencil whose outline and mounting holes the jig follows")
        a(obj, "App::PropertyLength", "Thickness", "Jig", "Jig plate thickness (top at the board top, z = 0)", 3.6)
        a(obj, "App::PropertyLength", "PocketDepth", "Jig", "Board pocket depth (board thickness: board flush)", 1.6)
        a(obj, "App::PropertyLength", "PocketClearance", "Jig", "Gap between board edge and pocket wall", 0.1)
        if "PinStyle" not in obj.PropertiesList:
            a(obj, "App::PropertyEnumeration", "PinStyle", "Jig",
              "Pins: pegs through the stencil mounting holes; Holes: holes for dowel pins; None",
              list(al.JIG_PIN_STYLES))
        a(obj, "App::PropertyLength", "PinHeight", "Jig", "Pin height above the jig top", 3.0)
        a(obj, "App::PropertyLength", "PinClearance", "Jig", "Pin clearance per side in the mounting holes", 0.1)
        a(obj, "App::PropertyBool", "ReliefHoles", "Jig",
          "Holes under the stencil's alignment pegs (if it has any)", True)
        a(obj, "App::PropertyStringList", "Warnings", "Result", "Build warnings", mode=1, output=True)

    def execute(self, obj):
        shape, warnings = build(obj)
        obj.Shape = shape
        set_if_changed(obj, "Warnings", warnings)

    def onDocumentRestored(self, obj):
        self.ensure_properties(obj)


def make_jig(doc, stencil_obj, name="StencilJig"):
    obj = doc.addObject("Part::FeaturePython", name)
    StencilJig(obj)
    obj.Stencil = stencil_obj
    board = stencil._value(stencil_obj.Source.BoardThickness) if stencil_obj.Source else 1.6
    obj.PocketDepth = board
    obj.Thickness = board + 2.0
    obj.Label = "%s jig" % stencil_obj.Label
    if App.GuiUp:
        from ..gui import viewproviders

        viewproviders.attach(obj, "jig")
    return obj
