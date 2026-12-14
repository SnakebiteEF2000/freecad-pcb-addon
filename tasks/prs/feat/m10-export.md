# M10: export (STEP, STL, 3MF, DXF, SVG)

Base: `feat/m9-task-panel`

## What
- `core/writers.py` (pure Python, no FreeCAD):
  - `svg()`: mm-sized SVG, one `<g id=LAYER>` per layer, Y flipped so the drawing matches the board view.
  - `dxf_r12()`: AC1009, a layer table with colours, one closed `POLYLINE`/`VERTEX`/`SEQEND` per ring, `$INSUNITS` mm.
  - `read_dxf_polylines()`: a small reader used by the tests.
- `fcad/export.py`:
  - STEP via `Shape.exportStep`.
  - STL and 3MF via `MeshPart.meshFromShape` (linear deflection 0.01 mm, angular 10°) + `Mesh.write`.
  - DXF/SVG from the 2D layout (`build(obj, solids=False)`, which now also returns `plate2d`). Wires are discretized with a 0.002 mm deflection and sorted into `OUTLINE`, `APERTURES`, `HOLES` (mounting), `BOARD` and `LABEL`.
- Commands `Stencil_ExportSTEP/STL/3MF/DXF/SVG` with a save dialog. Mesh and STEP export work for stencils and jigs; DXF/SVG for stencils only.
- README Quick start: export step.

## Why
Printed stencils go to a slicer (STL/3MF). Metal or laser-cut stencils need the 2D cut layout (DXF/SVG). The own writers avoid depending on FreeCAD's DXF importer/exporter preferences or the legacy importer.

## Test evidence
- `pytest`: 114 passed. The 3 new writer tests cover:
  - SVG parses as XML, has the right size and viewBox and the Y flip, and skips empty layers.
  - DXF has valid group-code pairs and reads back exactly.
  - Empty input.
- `fc_smoke.py` (FreeCAD 26.3): SMOKE OK, 65 checks. New:
  - STEP, STL and 3MF for the plain stencil, the pocket+pins stencil and the jig. STEP reads back as one valid solid with the same volume; meshes read back closed and manifold.
  - DXF layers: 1 outline, 116 openings, 4 holes, 1 board, 29 label loops.
  - SVG groups match the DXF.
  - FreeCAD's own `importDXF` reads the DXF (157 objects).
- `fc_gui_check.py`: GUI OK, 35 checks. All export commands run with a stubbed save dialog and write files; DXF/SVG commands are inactive for a jig.
- Rendered the exported SVG (qlmanage thumbnail) and checked it visually: plate, openings, holes, board outline and label are where they should be.
