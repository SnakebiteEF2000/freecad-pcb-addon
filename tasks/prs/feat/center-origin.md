# Center the imported board on the origin

Base: `main`

## What
- **Import panel**: new checkbox **Center board on origin**, on by default.
- **`PCB` (PcbSource) properties**:
  - `CenterOnOrigin` (bool). Changing it later recomputes the board, the previews, every stencil (including pegs and mirrored bottom stencils) and the jig.
  - `OriginOffset` (read-only vector). The shift applied to the Gerber/Excellon XY coordinates (model = file + offset); for the fixture it is (-123.3, 124.125, 0).
- **Centre**:
  - The centre of the Edge.Cuts outline bounding box.
  - Without an outline (or one without a closed loop): the centre of the combined extent of all other imported layers (paste, copper, silk, drills).
    - The board face in that case is still the paste/drill extent plus 2 mm, as before, so the board itself can be slightly off the origin: 0.05 / 0.15 mm on the fixture without its outline.
  - Z is unchanged: the board top stays at z = 0.
- **One translation, in one place**: `fcad/source.py` shifts the parsed layers and drill files where they leave the module:
  - `origin_offset(src)` decides the shift.
  - `placed_gerber` / `placed_drill` apply it, cached per file and offset.
  - They are used only by `board_data`, `pad_shapes` and `LayerPreview`.
  - `stencil.py`, `jig.py` and `export.py` are unchanged, so stencils, jigs, pegs and the exports follow the shift with no changes. This also keeps the diff away from the export/scaling work on `feat/bambu-export`.
  - STEP, STL, 3MF and DXF are written in the centred coordinates.
  - The SVG writer already moves every drawing to its own page (`viewBox="0 0 w h"` with a margin, y flipped), so the SVG looks the same with the option on or off. This is existing writer behaviour and is unchanged here.
- **Pad ids and overrides do not change**: ids come from file order and `%TO.C%`, and the translation keeps the order. Drill hole indices (`PinHoles`) do not change either. Report x/y and the hole list in the task panel show model (centred) coordinates.
- **Older documents**: a `PCB` saved before this option gets `CenterOnOrigin` = off when it is restored, so its stencils do not move. New imports default to on.
- **`core/`** (pure Python):
  - `geometry.centering_offset(outline_box, extents)`
  - `GerberLayer.translated`
  - `DrillFile.translated` and `DrillFile.bbox`
- **Docs**: README quick start and defaults table, `tasks/todo.md`, `tasks/lessons.md`.

## Why
KiCad Gerbers use the board's position on the KiCad page, so the board landed around (123, -124) mm. With the board centred on the origin, the stencil, the jig and the exported files are centred on the origin for CAD and the slicer. One translation at the data source keeps every dependent object consistent and needs no changes in the consumers.

## Test evidence
- `pytest`: 121 passed (114 before).
  - New tests cover the offset function: outline wins, fallback union, nothing to centre.
  - Fixture offset: (-123.3, 124.125), and without an outline (-123.14475, 124.125), computed from the fixture's layer extents first.
  - `translated` keeps pad ids, components and order. Positions and the bbox move, and the original is untouched.
  - Region, line and arc features (arc centre included) are translated.
  - Excellon `bbox` and `translated` for holes and slots.
- `ruff check --select E,F,W,B --ignore E501,B905` (ad hoc): no findings.
- `fc_smoke.py` (freecadcmd 26.3, scratch `FREECAD_USER_HOME`): **SMOKE OK, 100 checks, 0 failed** (71 before).
  - **Document stage**:
    - Import is centred: `OriginOffset` (-123.3, 124.125, 0), board bbox centre (0, 0), z from -1.6 to 0.
    - Flipping it off gives the Gerber coordinates (XMin 100.0, centre (123.3, -124.125)). The previews follow.
    - The existing stencil, scaling and alignment stages then run unchanged in Gerber coordinates, which covers the toggle-off case.
  - **New origin stage**: flips `CenterOnOrigin` back on with the whole document. For every object below:
    - The board and 3 previews.
    - `Stencil`, top, with the overrides `U3#2=off, C8#1=-0.05`.
    - `StencilBottom`, empty.
    - `StencilScaling`, printed at 0.24 mm in `UniformOffset` mode.
    - `StencilAlign`, Pocket + pegs in holes 210/211.
    - `StencilAlignBottom`, mirrored, Rim + peg in hole 209.
    - The jig.

    The checks:
    - It is valid, with the same number of solids.
    - Its volume (or area, for previews) is unchanged.
    - Its bbox moved by exactly the offset in XY, with the same Z.
  - **Each stencil**:
    - Pad/aperture/opening counts and `PinHolesUsed` are unchanged.
    - The pad ids are unchanged and in the same order.
    - Report rows are equal except x/y, which moved by the offset.
    - On `Stencil`, the `U3#2=off` override still applies (115 apertures).
  - The mirrored peg of `StencilAlignBottom` moved with the board.
  - **Exports and holes**:
    - The DXF BOARD and OUTLINE rings are centred on (0, 0).
    - STEP read back: bbox (-33.3, -34.275, 0) to (33.3, 34.275, 0.2).
    - Afterwards the export stage writes STEP/STL/3MF/DXF/SVG in the centred state. Checked by hand: the `Stencil.stl` bbox is x -33.3..33.3, y -34.275..34.275.
    - The drill holes are in model coordinates.
  - **Older documents**: a restored `PCB` without the new properties comes back with `CenterOnOrigin` off and stays in Gerber coordinates.
  - **No outline**: `OriginOffset` is (-123.14475, 124.125).
  - **Save and reopen**: `CenterOnOrigin` stays on, and the board stays centred.
- `fc_gui_check.py` (offscreen GUI): **GUI OK, 38 checks** (35 before).
  - The checkbox is on by default, and an import with it on is centred.
  - An import with it unticked keeps the Gerber coordinates: bbox (100, -148.4) to (146.6, -99.85).

## Found, not fixed
`core/scaling.py` / `stencil.print_scale` is out of scope here. In `UniformOffset` mode, pads exactly as wide as the minimum opening (R1/R6/R10, 0.8 mm = 2 x 0.4 nozzle) measure 0.8 + 1.1e-14 at Gerber coordinates and 0.8 - 3e-15 when centred. So `max_inset` falls on either side of 0. The result is the same, no inset and identical numbers, but the warning text is either "(not inset)" or "(inset 0.000 mm, area x1.00 instead of x0.50)". The smoke test compares warnings without their parenthesised details for that reason. A small tolerance in `max_inset` would make the wording stable.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
