# M11: test coverage wrap-up, README, package metadata

Base: `feat/m10-export`

## What
- README:
  - Feature overview.
  - Install: Mod path lookup (`App.getUserAppDataDir()`, macOS 26.3 `~/Library/Application Support/FreeCAD/v26-3/Mod`), Addon Manager custom repository, dev symlink, `-M`.
  - Quick start covering import, stencil, task panel, jig and export.
  - Defaults table, known limitations, development and license sections.
- `package.xml`: repository/readme URLs now point to `https://github.com/SnakebiteEF2000/freecad-pcb-addon`.
- `tasks/lessons.md`: lessons from this build (profile isolation for FreeCAD runs, `-M`, exit codes, macro names, polygon tolerances, 2D-before-3D booleans, task panel access in tests, branch workflow).
- `tasks/todo.md`: all milestones done.
- `tests/test_gerber.py`: unused loop variable renamed (ruff B007).

The smoke test already covered everything the plan asks for:
- The fixture loaded.
- A stencil in each alignment mode (None, Pocket, Rim, Pins, Pocket + Pins, Bottom with Rim + Pins) and the jig.
- `isValid` and one solid each.
- 116 apertures with openings == apertures, so no merged overlaps.
- STEP/STL/3MF/DXF/SVG exported to `$STENCIL_SMOKE_OUT`.

## Test evidence
- `pytest`: 114 passed. `ast.parse(feature_version=(3, 10))` over all sources passed, and a grep for APIs newer than 3.10 found none, so the CI matrix 3.10 to 3.13 should hold.
- `ruff check --select E,F,W,B` (not configured in the repo, run ad hoc): no pyflakes (F) findings. Remaining: long lines and `zip()` without `strict=`. No style config is enforced, so these are left as they are.
- `fc_smoke.py` (freecadcmd 26.3, isolated profile): SMOKE OK, 65 checks, 0 failed. Stages: layers and geometry, document, stencil, print scaling, alignment, exports, save and reopen.
- `fc_gui_check.py` (offscreen GUI): GUI OK, 35 checks.
