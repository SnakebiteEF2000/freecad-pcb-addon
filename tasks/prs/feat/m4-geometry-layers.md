# M4: layer auto-detection and Gerber -> Part geometry

Base: `feat/m3-excellon-parser`

## What
- `core/layers.py` (pure Python): `detect_layers(dir_or_file)` -> `LayerSet(files role->path, how, board_thickness, project, warnings)`.
  - Precedence per file: `.gbrjob` FilesAttributes > X2 `TF.FileFunction` inside the file (Gerber `%TF%`, Excellon `; #@! TF`) > file name (KiCad `F_Paste`/`Edge_Cuts`/... and Protel `.gtp/.gbp/.gm1/.gko/...`, `-PTH`/`-NPTH` drills).
  - Board thickness and project name from the job file. Roles: paste, outline, drills (PTH/NPTH/mixed), copper, silk, mask (top/bottom).
- `fcad/shapes.py` (FreeCAD, no GUI): rings -> faces; ordered aperture images -> fused/cut faces; pad shape incl. later clear features; exact line/arc edges for the outline; board face (outer loop minus inner loops); rounded rectangles, drill circles and slots; preview compounds (no booleans) for copper/silk; X mirroring.
- `tests/fc_smoke.py`: headless FreeCAD check, grows with each milestone. Run: `STENCIL_SMOKE_OUT=<dir> freecadcmd -M <repo> tests/fc_smoke.py` (exit code 0/1).

## Why
The import step needs to find the right files without user input but allow overrides; the stencil needs exact pad faces and the exact board outline.

## Test evidence
- `pytest`: 86 passed (17 new layer-detection tests: fixture dir, job-file path, KiCad names without job/X2, Protel extensions, X2 beats filename, FileFunction mapping).
- `fc_smoke.py` on FreeCAD 26.3: SMOKE OK, 8 checks: all fixture layers detected; 116 pads -> 116 single faces; D10 area 1.12574 mm² (analytic 1.12655); board face valid, area within 1e-3 mm² of the analytic value; 214 drill faces; copper preview 1277 faces in 0.4 s; silk preview 1267 faces (168 clear mask-subtraction flashes skipped by design) in 0.4 s.
