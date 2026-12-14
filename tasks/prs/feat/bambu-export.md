# XY compensation, calibration plate and Bambu Studio project export

Base: `main` (rebased onto 2efe3f1, after `feat/center-origin` #13)

## What
- **XY compensation**:
  - `PrintXYCompensation` (*Print* group, mm per side, default 0.05; printed stencils only) offsets every final aperture outward. It is applied last, after print scaling and windowpanes.
  - The report keeps paste %, area ratio and narrowest width on the designed opening (`final_mm2`). A new `model_mm2` column shows the compensated opening in the model. In the raw `Report` it is appended after `warnings`; in the task panel table it sits next to *Final mm²*, and warnings stay last.
  - Documents saved before this change get 0 when they are opened, so their geometry does not change.
  - Openings that vanish or merge get a warning.
- **Calibration plate** (`StencilCalibration`, command *Create XY calibration plate*):
  - Same thickness as the stencil (`LayerHeight` x `LayerCount`).
  - One column per nominal width, 0.3 to 1.2 mm in 0.1 mm steps. Each column has an engraved width label, a 5 mm slot, a square hole and a round hole.
  - Created with a stencil selected, it links to that stencil and uses its layer and Bambu settings.
  - `Measurements` (`nominal=measured` lines) gives `SuggestedCompensation`; the plate's own compensation is accounted for. Pure-Python layout and maths are in `core/calibration.py`.
- **Bambu Studio project export** (command *Export Bambu Studio project*), for printed stencils and calibration plates:
  - `core/bambu.py` (pure Python):
    - finds the installed Bambu Studio system presets (macOS user dir or app bundle, Windows, Linux, Flatpak, or `BambuProfiles`) through the `BBL.json` index;
    - resolves `inherits` and `include` into a fully flattened project config;
    - applies the stencil overrides: layer and first layer = `LayerHeight`, 100 % zig-zag infill, 2 Arachne walls, no supports, brim off or 3 mm, top ironing, seam at the back, conservative speeds, and XY hole/contour and elephant-foot compensation 0;
    - writes the 3MF project, with the mesh flat and centred on the bed;
    - includes a gcode layer parser and `check_slice` for verification.
  - Presets are not bundled; they are read at export time.
  - Printers: P1S (`0.20mm Standard @BBL X1C`) and P1P (`0.20mm Standard @BBL P1P`), 0.4 nozzle. Filaments: Bambu PETG Basic, Generic PETG, Bambu PETG HF and Generic PETG HF. Each filament resolves to the preset Bambu offers for that printer.
  - `BuildPlate`: Textured PEI (default), High Temp, Engineering or Cool. It sets `curr_bed_type`, and the bed temperature comes from the filament preset. PETG on the Cool Plate is refused with a clear error, because Bambu's PETG presets have no Cool Plate temperature (0); the CLI otherwise fails with -61.
  - Raft:
    - Properties: `UseRaft` (off), `RaftLayers` 3, `RaftFirstLayerHeight` 0.2 (its own value, the raft's `initial_layer_print_height`) and `RaftContactDistance` 0.15.
    - The raft's top layers are dense interface (spacing 0, rectilinear). The stencil layers stay at `LayerHeight`.
  - Placement: a stencil with a pocket, rim or pegs is turned over (180° about X) so that the plate top lies on the bed.
  - `fcad/bambu.py` holds the *Bambu* property group, kept extensible. The task panel has a *Bambu* tab; the raft fields are only enabled with `UseRaft`.
- **Center on origin**: the Bambu export centres the part on the bed whatever the board position, and the slices of the exports from the centred board are at (128, 128, 0). The `max_inset` change below makes the "not inset" warning stable at exact 0.8 mm pads, the float noise noted in the center-origin PR (its smoke check compares warning kinds and still passes).
- **Also in this PR**, at the coordinator's request: `core/scaling.max_inset` treats insets below 1e-9 mm as none. A pad exactly at the min opening then always reports "not inset", instead of flipping to "inset 0.000 mm" on float noise.
- Tests and docs:
  - `tests/test_bambu.py` and `tests/test_calibration.py`, plus additions to `tests/test_scaling.py`.
  - A hand-written preset fixture, `tests/fixtures/bambu-profiles/`.
  - `tests/bambu_slice_check.py`: plain Python, runs the Bambu Studio CLI with a scratch `--datadir`.
  - New smoke and GUI stages.
  - README sections on compensation, the calibration procedure, the Bambu export and the raft trade-off. Also CONTRIBUTING, `package.xml` description, todo and lessons.

## Why
FDM printers close small openings, so a printed stencil delivers less paste than designed. The compensation fixes the model, and the calibration plate measures the value. The Bambu project removes the error-prone slicer setup: the exact layer height and thickness, the first layer, 100 % infill and no slicer-side XY compensation (which would compensate twice). The raft gives a flat underside on the textured plate.

## Test evidence
- **pytest**: 155 passed (121 on `main`) on Python 3.14 and 3.13, in scratch venvs. `ast.parse(feature_version=(3, 10))` passed over all sources. New tests:
  - `test_bambu.py`, on the fixture presets:
    - inherits/include resolution and the loop guard;
    - filament choice per printer;
    - project config defaults, raft and options;
    - the Cool Plate error and invalid options;
    - number formatting;
    - 3MF structure (all XML parts parse, Application `BambuStudio-<version>`, build transform at the bed centre);
    - flip, bed fit, the gcode layer parser, and `check_slice` on good and bad gcode.
  - Also in `test_bambu.py`: an installed-profiles test (skipped without Bambu Studio) resolves all 8 printer x filament combinations from the real presets. It checks that every override key exists in the resolved process.
  - `test_calibration.py`: widths, labels, layout geometry, measurement parsing, suggested compensation.
  - `test_scaling.py`: compensation for printed stencils only; the report keeps the designed metrics and appends `model_mm2`; `max_inset` noise.
- **ruff** `check --select F,E9,B --ignore B905`: all checks passed (not configured in the repo, run ad hoc). `zip()` in the new code has an explicit `strict=`.
- **fc_smoke.py** (freecadcmd 26.3, isolated `FREECAD_USER_HOME`): SMOKE OK, 125 checks, 0 failed (25 of them new in this PR). The stages run on the board centred on the origin (after the center-origin stage). New stages:
  - XY compensation:
    - default 0.05 and 116 openings;
    - paste %, area ratio, width and scale identical to compensation 0;
    - `model_mm2` > `final_mm2` for every pad;
    - D1#1 model area = final + P·c + πc² (3.7802 vs 3.7801);
    - plate volume shrinks by Σ(model − final) × t (5.0040 vs 5.0034 mm³);
    - metal ignores it.
  - Calibration plate:
    - one valid solid, 0.2 mm, 30 openings, slots 0.3 to 1.2 mm, labels engraved;
    - with c = 0.05 the slots are 0.1 mm wider;
    - `SuggestedCompensation` 0.105 from two measurements;
    - linked to a 0.08 x 3 stencil: 0.24 mm, own layer and Bambu fields hidden.
  - Bambu projects, from the installed presets 02.09.00.89:
    - default P1S + Bambu PETG Basic on Textured PEI;
    - raft;
    - P1P + Generic PETG on High Temp, 0.08 x 3, brim, no ironing;
    - pocket stencil turned over (18 layers);
    - both calibration plates;
    - Cool Plate refused, metal refused.
  - Save/reopen: an object saved without the new properties reopens with `PrintXYCompensation` 0 and the *Bambu* group.
- **fc_gui_check.py** (offscreen GUI): GUI OK, 46 checks (8 of them new in this PR). New checks:
  - the *Bambu* tab and the compensation field;
  - the *Model mm²* column, with *Warnings* still last;
  - the raft fields enabled only with `UseRaft`;
  - `Stencil_CreateCalibration` (linked, view provider);
  - `Stencil_ExportBambu` for a stencil and a calibration plate (valid project, layer 0.1, P1S); inactive for a jig.
- **Bambu Studio CLI** 02.09.02.65 (`tests/bambu_slice_check.py`, scratch `--datadir`; the user's Bambu Studio folder was only read):
  - The smoke test's 6 projects: BAMBU SLICE OK, 6 of 6.

    | Project | Layers (z) |
    |---|---|
    | Default stencil | 2 layers, z 0.1 / 0.2 |
    | Raft 3 + 2 | 5 layers, z 0.2 / 0.5 / 0.8 / 1.05 / 1.15 |
    | P1P 0.08 x 3 | 3 layers |
    | Pocket, turned over | 18 layers |
    | Calibration plates | 2 and 3 layers |

  - Every slice was checked for:
    - the total layer count;
    - each stencil layer extruded at `LayerHeight` with z steps of `LayerHeight`;
    - the first layer height (the raft's 0.2 with a raft, otherwise `LayerHeight`);
    - no stencil feature in the raft and no supports;
    - top ironing;
    - every override read back from the gcode CONFIG_BLOCK;
    - `curr_bed_type` and the M190 bed temperature;
    - the part centred at (128, 128) at z 0, with the exported size.
  - Matrix: the smoke stencil mesh re-exported for 2 printers x 4 filaments x 3 plates (Textured, High Temp, Engineering) x raft off/on (raft first layer 0.25): BAMBU SLICE OK, 48 of 48. With the raft: 5 layers, z 0.25 / 0.55 / 0.85 / 1.1 / 1.2, stencil layers 0.1.

## Decisions
- Elephant-foot compensation is 0, not a small positive value. The first layer is half the plate, the openings are compensated in the model and calibrated with this same profile, and with a raft EFC does not apply. The README says to recalibrate after switching the raft or the build plate.
- PETG on the Cool Plate is an export error. A forced bed temperature would not be a Bambu-supported combination.
- Extra options beyond the brief:
  - filaments Bambu PETG HF and Generic PETG HF;
  - `Brim` (3 mm, off by default);
  - `RaftContactDistance`;
  - `BambuProfiles` (a preset folder, for a non-standard install).
- In the raw `Report`, `model_mm2` is appended after `warnings`, so existing column positions do not change.

## Limitations
- Opening the projects in the Bambu Studio window was not tested automatically; only the CLI slice was. The project config is fully flattened, because the CLI does not resolve `inherits`.
- Bambu prints the raft's middle layers at 0.3 mm (0.75 x nozzle); `RaftFirstLayerHeight` only sets the first.
- XY compensation is one value for both axes and all sizes.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
