# M3: pure-Python Excellon parser

Base: `feat/m2-gerber-parser`

## What
- `core/excellon.py`: `parse_excellon(text, plated=None)` -> `DrillFile(holes, slots, tools, warnings, plated, units)`, all in mm.
  - Header: M48 ... `%`/M95, METRIC/INCH with `,LZ`/`,TZ` and `,000.000`, M71/M72, `;FILE_FORMAT=i:d`, tool table `TnC..` (F/S/... words ignored).
  - Coordinates: decimal or implied decimal (LZ pads right, TZ/default right-aligned), absolute G90 / incremental G91, modal X/Y.
  - Holes; slots from `G85` and routed `G00`/`M15`/`G01`/`M16`; routed `G02`/`G03` become straight slots with a warning.
  - PTH/NPTH: per-tool `; #@! TA.AperFunction,Plated|NonPlated` > file `; #@! TF.FileFunction,...` > caller default (from the filename).
  - `merged_holes([pth, npth])`: one indexable hole list (index = position, used later to pick pin holes).

## Why
Pins and the jig need hole positions/diameters and plating; KiCad writes PTH and NPTH files separately and may emit slots as G85 or routed paths.

## Test evidence
- `pytest`: 69 passed (11 new).
- Fixture: PTH per-diameter counts equal the KiCad drill report (162 x 0.30, 6 x 0.80, 21 x 1.00, 6 x 1.02, 8 x 1.10, 2 x 1.50, 2 x 1.80, 2 x 1.90 = 209, all plated); NPTH 1 x 3.0, 2 x 3.2 (H1/H2 at the expected positions), 2 x 3.3, all non-plated; merged list has 214 holes.
- Synthetic: INCH,LZ implied decimals, METRIC,TZ with format spec, G91, G85 slot, routed slot, tool-level plating override, M71/M72 + M95, undefined tool error, missing M30 warning.
