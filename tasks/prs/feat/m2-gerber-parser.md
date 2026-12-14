# M2: pure-Python Gerber RS-274X parser

Base: `feat/m1-scaffold`

## What
- `core/gerber.py`: tokenizer on `%...%` blocks and `*` (not lines), parser and data model.
  - FS (leading/trailing zero omission, absolute/incremental, decimal points), MO MM/IN (everything converted to mm).
  - AD C/R/O/P with holes; AM macros with arithmetic (`+ - x / ()`, unary minus, `$n` variables and `$n=` assignments), primitives 1, 2/20, 21, 22, 4, 5, 7, rotation about the macro origin, exposure on/off.
  - D01/D02/D03, G01/G02/G03, G74 (single quadrant, centre resolved) / G75, G36/G37 regions with several contours, LPD/LPC, SR step-and-repeat, LM/LR/LS on flashes, deprecated G54/G70/G71/G90/G91 and modal coordinate blocks.
  - Attributes do not touch geometry; `TF.FileFunction` is kept for layer detection, `TO.C` labels pads.
  - Unknown commands become `layer.warnings`, never silent.
  - Output: `GerberLayer.features` in file order; `Feature.shapes()` is the aperture image as ordered `(exposure, ring)`; `layer.polygons()` gives `(dark, shapes)` per feature; `layer.pads()` gives `Pad(id, index, feature, clears)` with ids `<ref>#<k>` (or `P<n>`); `extract_outline()` chains centre lines of a profile layer into closed loops (aperture width ignored).
- `core/geometry.py`: ring area/perimeter/centroid, transforms, arcs/circles as inscribed polygons (<= 1 um chord deviation), strokes, segment chaining, convex hull, min caliper width, rectangle clipping, point-in-ring.

## Why
The stencil needs pad-level geometry with identities (for per-pad overrides and the report) and the exact board outline; a self-contained parser keeps that testable without FreeCAD.

## Test evidence
- `pytest`: 58 passed (expressions, formats/units, every standard aperture and macro primitive, strokes, arcs (G74/G75, full circles), regions with polarity, SR, attributes, errors/warnings).
- Fixture (KiCad 10 flarm-bridge): all 9 Gerbers parse with zero warnings; F_Paste has 116 flashes -> 116 pads with unique ids (`U3#1` ...); RoundRect D10 union area 1.1265 mm² within 1 % (grid sampled); FreePoly0 with rotation parameter 90 has the expected bbox and area; B_Paste is empty; Edge_Cuts chains to one loop of 8 segments, 46.60 x 48.55 mm, area within 1e-4 of the analytic value.
- FreeCAD spike (scratch, not committed): all 116 pads fuse to one face each, cut from a plate face gives 116 inner wires and a valid single solid.
