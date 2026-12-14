# Bambu Studio project export

[← Back to README](../README.md) · [User guide](user-guide.md) · [Printing & calibration](printing.md)


**Export Bambu Studio project** writes a Bambu Studio project for the selected printed stencil or calibration plate. The project names the printer, filament and process presets and lists every stencil setting as a change to the process (`different_settings_to_system`), the way Bambu Studio marks a modified preset. The project was checked by slicing it with the Bambu Studio command line. Opening it in the Bambu Studio window was not checked (see [Limitations](../README.md#limitations)).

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
- **Checking an export**: `tests/bambu_slice_check.py` slices projects with the Bambu Studio command line. It checks the layer count, the height of every stencil layer, the first layer, ironing, the stencil settings in the gcode, the build plate and bed temperature, and the position on the bed. See [CONTRIBUTING.md](../CONTRIBUTING.md).

