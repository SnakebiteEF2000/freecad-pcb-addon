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
- **XY compensation**: printers close small openings a little. `PrintXYCompensation` (mm per side) grows every final aperture by that much in the model, so the printed opening comes out at the designed size. A **calibration plate** with labelled slots and holes measures the value.
- **Checks**: per-pad report with area, final area, paste volume vs. reference, IPC-7525 area ratio (>= 0.66), narrowest width, scale, warnings and the modelled (compensated) area. It is shown in the task panel and stored in the `Report` property.
- **Alignment** (combinable):
  - An underside pocket frame or rim around the board outline.
  - Pegs into chosen drill holes.
  - A separate **printing jig** that holds the PCB flush and has pins for the stencil's mounting holes.
- **Export**: STEP, STL, 3MF, and the 2D cut layout as DXF (R12) and SVG.
- **Bambu Studio project**: a ready-to-slice project for the Bambu Lab P1S or P1P (0.4 mm nozzle) with PETG, using Bambu's own presets plus a stencil print profile: exact layer height and plate thickness, 100 % infill, no supports, top ironing, optional raft and brim.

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
   - *Print*: `LayerHeight` 0.1 x `LayerCount` 2, `ReferenceThickness` 0.12, `ScalingMode` Area/UniformOffset/None, `NozzleDiameter` 0.4, `MinOpeningFactor` 2, `PrintXYCompensation` 0.05 (see [XY compensation](#xy-compensation-and-the-calibration-plate)).
   - *Size*: `SizeMode` Border/Fixed, `Border`, `OuterSizeX/Y`, `CornerRadius`.
   - *Apertures*: `GlobalApertureOffset` (mm, negative shrinks) and `PadOverrides`, one line per pad: `U3#2=off`, `R4#1=-0.05`, or a whole component `U1=-0.03`. Pad ids are `<reference>#<n>`.
   - *Windowpane*: split pads larger than `WindowpaneMinArea` into panes.
   - *Alignment* (printed stencils; combinable):
     - `AlignmentMode` **Pocket**: a frame below the plate with a board-shaped recess (`PocketClearance` 0.1, `PocketDepth` = board thickness), so stencil and board sit flat together.
     - `AlignmentMode` **Rim**: walls around the board outline (`RimHeight`, `RimWidth`, `RimClearance`).
     - `AlignmentPins`: pegs into drill holes. `PinHoles` takes hole indices, PTH file first, then NPTH; leave it empty to use the two farthest-apart NPTH holes of at least 1 mm. Also `PinClearance` and `PinLength`.
   - *Mounting*, *Label*: corner holes, engraved text (`{project} {side} {thickness}` placeholders).
   - *Bambu*: settings for the Bambu Studio project export (see [below](#bambu-studio-project-export)).
   - *Result*: pad, aperture and opening counts, warnings, and `Report` (one tab-separated line per pad: areas, paste volume vs. the reference stencil, IPC-7525 area ratio, narrowest width, scale, warnings, modelled area).
5. Optional: select the stencil and click **Create printing jig**. It builds a carrier plate whose pocket holds the PCB flush with the top, with pins that go through the stencil's mounting holes. Use it with `AlignmentMode` None.
6. Export: select the stencil (or jig) and use the export buttons in the *Stencil* toolbar:
   - **STEP**: B-rep, for CAD and CAM.
   - **STL** and **3MF**: meshes with a 0.01 mm deflection, ready for a slicer.
   - **DXF** (R12) and **SVG** (mm): the stencil's 2D cut layout for laser cutting or ordering metal stencils. It has the layers `OUTLINE`, `APERTURES`, `HOLES`, plus `BOARD` and `LABEL` for reference. Both are written by the workbench itself and need no FreeCAD importer or exporter. Bottom stencils are exported mirrored, as seen from the stencil top.
   - **Bambu Studio project** (`.3mf`): for printed stencils and calibration plates, see [below](#bambu-studio-project-export).

## XY compensation and the calibration plate

An FDM printer makes holes smaller than modelled: the outer wall of every opening is squeezed a little into it. On a stencil this matters, since a 0.5 mm opening that prints at 0.4 mm holds a third less paste.

- `PrintXYCompensation` (*Print* group, mm per side, default 0.05; printed stencils only) is applied last, after print scaling and windowpanes: every final aperture is offset outward by this much. Webs between panes become narrower in the model by the same amount, so they also print at their designed width.
- The report keeps two areas apart:
  - **Final mm²** (`final_mm2`) is the designed opening, what should come out of the printer. Paste %, area ratio and narrowest width are computed on it, so the checks describe the printed result.
  - **Model mm²** (`model_mm2`) is the opening in the model: the final opening grown by the compensation. It is what the exports contain.
- Mounting holes and alignment pegs are not compensated.
- Documents saved before this property existed get 0 when they are opened, so their geometry does not change.

To measure the value, print the calibration plate with the same printer, filament, layer settings and slicer profile as the stencil:

1. Select the stencil and click **Create XY calibration plate**. The plate (`StencilCalibration`) is linked to the stencil and uses its `LayerHeight`, `LayerCount` and *Bambu* settings. Without a selected stencil it uses its own. It has one column per nominal width, 0.3 to 1.2 mm in 0.1 mm steps (`MinWidth`, `MaxWidth`, `WidthStep`). The rows, from the top, are:
   - the width, engraved in units of 0.1 mm (`3` = 0.3 mm; 0.01 mm units if a step needs them);
   - a 5 mm slot;
   - a square hole;
   - a round hole.

   The bottom line gives the thickness, the compensation the plate was modelled with and the label unit.
2. Leave the plate's own `PrintXYCompensation` at 0 and print it, for example with **Export Bambu Studio project**. Change the raft or the build plate, and you need a new calibration: both change how the first layer is squeezed.
3. Measure the slots, the easiest feature to measure, with the inside jaws of a caliper, feeler gauges or pin gauges. Hold the plate against a light to see which openings are fully open. Openings that stay closed tell you nothing, so leave them out.
4. Enter the results in `Measurements`, one per line as `nominal=measured` in mm (`0.6=0.48`; a leading word such as `slot 0.6=0.48` is allowed). `SuggestedCompensation` shows the mean of (nominal + 2 x the plate's compensation - measured) / 2.
5. Set the stencil's `PrintXYCompensation` to that value. To check it, set the plate's `PrintXYCompensation` to the same value, print it again and measure: the openings should now match the nominal widths, and `SuggestedCompensation` accounts for the compensation the plate was printed with.

The smallest opening that prints cleanly is also a good check of `MinOpeningFactor` x `NozzleDiameter`.

## Bambu Studio project export

**Export Bambu Studio project** writes a Bambu Studio project for the selected printed stencil or calibration plate. The project names the printer, filament and process presets and lists every stencil setting as a change to the process (`different_settings_to_system`), the way Bambu Studio marks a modified preset. The project was checked by slicing it with the Bambu Studio command line. Opening it in the Bambu Studio window was not checked (see [Limitations](#limitations)).

- **Presets**: the project is built from Bambu Studio's own system presets. They are read at export time from the installed Bambu Studio (`~/Library/Application Support/BambuStudio/system` or the app bundle on macOS, `%APPDATA%\BambuStudio\system` on Windows, `~/.config/BambuStudio/system` on Linux), or from the folder in `BambuProfiles`. The presets are not shipped with the workbench. The machine is `Bambu Lab P1S 0.4 nozzle` with process `0.20mm Standard @BBL X1C`, or `Bambu Lab P1P 0.4 nozzle` with `0.20mm Standard @BBL P1P`. The filament is the preset of the chosen name that Bambu Studio offers for the printer, for example `Bambu PETG Basic @BBL X1C`.
- **Stencil profile**, applied to the process and listed as changes in Bambu Studio:

  | Setting | Value |
  |---|---|
  | Layer height, first layer height | `LayerHeight` (the plate is exactly `LayerHeight` x `LayerCount`) |
  | Sparse infill | 100 %, zig-zag |
  | Walls | 2, Arachne |
  | Supports / brim | off / off (`Brim`: 3 mm outer brim) |
  | Ironing | top surfaces (`Ironing`) |
  | Seam | back |
  | Speeds | outer wall 60, inner wall 100, top surface 100, solid infill 150, gap infill 50, first layer 30 / 60 mm/s |
  | XY hole/contour compensation, elephant foot | 0, because the openings are compensated in the model and calibrated with the same profile |

- **Properties** (*Bambu* group, on the stencil and on unlinked calibration plates):
  - `Printer` P1S/P1P.
  - `Filament`: Bambu PETG Basic, Generic PETG, Bambu PETG HF or Generic PETG HF.
  - `BuildPlate`: Textured PEI (default), High Temp, Engineering or Cool Plate. It sets Bambu's plate type, and the filament preset supplies the bed temperature for that plate (70 °C for Bambu PETG Basic). Bambu's PETG presets have no Cool Plate temperature because Bambu does not support that combination, so the export refuses it with an error.
  - `Ironing` (on), `Brim` (off).
  - `UseRaft` (off), `RaftLayers` 3, `RaftFirstLayerHeight` 0.2 mm, `RaftContactDistance` 0.15 mm.
  - `BambuProfiles` (empty: find the installed Bambu Studio).
- **Raft**: on a textured plate the stencil's underside, which seals against the board, comes out textured. A raft gives a flat underside on any plate.
  - The raft's first layer is `RaftFirstLayerHeight`. Bambu prints the raft's further layers at 0.3 mm (0.75 x nozzle).
  - The topmost raft layers are dense (support interface spacing 0) and are followed by a `RaftContactDistance` gap. The stencil layers stay at `LayerHeight`, so the slice has `RaftLayers` + `LayerCount` layers.
  - Trade-offs: the underside is flat but not glossy, because it is printed onto the raft with a gap. A larger contact distance releases more easily, a smaller one is flatter. The raft adds print time and material, and it has to be peeled off.
  - Recalibrate after switching the raft on or off.
- **Placement**: the part lies flat, centred on the bed. A stencil with a pocket, rim or pegs is turned over (rotated 180° about X) so that the plate top lies on the bed and the frame or pegs print upwards. Its slice then has more layers than `LayerCount`, but the plate is still the first `LayerCount` layers.
- **Checking an export**: `tests/bambu_slice_check.py` slices projects with the Bambu Studio command line. It checks the layer count, the height of every stencil layer, the first layer, ironing, the stencil settings in the gcode, the build plate and bed temperature, and the position on the bed. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Defaults

| Setting | Default |
|---|---|
| Board position | centred on the origin (`CenterOnOrigin`; documents from before this option keep the Gerber coordinates) |
| Printed thickness | `LayerHeight` 0.1 mm x `LayerCount` 2 = 0.2 mm |
| Reference (metal) thickness | 0.12 mm |
| Nozzle / min opening | 0.4 mm / 2 x nozzle = 0.8 mm |
| XY compensation | 0.05 mm per side (calibration plate: 0) |
| Bambu export | P1S, Bambu PETG Basic, Textured PEI Plate, ironing on, no brim, no raft (raft: 3 layers, first 0.2 mm, gap 0.15 mm) |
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
- XY compensation is one value for all openings and both axes. A printer whose X and Y shrink differ, or whose small holes shrink more than large ones, needs the average of the sizes that matter.
- Bambu export:
  - It needs an installed Bambu Studio for the presets, and supports the P1S and P1P with a 0.4 mm nozzle and PETG only.
  - Projects were checked by slicing them with the Bambu Studio 02.09 command line, with profiles 02.09.00.89. Opening them in the Bambu Studio window was not checked automatically.
  - The project names Bambu Studio as its application (with the profile version), because Bambu Studio only reads project settings from its own 3MF files.
  - Bambu Studio may update its presets. The export always uses the installed ones, so an export made after an update can differ slightly.

## Development

See [CONTRIBUTING.md](CONTRIBUTING.md): code layout, the pytest suite for the pure-Python core, the headless `freecadcmd` smoke test and the offscreen GUI check.

## License

LGPL-2.1-or-later, the same as FreeCAD.
