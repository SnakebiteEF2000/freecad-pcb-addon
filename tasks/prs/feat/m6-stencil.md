# M6: parametric Stencil object

Base: `feat/m5-import`

## What
- `core/apertures.py` (pure Python, tested): per-pad overrides (`PAD=off`, `PAD=<offset mm>`, component-wide `U1=...`, exact pad id wins), windowpane grid (explicit or automatic from a max pane size) and web strips, plate rectangle (border or fixed size centred on the board, enlarged with a warning if too small), corner mounting holes (dropped with a warning if they would hit the board), label slot (border band below/above the board, between the holes), label placeholders `{project} {side} {thickness}`.
- `fcad/stencil.py`: `Stencil` Part::FeaturePython linked to a PcbSource.
  - Properties: Side (Top/Bottom, bottom mirrored about the board centre), Thickness, SizeMode/Border/OuterSizeX/Y/CornerRadius, GlobalApertureOffset, PadOverrides, Windowpane* (enable, min area, web width, grid X/Y, max pane), MountingHoles/Diameter/Inset, LabelText/Size/Depth/Font.
  - Read-only results: PadCount, ApertureCount, OpeningCount (overlaps merged), Warnings.
  - `build(obj, solids=True)` returns a `StencilBuild` (2D outer face, aperture faces, holes, label faces, per-pad rows, warnings, shape). Apertures and mounting holes are cut from the plate face in one 2D boolean, then extruded once; the label is engraved with a 3D cut limited to 80 % of the plate.
  - Pad faces are cached per paste file (path + mtime), so property changes recompute in ~2.4 s on the fixture.
- `fcad/source.py`: cached `pad_shapes(src, side)`.
- GUI: `Stencil_Create` command (selected or only PCB source), stencil view provider.
- README: install note and quick start (import fixture, create stencil, adjust, export via File → Export).

## Why
This is the first end-to-end stencil; scaling (M7) and alignment (M8) plug into `build()`.

## Test evidence
- `pytest`: 94 passed (8 new in `test_apertures.py`).
- `fc_smoke.py` (FreeCAD 26.3): SMOKE OK, 27 checks. New: top stencil is one valid solid; 116 pads -> 116 apertures -> 116 openings (no overlaps merged); top face has 116 apertures + 4 mounting holes besides the label; label engraved; overrides disable 3 pads (113 apertures); windowpanes split the large pads (124 apertures); fixed size 120 x 100 exact; bottom stencil with the empty B_Paste builds with 0 apertures and a warning. Failure path checked: exit code 1 when a check fails.
- `fc_gui_check.py` (offscreen GUI): GUI OK, 12 checks incl. `Stencil_Create` on the selected PCB.
