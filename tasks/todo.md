# FreeCAD Solder Stencil Workbench — Plan

## Decisions (2026-12-14)
- Target: FreeCAD 1.0+, Addon Manager workbench (package.xml), PySide shim
- Inputs: F/B.Paste, Edge.Cuts, Excellon drills, copper/silk (preview only)
- Parser: own pure-Python RS-274X + Excellon (no deps)
- Stencil types: 3D-printed and laser/metal
- Alignment: underside pocket, raised rim, pins through drill holes, separate jig
- Export: STEP, STL/3MF, DXF, SVG
- Single board only (no panels) in v1
- Parametric FeaturePython objects (recompute on property change)

## Milestones
- [x] M1 Scaffold: package.xml, workbench, icons, project setup (.gitignore, LICENSE, CONTRIBUTING, CI)
  - Deviation: new-style namespace package `freecad/stencil_workbench/` with `init_gui.py` (FreeCAD loads it as an Ext mod via pkgutil; verified loader source in FreeCAD 26.3) instead of `InitGui.py` + `freecad/stencil/`. Icons live in `freecad/stencil_workbench/resources/icons/` so they ship with the package.
- [x] M2 Gerber parser (pure Python, unit-tested outside FreeCAD): units, FS, ADD C/R/O/P, AM macros, D01/D02/D03, G36/G37 regions, arcs G02/G03 + G75, LPD/LPC, step-repeat
  - `core/gerber.py` + `core/geometry.py`; pads get ids `<ref>#<k>` from %TO.C% (else `P<n>`); arcs become inscribed polygons (<= 1 um chord error)
- [x] M3 Excellon parser: tools, holes, slots, units/zeros
  - `core/excellon.py`; G85 and routed (M15/G01/M16) slots; PTH/NPTH from TF/TA comments or caller default; routed arcs approximated as straight slots (warning)
- [x] M4 Gerber → Part geometry (faces/wires), KiCad job-file / filename auto-detection of layers
  - `core/layers.py` (gbrjob > X2 attribute > filename), `fcad/shapes.py`; `tests/fc_smoke.py` started (run with `freecadcmd -M <repo>`)
- [x] M5 Import command + layer preview (colored, non-solid copper/silk)
  - `fcad/source.py` (PcbSource stores file paths, parse cache by path+mtime; LayerPreview), `gui/task_import.py`, `gui/viewproviders.py`; `tests/fc_gui_check.py` (offscreen GUI)
- [x] M6 Stencil FeaturePython: thickness, border/outer size, corner radius, global aperture offset, per-pad overrides, windowpane splitting, mounting holes, text label
  - `core/apertures.py` (overrides, windowpane grid, plate/holes/label layout), `fcad/stencil.py`; apertures and holes cut in 2D, one extrusion, label cut in 3D; README quick start
- [x] M7 Print auto-scaling: layer height × layer count, reference thickness, volume-matched shrink (area or uniform), min opening = k × nozzle, IPC-7525 area-ratio report
  - `core/scaling.py`; never shrinks an aperture below min(its width, MinOpening) (clamped + flagged); report as tab-separated `Report` lines incl. paste volume %
- [x] M8 Alignment: pocket, rim, pins (pick drill holes), separate jig object
  - `core/alignment.py`, stencil `AlignmentMode` None/Pocket/Rim + `AlignmentPins` (combinable, printed only), `fcad/jig.py` (`StencilJig` linked to the stencil, shares `plate_layout`)
- [x] M9 Task panel UI for all parameters + per-pad warning list
  - `gui/task_stencil.py` (tabs per property group, drill-hole picker, report table with editable overrides, Apply/OK/Cancel in one undo transaction), `Stencil_Edit`, double-click editing
- [x] M10 Export: STEP, STL, 3MF, DXF, SVG
  - `core/writers.py` (own SVG and DXF R12 writers, tested), `fcad/export.py` (STEP, STL/3MF via MeshPart, DXF/SVG layout layers), `Stencil_Export*` commands
- [x] M11 Tests: pytest for parsers/math; freecadcmd smoke test on a sample KiCad Gerber set; README
  - Smoke test covers every alignment mode, the jig, validity/solid count, 116 apertures (no merged overlaps) and all export formats; README features/install/defaults/limitations; package.xml URLs -> freecad-pcb-addon

## Center on origin (`feat/center-origin`, 2026-12-14)
- [x] core: `geometry.centering_offset` (outline bbox centre, else union of all layer extents), `GerberLayer.translated`, `DrillFile.translated`/`bbox` + pytest
- [x] fcad/source.py: `CenterOnOrigin` (new objects on, restored old documents off) and read-only `OriginOffset`; the shift is applied in one place, where layers and drills leave `source.py` (`board_data`, `pad_shapes`, previews), so stencil, jig, pins and exports follow without changes
- [x] gui/task_import.py: "Center board on origin" checkbox (default on)
- [x] fc_smoke: centred on import, flip off (legacy stages run in Gerber coordinates), flip on with every object (bbox shifts by the offset, counts/volumes/report unchanged), centred DXF/STEP, legacy restore default; fc_gui_check: checkbox
- [x] README, PR text `tasks/prs/feat/center-origin.md`
  - Found, not fixed (scaling code is out of scope here): pads exactly as wide as the min opening flip between the two UniformOffset "clamped" warnings with position (width 0.8 +- 1e-14 vs `max_inset` > 0); same result, different wording

## Workflow (2026-12-14)
- One feature branch per milestone, stacked on the previous milestone branch: `feat/m1-scaffold` (from `main`), `feat/m2-gerber-parser`, ... No commits to `main`, no push.
- PR description per branch in `tasks/prs/<branch>.md`.

## Verification
- Parser tests vs. hand-checked KiCad Gerbers
- freecadcmd headless build of stencil from sample, export all formats, check solid validity

## feat/bambu-export (2026-12-14)
Branch `feat/bambu-export` from `main`, one PR (text in `tasks/prs/feat/bambu-export.md`).
- [x] XY compensation: `PrintXYCompensation` (Print group, mm per side, default 0.05, printed only), applied to each final piece after scaling and windowpanes; report metrics (paste %, area ratio, width) stay on the designed opening, new `model_mm2` column = modelled geometry; restored documents get 0.0 so their geometry does not change
- [x] Calibration plate: `core/calibration.py` (layout, measurements -> suggested compensation), `fcad/calibration.py` (`StencilCalibration`, optional link to a stencil whose layer and Bambu settings it uses), `Stencil_CreateCalibration`
- [x] Bambu project export: `core/bambu.py` (find the installed BBL profiles, resolve inherits/include, stencil overrides, raft, build plate, 3MF writer, gcode layer parser), `fcad/bambu.py` (properties group Bambu, mesh, orientation), `Stencil_ExportBambu` for stencils and calibration plates
  - presets are read from the installed Bambu Studio at export time (not bundled: Bambu profiles are AGPL)
  - Pocket/Rim/pins stencils are rotated 180 deg about X so the plate top lies on the bed
  - Cool Plate + PETG: Bambu's presets have no bed temperature (0) -> clear export error
- [x] Tests: pytest (compensation, calibration layout, resolver on a fixture preset tree, 3MF structure, gcode parser), smoke stages, GUI check, `tests/bambu_slice_check.py` (Bambu CLI slice with a scratch `--datadir`)
- [x] README (compensation, calibration procedure, Bambu export, raft trade-off), CONTRIBUTING, lessons
- [x] `core/scaling.max_inset`: insets below 1e-9 mm count as none (pads exactly at the min opening no longer flip between "not inset" and "inset 0.000 mm")
- [x] Verified: pytest, smoke, offscreen GUI, Bambu CLI slices of the smoke exports and of all 48 printer x filament x plate x raft combinations
- [x] Full LGPL-2.1 text in LICENSE (verbatim from gnu.org)
