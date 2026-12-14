# M5: import command, PcbSource and layer previews

Base: `feat/m4-geometry-layers`

## What
- `fcad/source.py`:
  - `PcbSource` (Part::FeaturePython): file paths per role (`PasteTop`, `Outline`, `DrillPTH`, ...), `BoardThickness`, `Project`; read-only info `PadCountTop/Bottom`, `HoleCount`, `Warnings`. Shape = bare board (top at z = 0, thickness downwards, drill holes cut).
  - `board_data(src)`: the parsed data stencils and jigs use (board face, paste layers, drills, warnings). Falls back to the paste/drill extent + 2 mm if there is no outline (with a warning).
  - Parse cache keyed by path, mtime and size: recompute after re-exporting Gerbers picks up the new files, unchanged files are parsed once.
  - `LayerPreview` (Part::FeaturePython): one copper/silk/paste layer as a flat compound of faces just above the board top / below its bottom; no booleans (clear features are counted, not shown).
  - `import_directory(doc, path, preview_roles, layerset=None)`.
- `fcad/props.py`: idempotent property helper (also used on restore), output-flagged info properties, stateless proxy base.
- `gui/task_import.py`: directory + Detect, editable path per role with file pickers, board thickness, preview checkboxes, status line with detection result and warnings.
- `gui/viewproviders.py`: icons, colors (board green, copper, silk, paste), PcbSource claims its previews as tree children.
- `gui/commands.py`: `Stencil_Import`.
- `tests/fc_gui_check.py`: runs in the FreeCAD GUI with `QT_QPA_PLATFORM=offscreen`, writes results to a file.

## Why
Stencil and jig objects link to one PcbSource; storing paths (not geometry) keeps re-exported Gerbers one recompute away.

## Test evidence
- `pytest`: 86 passed.
- `fc_smoke.py`: SMOKE OK, 17 checks (new: PcbSource valid single solid, 116/0 pads and 214 holes, thickness 1.6 from the job file, no warnings, four previews incl. the empty bottom paste).
- `fc_gui_check.py` (FreeCAD 26.3 GUI, offscreen, isolated `FREECAD_USER_HOME`): GUI OK, 9 checks (workbench registers/activates, `Stencil_Import` registered, import panel detects the fixture, accept creates PCB + 3 previews, view provider attached, previews claimed as children).
