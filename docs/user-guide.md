# User guide

[← Back to README](../README.md) · [Printing & calibration](printing.md) · [Bambu Studio export](bambu-studio.md)

## Step by step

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
   - *Print*: `LayerHeight` 0.1 x `LayerCount` 2, `ReferenceThickness` 0.12, `ScalingMode` Area/UniformOffset/None, `NozzleDiameter` 0.4, `MinOpeningFactor` 2, `PrintXYCompensation` 0.05 (see [XY compensation](printing.md)).
   - *Size*: `SizeMode` Border/Fixed, `Border`, `OuterSizeX/Y`, `CornerRadius`.
   - *Apertures*: `GlobalApertureOffset` (mm, negative shrinks) and `PadOverrides`, one line per pad: `U3#2=off`, `R4#1=-0.05`, or a whole component `U1=-0.03`. Pad ids are `<reference>#<n>`.
   - *Windowpane*: split pads larger than `WindowpaneMinArea` into panes.
   - *Alignment* (printed stencils; combinable):
     - `AlignmentMode` **Pocket**: a frame below the plate with a board-shaped recess (`PocketClearance` 0.1, `PocketDepth` = board thickness), so stencil and board sit flat together.
     - `AlignmentMode` **Rim**: walls around the board outline (`RimHeight`, `RimWidth`, `RimClearance`).
     - `AlignmentPins`: pegs into drill holes. `PinHoles` takes hole indices, PTH file first, then NPTH; leave it empty to use the two farthest-apart NPTH holes of at least 1 mm. Also `PinClearance` and `PinLength`.
   - *Mounting*, *Label*: corner holes, engraved text (`{project} {side} {thickness}` placeholders).
   - *Bambu*: settings for the Bambu Studio project export (see [below](bambu-studio.md)).
   - *Result*: pad, aperture and opening counts, warnings, and `Report` (one tab-separated line per pad: areas, paste volume vs. the reference stencil, IPC-7525 area ratio, narrowest width, scale, warnings, modelled area).
5. Optional: select the stencil and click **Create printing jig**. It builds a carrier plate whose pocket holds the PCB flush with the top, with pins that go through the stencil's mounting holes. Use it with `AlignmentMode` None.
6. Export: select the stencil (or jig) and use the export buttons in the *Stencil* toolbar:
   - **STEP**: B-rep, for CAD and CAM.
   - **STL** and **3MF**: meshes with a 0.01 mm deflection, ready for a slicer.
   - **DXF** (R12) and **SVG** (mm): the stencil's 2D cut layout for laser cutting or ordering metal stencils. It has the layers `OUTLINE`, `APERTURES`, `HOLES`, plus `BOARD` and `LABEL` for reference. Both are written by the workbench itself and need no FreeCAD importer or exporter. Bottom stencils are exported mirrored, as seen from the stencil top.
   - **Bambu Studio project** (`.3mf`): for printed stencils and calibration plates, see [below](bambu-studio.md).

