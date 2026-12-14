# M1: workbench scaffold and project setup

Base: `main`

## What
- `package.xml` (FreeCAD Addon Manager metadata, format 1): one workbench `StencilWorkbench`, `freecadmin` 1.0.0, LGPL-2.1-or-later.
- New-style namespace package `freecad/stencil_workbench/`:
  - `__init__.py`: version and icon paths, no FreeCAD import (it is imported by FreeCAD's App init and by pytest).
  - `init_gui.py`: registers the workbench; commands are loaded lazily from `gui/commands.py` (empty in M1).
  - `core/`, `fcad/`, `gui/` subpackages with the import rules from `CONTRIBUTING.md`.
  - `resources/icons/*.svg`: workbench, import, PCB source, stencil, edit, jig and five export icons.
- Project setup: `.gitignore`, `LICENSE` (LGPL-2.1-or-later placeholder notice, full text still to paste), `CONTRIBUTING.md`, `pytest.ini` (no cache dir), `.github/workflows/tests.yml` (pytest on Python 3.10–3.13, pure-Python core only).

## Why
FreeCAD 26.3's loader (read from the bundled `FreeCADGuiInit`/`FreeCADInit` sources) imports `freecad.<name>.init_gui` for every `freecad.*` package found on `sys.path`, and reads `package.xml` two directories above the package. This avoids exec'ing an `InitGui.py` and keeps the core importable outside FreeCAD.

## Test evidence
- `pytest`: 3 passed (package imports without FreeCAD, every `core` module imports without FreeCAD, package.xml version/classname/icons consistent).
- GUI load check, isolated from the real FreeCAD profile:
  `FREECAD_USER_HOME=<scratch> QT_QPA_PLATFORM=offscreen freecad -M <repo> guicheck.py` → `StencilWorkbench` listed and activated, no errors.

## To check before merge
- `package.xml` maintainer and repository URL are placeholders (`SnakebiteEF2000`, `github.com/SnakebiteEF2000/freecad-solder-stencil-plugin`): adjust once the remote exists.
- `LICENSE` needs the full LGPL-2.1 text.
