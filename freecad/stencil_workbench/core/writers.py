# SPDX-License-Identifier: LGPL-2.1-or-later
"""Minimal 2D writers (no FreeCAD): SVG and DXF R12 from named layers of
closed rings in millimetres. Laser cutters and CAM tools read both."""

from __future__ import annotations

from xml.sax.saxutils import quoteattr

from . import geometry as g

# layer -> (DXF ACI color, SVG stroke color)
LAYER_STYLES = {
    "OUTLINE": (7, "#000000"),
    "APERTURES": (1, "#d00000"),
    "HOLES": (5, "#0040d0"),
    "BOARD": (3, "#008000"),
    "LABEL": (6, "#a000a0"),
}
DEFAULT_STYLE = (7, "#000000")


def _layers_bbox(layers):
    box = None
    for rings in layers.values():
        for ring in rings:
            box = g.bbox_union(box, g.bbox(ring))
    return box


def _fmt(v):
    s = "%.4f" % v
    s = s.rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def svg(layers, margin=1.0, stroke_width=0.05, title=None):
    """SVG document (width/height in mm, 1 user unit = 1 mm, Y up as in the
    Gerber files). `layers` maps layer name -> list of rings; empty layers are
    skipped. Each layer is a <g> with id = layer name."""
    box = _layers_bbox(layers) or (0.0, 0.0, 1.0, 1.0)
    x0, y0 = box[0] - margin, box[1] - margin
    w = box[2] - box[0] + 2 * margin
    h = box[3] - box[1] + 2 * margin
    out = [
        '<?xml version="1.0" encoding="UTF-8" standalone="no"?>',
        '<svg xmlns="http://www.w3.org/2000/svg" version="1.1" width="%smm" height="%smm" viewBox="0 0 %s %s">'
        % (_fmt(w), _fmt(h), _fmt(w), _fmt(h)),
    ]
    if title:
        out.append("  <title>%s</title>" % quoteattr(title)[1:-1])
    for name, rings in layers.items():
        if not rings:
            continue
        color = LAYER_STYLES.get(name, DEFAULT_STYLE)[1]
        out.append(
            '  <g id=%s fill="none" stroke="%s" stroke-width="%s" stroke-linejoin="round">'
            % (quoteattr(name), color, _fmt(stroke_width))
        )
        for ring in rings:
            pts = " L ".join("%s,%s" % (_fmt(x - x0), _fmt(h - (y - y0))) for x, y in ring)
            out.append('    <path d="M %s Z"/>' % pts)
        out.append("  </g>")
    out.append("</svg>")
    return "\n".join(out) + "\n"


def dxf_r12(layers):
    """DXF R12 (AC1009) text: one closed POLYLINE per ring on its layer, mm
    units. Readable by AutoCAD, LibreCAD, Inkscape, LightBurn and FreeCAD."""
    names = [n for n, rings in layers.items() if rings] or ["0"]
    lines = []

    def emit(code, value):
        lines.append("%3d" % code)
        lines.append(str(value))

    emit(0, "SECTION")
    emit(2, "HEADER")
    emit(9, "$ACADVER")
    emit(1, "AC1009")
    emit(9, "$INSUNITS")
    emit(70, 4)  # millimetres
    emit(9, "$MEASUREMENT")
    emit(70, 1)  # metric
    emit(0, "ENDSEC")

    emit(0, "SECTION")
    emit(2, "TABLES")
    emit(0, "TABLE")
    emit(2, "LTYPE")
    emit(70, 1)
    emit(0, "LTYPE")
    emit(2, "CONTINUOUS")
    emit(70, 0)
    emit(3, "Solid line")
    emit(72, 65)
    emit(73, 0)
    emit(40, "0.0")
    emit(0, "ENDTAB")
    emit(0, "TABLE")
    emit(2, "LAYER")
    emit(70, len(names))
    for name in names:
        emit(0, "LAYER")
        emit(2, name)
        emit(70, 0)
        emit(62, LAYER_STYLES.get(name, DEFAULT_STYLE)[0])
        emit(6, "CONTINUOUS")
    emit(0, "ENDTAB")
    emit(0, "ENDSEC")

    emit(0, "SECTION")
    emit(2, "BLOCKS")
    emit(0, "ENDSEC")

    emit(0, "SECTION")
    emit(2, "ENTITIES")
    for name, rings in layers.items():
        for ring in rings:
            if len(ring) < 2:
                continue
            emit(0, "POLYLINE")
            emit(8, name)
            emit(66, 1)
            emit(10, "0.0")
            emit(20, "0.0")
            emit(30, "0.0")
            emit(70, 1)  # closed
            for x, y in ring:
                emit(0, "VERTEX")
                emit(8, name)
                emit(10, _fmt(x))
                emit(20, _fmt(y))
                emit(30, "0.0")
            emit(0, "SEQEND")
            emit(8, name)
    emit(0, "ENDSEC")
    emit(0, "EOF")
    return "\n".join(lines) + "\n"


def read_dxf_polylines(text):
    """Tiny reader for the files dxf_r12 writes (used by tests): returns
    {layer: [ring, ...]}."""
    tokens = text.splitlines()
    pairs = [(int(tokens[i].strip()), tokens[i + 1].strip()) for i in range(0, len(tokens) - 1, 2)]
    result = {}
    ring = None
    layer = None
    pending = {}
    in_vertex = False
    for code, value in pairs:
        if code == 0:
            if in_vertex and ring is not None:
                ring.append((float(pending[10]), float(pending[20])))
            in_vertex = False
            pending = {}
            if value == "POLYLINE":
                ring = []
                layer = None
            elif value == "VERTEX":
                in_vertex = True
            elif value == "SEQEND" and ring is not None:
                result.setdefault(layer, []).append(ring)
                ring = None
            continue
        if code == 8 and ring is not None and not in_vertex and layer is None:
            layer = value
        pending[code] = value
    return result
