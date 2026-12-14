# M7: print auto-scaling and per-pad report

Base: `feat/m6-stencil`

## What
- `core/scaling.py` (pure Python, tested):
  - printed thickness = layer height x layer count; area scale t_ref/t; linear scale sqrt(t_ref/t); min opening = factor x nozzle; IPC-7525 area ratio area/(perimeter x t).
  - Min-opening rule: an aperture is never shrunk below min(its own width, MinOpening). Narrower pads stay unscaled; both cases are flagged "clamped".
  - `solve_inset`: safeguarded secant/bisection on a decreasing area function, started from a rounded-offset estimate (A - P d + pi d^2). Typically 2 to 4 offset evaluations per pad.
  - Report rows (pad, component, x, y, original area, final area, paste volume % vs. the reference stencil, area ratio, narrowest width, scale, override, warnings), tab-separated lines plus parser, and a warning summary.
- `fcad/stencil.py`:
  - New properties: `StencilType` Printed/Metal, `LayerHeight` 0.1, `LayerCount` 2, `ReferenceThickness` 0.12, `ScalingMode` Area/UniformOffset/None, `NozzleDiameter` 0.4, `MinOpeningFactor` 2, `MinOpening` (computed), `MinAreaRatio` 0.66, `Report`.
  - Printed: `Thickness` is derived and read-only. Metal: editable, defaults to the reference thickness when switching, print settings hidden.
  - Area mode scales about the area centroid, so off-centre pads such as FreePoly keep their place. UniformOffset solves the inset with `makeOffset2D`.
  - `onChanged` is skipped while a document is restoring, so a saved metal thickness is kept on load (checked: the State contains 'Restore' during load).
- README: print properties and report.

## Why
A 0.2 mm printed stencil deposits 1.67 times the paste of the 0.12 mm design thickness. The report shows where volume-matched shrinking works and where nozzle limits or the area ratio prevent it.

## Test evidence
- `pytest`: 106 passed (12 new in `test_scaling.py`: factors, clamping, inset solver shrink/grow/unreachable/call count, circle model, warnings, volume %, report round trip, summary).
- `fc_smoke.py` (FreeCAD 26.3): SMOKE OK, 38 checks. New checks:
  - defaults 0.1 x 2 = 0.2 mm and MinOpening 0.8; 116 report rows.
  - D1 (2.5 x 2.3 mm): Area mode x0.775 gives area x0.600 and volume 100 %; UniformOffset inset 0.274 mm gives area x0.600.
  - U1 0.5 mm QFN pad: left at x1.000, flagged as narrower than 0.8 mm, volume 167 %.
  - Metal: 0.12 mm, no scaling. Printed 0.08 x 3 gives 0.24 mm.
  - Save, reopen and recompute: all proxies restored and valid; a metal thickness of 0.15 is kept.
- Fixture result with defaults: 109 of 116 pads clamped by the 0.8 mm minimum opening, 67 narrower than it. That is the expected outcome for a 0.4 mm nozzle on this board, and the report says so per pad.
