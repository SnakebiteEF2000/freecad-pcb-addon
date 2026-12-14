# M8: alignment (pocket, rim, pins) and printing jig

Base: `feat/m7-print-scaling`

## What
- `core/alignment.py` (pure Python, tested): peg diameter from hole and clearance, automatic pin holes (the two farthest-apart NPTH holes >= 1 mm, else any holes >= 1 mm), index validation, hole descriptions.
- `fcad/stencil.py`:
  - `plate_layout()`: plate outline, mirrored board and mounting holes in one place, shared with the jig.
  - Alignment properties, combinable:
    - `AlignmentMode` None/Pocket/Rim.
    - Pocket: frame below the plate with a recess shaped like the board outline + `PocketClearance` (0.1); `PocketDepth` defaults to the board thickness, so the frame is flush with the PCB bottom.
    - Rim: walls `RimWidth` wide and `RimHeight` high around the outline + `RimClearance`, clipped to the plate.
    - `AlignmentPins` + `PinHoles` (indices, empty = automatic), `PinClearance`, `PinLength`; result `PinHolesUsed`. Pegs that would block an aperture are skipped with a warning.
  - Underside solids are fused once to the extruded plate. Metal stencils ignore alignment, with a warning.
  - Warnings: pocket deeper than the board, rim taller than the board, rim clipped by the plate.
- `fcad/jig.py`: `StencilJig` linked to a stencil.
  - Plate with the stencil's outline, top at z = 0, so the PCB in its pocket sits flush.
  - `PinStyle` Pins (pegs through the stencil mounting holes) / Holes (for dowels) / None.
  - Relief holes under the stencil's alignment pegs.
  - Floor at least 0.6 mm thick.
  - Warns when the stencil has a pocket or rim (they would collide) or has no mounting holes.
- GUI: `Stencil_CreateJig` command, jig view provider. README: alignment and jig steps.

## Test evidence
- `pytest`: 110 passed (4 new: peg size, auto selection on the fixture is H1 + the far J2 peg, PTH fallback, index validation).
- `fc_smoke.py` (FreeCAD 26.3): SMOKE OK, 53 checks. New:
  - Pocket: one valid solid, z min -1.6, recess empty, frame solid, clearance gap open, 116 apertures.
  - Rim: wall present at the board edge, open inside and outside.
  - Auto pins: holes 210 (H1, 3.2) and 213 (J2 peg, 3.3); peg present in the hole with clearance.
  - Pocket + pins [210, 211].
  - Jig: one valid solid, 1.6 mm pocket, floor, pins up to z 3.0 in the mounting holes, relief hole under the stencil peg, no warnings.
  - Bottom stencil: rim and a mirrored peg (x 117.8 -> 128.8).
  - Save, reopen and recompute: all 12 objects valid.
- `fc_gui_check.py` (offscreen GUI): GUI OK, 14 checks, including `Stencil_CreateJig`.
