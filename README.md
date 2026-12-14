# FreeCAD Solder Stencil Workbench

A FreeCAD workbench (tested with FreeCAD 26.3; declared minimum 1.0) that imports KiCad Gerber and Excellon output and builds parametric solder-paste stencils, either 3D-printed or metal/laser-cut.

## Features

- **Import**
  - A KiCad fabrication folder: paste, Edge.Cuts, PTH/NPTH drills, and copper and silk for preview.
  - Layers are detected from the `.gbrjob`, the Gerber X2 attributes or the file names, and each can be overridden.
  - Own pure-Python RS-274X parser (apertures, macros, regions, arcs, polarity, step-and-repeat) and Excellon parser (holes, G85 and routed slots, PTH/NPTH). No dependencies outside FreeCAD.
- **Parametric stencil** (`Stencil` object, recomputes on every change):
  - Top or bottom side (the bottom is mirrored); thickness; border or fixed outer size; corner radius.
  - Global aperture offset plus per-pad or per-component overrides (offset or off).
  - Windowpane splitting of large pads; corner mounting holes; engraved label.
- **3D-print auto-scaling**:
  - Thickness = layer height x layer count.
  - Apertures shrink so the paste volume matches a reference metal stencil: by area (linear factor `sqrt(tref/t)`) or by a uniform inset solved per pad.
  - They never shrink below the printable minimum opening (2 x nozzle).
- **Checks**: per-pad report with area, final area, paste volume vs. reference, IPC-7525 area ratio (>= 0.66), narrowest width, scale and warnings. It is shown in the task panel and stored in the `Report` property.
- **Alignment** (combinable):
  - An underside pocket frame or rim around the board outline.
  - Pegs into chosen drill holes.
  - A separate **printing jig** that holds the PCB flush and has pins for the stencil's mounting holes.
- **Export**: STEP, STL, 3MF, and the 2D cut layout as DXF (R12) and SVG.

## Install

FreeCAD loads add-ons from its user `Mod` directory. To find yours, run `App.getUserAppDataDir()` in the FreeCAD Python console and append `Mod`. On macOS with FreeCAD 26.3 it is `~/Library/Application Support/FreeCAD/v26-3/Mod`. Other releases and platforms use different paths, so check with that command.

- **Addon Manager** (not yet tested): add `https://github.com/SnakebiteEF2000/freecad-pcb-addon` as a custom repository (branch `main`) in *Edit → Preferences → Addon Manager*, then install *Solder Stencil*.
- **Development checkout**: link the checkout into the `Mod` directory:

  ```sh
  ln -s /path/to/this/checkout "$HOME/Library/Application Support/FreeCAD/v26-3/Mod/SolderStencil"
  ```

- **Without installing**: start FreeCAD with `-M /path/to/this/checkout`.

Restart FreeCAD; the workbench appears as **Solder Stencil**.

## Quick start

1. Switch to the **Solder Stencil** workbench.
2. **Import Gerbers** (toolbar or *Stencil* menu): choose the fabrication output directory, e.g. `tests/fixtures/flarm-bridge/`.
   - Layers are detected from the KiCad job file (`.gbrjob`), the X2 attributes inside the files, or the file names. Every path can be overridden.
   - Pick the preview layers (copper, silk, paste) and press **OK**. A `PCB` object (the bare board, with holes) and the flat previews appear.
   - **Center board on origin** (on by default) moves the board so the centre of its Edge.Cuts bounding box (without an outline: of all imported layers) is at X/Y 0; the board top stays at z = 0. Untick it to keep the Gerber coordinates. It can be changed later with the `PCB` property `CenterOnOrigin`; the previews, stencils, jigs and exports follow, and `OriginOffset` shows the shift applied to the file coordinates. Pad ids and overrides do not change.
3. Select the `PCB` object and click **Create stencil**. A plate with one opening per paste pad, four mounting holes and an engraved label is built on top of the board, and the stencil task panel opens.
4. Adjust the stencil in the task panel (double-click the stencil or use **Edit stencil** to reopen it) or in the property editor:
   - The task panel has one tab per group below. **Apply** recomputes and keeps the panel open; **Cancel** reverts everything applied since it opened.
   - The **Report** tab lists every pad: area, final area, paste volume relative to the reference stencil, area ratio, narrowest width, scale and warnings. Pads with warnings are highlighted. Type `off` or an offset in mm in the *Override* column and press Apply.
   - On the *Alignment* tab, tick drill holes for pegs. NPTH and large holes are listed first.

   The properties:
   - *Stencil*: `StencilType` Printed/Metal, `Side` (Top/Bottom, bottom is mirrored), `Thickness` (Metal; for Printed it is `LayerHeight` x `LayerCount`).
   - *Print*: `LayerHeight` 0.1 x `LayerCount` 2, `ReferenceThickness` 0.12, `ScalingMode` Area/UniformOffset/None, `NozzleDiameter` 0.4, `MinOpeningFactor` 2.
   - *Size*: `SizeMode` Border/Fixed, `Border`, `OuterSizeX/Y`, `CornerRadius`.
   - *Apertures*: `GlobalApertureOffset` (mm, negative shrinks) and `PadOverrides`, one line per pad: `U3#2=off`, `R4#1=-0.05`, or a whole component `U1=-0.03`. Pad ids are `<reference>#<n>`.
   - *Windowpane*: split pads larger than `WindowpaneMinArea` into panes.
   - *Alignment* (printed stencils; combinable):
     - `AlignmentMode` **Pocket**: a frame below the plate with a board-shaped recess (`PocketClearance` 0.1, `PocketDepth` = board thickness), so stencil and board sit flat together.
     - `AlignmentMode` **Rim**: walls around the board outline (`RimHeight`, `RimWidth`, `RimClearance`).
     - `AlignmentPins`: pegs into drill holes. `PinHoles` takes hole indices, PTH file first, then NPTH; leave it empty to use the two farthest-apart NPTH holes of at least 1 mm. Also `PinClearance` and `PinLength`.
   - *Mounting*, *Label*: corner holes, engraved text (`{project} {side} {thickness}` placeholders).
   - *Result*: pad, aperture and opening counts, warnings, and `Report` (one tab-separated line per pad: areas, paste volume vs. the reference stencil, IPC-7525 area ratio, narrowest width, scale, warnings).
5. Optional: select the stencil and click **Create printing jig**. It builds a carrier plate whose pocket holds the PCB flush with the top, with pins that go through the stencil's mounting holes. Use it with `AlignmentMode` None.
6. Export: select the stencil (or jig) and use the export buttons in the *Stencil* toolbar:
   - **STEP**: B-rep, for CAD and CAM.
   - **STL** and **3MF**: meshes with a 0.01 mm deflection, ready for a slicer.
   - **DXF** (R12) and **SVG** (mm): the stencil's 2D cut layout for laser cutting or ordering metal stencils. It has the layers `OUTLINE`, `APERTURES`, `HOLES`, plus `BOARD` and `LABEL` for reference. Both are written by the workbench itself and need no FreeCAD importer or exporter. Bottom stencils are exported mirrored, as seen from the stencil top.

## Defaults

| Setting | Default |
|---|---|
| Board position | centred on the origin (`CenterOnOrigin`; documents from before this option keep the Gerber coordinates) |
| Printed thickness | `LayerHeight` 0.1 mm x `LayerCount` 2 = 0.2 mm |
| Reference (metal) thickness | 0.12 mm |
| Nozzle / min opening | 0.4 mm / 2 x nozzle = 0.8 mm |
| Min IPC-7525 area ratio | 0.66 |
| Pocket clearance / depth | 0.1 mm / board thickness (1.6 mm from the job file) |
| Border / corner radius | 10 mm / 3 mm |
| Mounting holes | 3.2 mm, 5 mm from the plate edges |
| Rim height / width / clearance | 1.2 / 1.2 / 0.1 mm |
| Jig | board thickness + 2 mm thick, 3 mm pins, 0.1 mm clearances |

## Limitations

- One board per import; panels and step-and-repeat arrays of boards are not handled as separate boards.
- The PCB object stores file paths, not the files. If the Gerber folder moves, set `Directory` or the file properties again.
- Arcs in apertures become inscribed polygons (chord error <= 1 um). Excellon routed arcs (G02/G03 in route mode) are approximated as straight slots, with a warning.
- Gerber `LM`/`LR`/`LS` are applied to flashes only, not to drawn lines or regions; KiCad does not emit them.
- The *narrowest width* in the report is measured on the convex hull of the opening. For concave pads (custom shapes) it can be larger than the real narrowest gap.
- Copper/silk previews skip clear-polarity features (for example the KiCad silk clipped by the mask), so previews can show slightly more than the plotted layer.
- Pocket, rim and pegs are built for printed stencils only. Metal stencils ignore them with a warning and are meant for DXF/SVG export. Use the printing jig with `AlignmentMode` None, because a pocket or rim would sit inside the jig.
- The label needs a TrueType font: FreeCAD's bundled DejaVu Sans or osifont by default, or `LabelFont`. Without one, the label is skipped with a warning.

## Development

See [CONTRIBUTING.md](CONTRIBUTING.md): code layout, the pytest suite for the pure-Python core, the headless `freecadcmd` smoke test and the offscreen GUI check.

## License

LGPL-2.1-or-later, the same as FreeCAD.
