<div align="center">

<img src="freecad/stencil_workbench/resources/icons/StencilWorkbench.svg" width="96" alt="Solder Stencil workbench icon">

# Solder Stencil Workbench for FreeCAD

**Turn KiCad Gerbers into a parametric, ready-to-print solder paste stencil.**

[![tests](https://github.com/SnakebiteEF2000/freecad-pcb-addon/actions/workflows/tests.yml/badge.svg)](https://github.com/SnakebiteEF2000/freecad-pcb-addon/actions/workflows/tests.yml)
![FreeCAD 1.0+](https://img.shields.io/badge/FreeCAD-1.0%2B-blue)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)
[![License: LGPL-2.1-or-later](https://img.shields.io/badge/license-LGPL--2.1--or--later-green)](LICENSE)

<img src="docs/images/flarm-bridge-stencil.svg" width="420" alt="Generated top stencil for the flarm-bridge board: 116 paste openings, four mounting holes and an engraved label">

<sub>Top stencil generated from the KiCad 10 Gerbers in <code>tests/fixtures/flarm-bridge</code>: 116 openings, 0.2&nbsp;mm printed plate.</sub>

</div>

---

## Why

3D-printed stencils are thicker than the 0.12 mm metal stencils KiCad's paste layers are designed for, and printers close small holes. Feed a printer the raw paste layer and you get too much paste, or openings that don't open at all. This workbench corrects both and keeps the result a normal FreeCAD solid you can edit, export or slice.

## Highlights

| | |
|---|---|
| **Gerber import** | KiCad fabrication folder: paste, Edge.Cuts, PTH/NPTH drills, copper and silk previews. Layers auto-detected from `.gbrjob`, X2 attributes or file names. Board centred on the origin (toggleable). Pure-Python RS-274X and Excellon parsers, no extra dependencies. |
| **Parametric stencil** | Top or bottom (mirrored), border or fixed size, corner radius, mounting holes, engraved label, windowpane splitting, global and per-pad/per-component aperture overrides. Everything recomputes. |
| **Print auto-scaling** | Thickness = layer height × layer count. Openings shrink so paste volume matches a reference metal stencil, but never below 2 × nozzle. |
| **XY compensation** | Grows openings back by what your printer shrinks them, measured with a printable **calibration plate**. |
| **Checks** | Per-pad report: area, paste volume vs. reference, IPC-7525 area ratio, narrowest width, warnings. Edit overrides right in the table. |
| **Alignment** | Underside pocket or rim, pegs into drill holes, or a separate **printing jig** that holds the PCB flush. |
| **Export** | STEP, STL, 3MF, DXF (R12) and SVG cut layouts, and a ready-to-slice **Bambu Studio project** (P1S/P1P, PETG, optional raft). |

## How it works

```mermaid
flowchart LR
    G[KiCad Gerbers<br/>+ drills] --> I[Import Gerbers]
    I --> P[PCB object<br/>board + previews]
    P --> S[Stencil<br/>scaling · compensation · alignment]
    S --> R[Per-pad report]
    S --> E1[STEP / STL / 3MF]
    S --> E2[DXF / SVG<br/>laser / metal]
    S --> E3[Bambu Studio<br/>project]
    S -.-> J[Printing jig]
    C[Calibration plate] -. PrintXYCompensation .-> S
```

For a 0.2 mm printed stencil and a 0.12 mm reference, each opening is scaled by √(0.12 / 0.2) ≈ 0.77 per side, so the paste volume stays the same, then widened by `PrintXYCompensation` so it prints at the intended size.

## Install

FreeCAD loads add-ons from its user `Mod` folder. Find yours with `App.getUserAppDataDir()` in the FreeCAD Python console (macOS, FreeCAD 26.3: `~/Library/Application Support/FreeCAD/v26-3/Mod`).

- **Development checkout** (recommended for now):

  ```sh
  git clone https://github.com/SnakebiteEF2000/freecad-pcb-addon.git
  ln -s "$PWD/freecad-pcb-addon" "$HOME/Library/Application Support/FreeCAD/v26-3/Mod/SolderStencil"
  ```

- **Addon Manager** (not yet tested): add `https://github.com/SnakebiteEF2000/freecad-pcb-addon` (branch `main`) as a custom repository under *Edit → Preferences → Addon Manager*, then install *Solder Stencil*.
- **Without installing**: start FreeCAD with `-M /path/to/freecad-pcb-addon`.

Restart FreeCAD and pick the **Solder Stencil** workbench.

## Quick start

1. **Import Gerbers** and choose your KiCad fabrication folder (try `tests/fixtures/flarm-bridge/`). Check the detected layers, press **OK**.
2. Select the `PCB` object and click **Create stencil**. The task panel opens.
3. Set `LayerHeight` × `LayerCount`, nozzle and alignment. **Apply** to preview.
4. Open the **Report** tab and fix highlighted pads: type `off` or an offset in mm in the *Override* column.
5. Export: **Bambu Studio project** for a P1S/P1P, **STL/3MF** for any slicer, **DXF/SVG** for a laser cutter.

First print? Print the **XY calibration plate** once and set `PrintXYCompensation` from it, see [Printing & calibration](docs/printing.md).

## Documentation

- [User guide](docs/user-guide.md): every step and property in detail
- [Printing & calibration](docs/printing.md): XY compensation and the calibration plate
- [Bambu Studio export](docs/bambu-studio.md): presets, stencil print profile, raft and build plates
- [Contributing](CONTRIBUTING.md): code layout, tests, headless smoke test

## Defaults

<details>
<summary>Show default values</summary>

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

</details>

## Limitations

<details>
<summary>Known limitations</summary>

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

</details>

## License

LGPL-2.1-or-later, the same as FreeCAD.
