# Contributing

## Layout

| Path | What | May import FreeCAD? |
|---|---|---|
| `freecad/stencil_workbench/core/` | Gerber/Excellon parsers, layer detection, scaling math, SVG/DXF writers | **no** (pure Python, tested with plain pytest) |
| `freecad/stencil_workbench/fcad/` | document objects (`PcbSource`, `Stencil`, `StencilJig`), Part geometry, exports | `FreeCAD`, `Part`, `Mesh` (no GUI) |
| `freecad/stencil_workbench/gui/` | commands, view providers, task panels | `FreeCADGui`, `PySide` (FreeCAD shim) |
| `tests/test_*.py` | pytest suite for `core/` | no |
| `tests/fc_smoke.py` | headless end-to-end check run by `freecadcmd` | yes |

Keep geometry decisions (what to cut, how much to shrink, which warnings to raise) in `core/` where they can be unit-tested; `fcad/` only turns them into shapes.

## Checks before a pull request

```sh
# pure-Python tests (any Python >= 3.10, only pytest needed)
python3 -m venv .venv && .venv/bin/pip install pytest
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest

# headless FreeCAD end-to-end test (FreeCAD 1.0 or newer)
STENCIL_SMOKE_OUT=/tmp/stencil-smoke freecadcmd tests/fc_smoke.py
```

CI (`.github/workflows/tests.yml`) runs the pytest suite on Python 3.10 to 3.13. It cannot run FreeCAD, so run `tests/fc_smoke.py` locally for any change under `fcad/` or `gui/`.

## Conventions

- Units are millimetres everywhere after parsing.
- Saved documents store the proxy class path (`freecad.stencil_workbench.fcad.stencil.Stencil`, ...): do not rename or move those classes without a compatibility alias.
- Proxies hold no state (`dumps()` returns `None`); everything lives in document properties.
- One milestone or concern per branch and pull request.
