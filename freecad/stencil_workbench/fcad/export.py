# SPDX-License-Identifier: LGPL-2.1-or-later
"""Exports: STEP (B-rep), STL and 3MF (meshes) for stencils and jigs; DXF
and SVG of the stencil's 2D cut layout (plate outline, openings, mounting
holes, board outline for reference, label outlines)."""

from __future__ import annotations

import math

import MeshPart

from ..core import writers
from . import stencil

MESH_LINEAR_DEFLECTION = 0.01  # mm
MESH_ANGULAR_DEFLECTION = math.radians(10)
CURVE_DEFLECTION = 0.002  # mm, arcs -> polylines in DXF/SVG

FORMATS = ("STEP", "STL", "3MF", "DXF", "SVG")
EXTENSIONS = {"STEP": ".step", "STL": ".stl", "3MF": ".3mf", "DXF": ".dxf", "SVG": ".svg"}


def _solid_shape(obj):
    shape = obj.Shape
    if shape.isNull() or not shape.Solids:
        raise ValueError("%s has no solid to export (recompute it first)" % obj.Label)
    return shape


def export_step(obj, path):
    _solid_shape(obj).exportStep(path)
    return path


def mesh_of(obj):
    return MeshPart.meshFromShape(
        Shape=_solid_shape(obj),
        LinearDeflection=MESH_LINEAR_DEFLECTION,
        AngularDeflection=MESH_ANGULAR_DEFLECTION,
        Relative=False,
    )


def export_stl(obj, path):
    mesh_of(obj).write(path)
    return path


def export_3mf(obj, path):
    mesh_of(obj).write(path)
    return path


def wire_ring(wire, deflection=CURVE_DEFLECTION):
    pts = wire.discretize(Deflection=deflection)
    ring = [(p.x, p.y) for p in pts]
    if len(ring) > 1 and abs(ring[0][0] - ring[-1][0]) < 1e-9 and abs(ring[0][1] - ring[-1][1]) < 1e-9:
        ring.pop()
    return ring


def layout_layers(obj):
    """Named ring layers of a stencil's 2D layout (as seen from its top)."""
    if getattr(obj, "Type", "") != stencil.Stencil.TYPE:
        raise ValueError("DXF/SVG export needs a Stencil object")
    b = stencil.build(obj, solids=False)
    holes = b.holes
    outline, openings, mounting = [], [], []
    for face in b.plate2d.Faces:
        outline.append(wire_ring(face.OuterWire))
        for w in face.Wires:
            if w.isSame(face.OuterWire):
                continue
            bb = w.BoundBox
            is_hole = any(
                abs(bb.Center.x - x) < 1e-3 and abs(bb.Center.y - y) < 1e-3 and abs(bb.XLength - d) < 1e-3
                for x, y, d in holes
            )
            (mounting if is_hole else openings).append(wire_ring(w))
    label = [wire_ring(w) for f in b.label_faces for w in f.Wires]
    return {
        "OUTLINE": outline,
        "APERTURES": openings,
        "HOLES": mounting,
        "BOARD": [wire_ring(b.board_face.OuterWire)],
        "LABEL": label,
    }


def export_dxf(obj, path):
    with open(path, "w", encoding="ascii") as fh:
        fh.write(writers.dxf_r12(layout_layers(obj)))
    return path


def export_svg(obj, path):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(writers.svg(layout_layers(obj), title=obj.Label))
    return path


EXPORTERS = {
    "STEP": export_step,
    "STL": export_stl,
    "3MF": export_3mf,
    "DXF": export_dxf,
    "SVG": export_svg,
}


def export(obj, fmt, path):
    return EXPORTERS[fmt](obj, path)
