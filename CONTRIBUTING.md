# Contributing

## Layout

| Path | What | May import FreeCAD? |
|---|---|---|
| `freecad/stencil_workbench/core/` | Gerber/Excellon parsers, layer detection, scaling math, calibration layout, SVG/DXF writers, Bambu Studio presets and project writer | **no** (pure Python, tested with plain pytest) |
| `freecad/stencil_workbench/fcad/` | document objects (`PcbSource`, `Stencil`, `StencilJig`, `StencilCalibration`), Part geometry, exports | `FreeCAD`, `Part`, `Mesh` (no GUI) |
| `freecad/stencil_workbench/gui/` | commands, view providers, task panels | `FreeCADGui`, `PySide` (FreeCAD shim) |
| `tests/test_*.py` | pytest suite for `core/` | no |
| `tests/fc_smoke.py` | headless end-to-end check run by `freecadcmd` | yes |
| `tests/fc_gui_check.py` | workbench, commands and task panels, run by the FreeCAD GUI (offscreen) | yes |
| `tests/bambu_slice_check.py` | slices the Bambu projects the smoke test wrote with the Bambu Studio command line | no (needs Bambu Studio) |
| `tests/fixtures/bambu-profiles/` | hand-written miniature of Bambu Studio's preset layout for `tests/test_bambu.py` | |

Keep geometry decisions (what to cut, how much to shrink, which warnings to raise) in `core/` where they can be unit-tested; `fcad/` only turns them into shapes.

## Checks before a pull request

```sh
# pure-Python tests (any Python >= 3.10, only pytest needed)
python3 -m venv .venv && .venv/bin/pip install pytest
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest

# headless FreeCAD end-to-end test (FreeCAD 1.0 or newer); -M loads the addon from the checkout,
# FREECAD_USER_HOME keeps your real FreeCAD profile untouched
FREECAD_USER_HOME=/tmp/fc-home STENCIL_SMOKE_OUT=/tmp/stencil-smoke \
    freecadcmd -M "$PWD" tests/fc_smoke.py

# GUI check without a window; FREECAD_USER_HOME keeps your real FreeCAD profile untouched
FREECAD_USER_HOME=/tmp/fc-home QT_QPA_PLATFORM=offscreen STENCIL_GUI_OUT=/tmp/gui.txt \
    freecad -M "$PWD" tests/fc_gui_check.py; cat /tmp/gui.txt

# slice the Bambu Studio projects the smoke test exported (needs Bambu Studio; it runs with a
# scratch --datadir, so Bambu Studio's own settings stay untouched)
python3 tests/bambu_slice_check.py /tmp/stencil-smoke/bambu_manifest.json
```

The smoke test's Bambu stage and `tests/test_bambu.py::test_installed_profiles` use the installed Bambu Studio presets and are skipped without them. The rest of `tests/test_bambu.py` uses the fixture presets.

On macOS the binaries are `/Applications/FreeCAD.app/Contents/Resources/bin/freecadcmd` and `.../bin/freecad`.

CI (`.github/workflows/tests.yml`) runs the pytest suite on Python 3.10 to 3.13. It cannot run FreeCAD, so run `tests/fc_smoke.py` (and `tests/fc_gui_check.py` for `gui/`) locally for any change under `fcad/` or `gui/`.

## Conventions

- Units are millimetres everywhere after parsing.
- Saved documents store the proxy class path (`freecad.stencil_workbench.fcad.stencil.Stencil`, ...): do not rename or move those classes without a compatibility alias.
- Proxies hold no state (`dumps()` returns `None`); everything lives in document properties.
- One milestone or concern per branch and pull request.
