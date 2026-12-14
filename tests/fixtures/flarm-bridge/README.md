# Fabrication files: atray FLARM bridge rev 1 (node 11)

**Bare 2-layer boards from JLCPCB, hand-assembled by the owner (Q5): no JLC assembly, no stencil, no CPL.**
Every file here except this README is generated from the committed board and schematic by

    KPY=/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3
    tools/kenv.sh $KPY tools/fab/fab.py               # add --canary DIR to prove the checks fail on planted faults

The script deletes every file in `fab/` except this README before it exports. Do not edit the generated files by hand: change the board or the generators and rerun.

**Reproducible.** KiCad writes the export time into the Gerber, drill, job, map and report files. `fab.py` replaces it with the board date `2026-11-13T00:00:00+00:00`, and the zip gets fixed member dates and order. A rerun on the same board gives byte-identical files.

**Checked against the board** (`fab.py` gates, each with a planted-fault canary that must FAIL):

| Gate | What |
|---|---|
| files | exactly the expected files; no time stamp other than the board date |
| zip | 9 Gerbers + 2 drill files + job file, CRC ok, bytes equal to the files beside it |
| layers | 2 copper layers and 1.6 mm on the board and in the job file; every Gerber's X2 file function matches its layer |
| edge | outline 46.60 × 48.55 mm, its 4 lines and 4 arcs equal to the board's Edge.Cuts |
| drill | plated and non-plated hits per diameter, with positions, equal to the board's pads and vias |
| mask | H1/H2 openings (3.2 mm) on both sides; a mask opening at every pad |
| pads | a copper flash at every pad, on every copper layer it is on |
| bom | BOM rows equal to the board's parts (ref, value, footprint); MPN and LCSC on every part except TP1–TP3 |

## Files

| File | What |
|---|---|
| `atray-flarm-bridge-rev1-gerbers.zip` | **upload this to JLC**: the 9 Gerbers, 2 drill files and the Gerber job file below, nothing else |
| `flarm-bridge-F_Cu.gtl`, `-B_Cu.gbl` | copper, top / bottom |
| `flarm-bridge-F_Mask.gts`, `-B_Mask.gbs` | solder mask, top / bottom (vias are tented: the mask files have no via openings) |
| `flarm-bridge-F_Silkscreen.gto`, `-B_Silkscreen.gbo` | silkscreen, top / bottom (soldermask subtracted, so no ink on pads) |
| `flarm-bridge-F_Paste.gtp`, `-B_Paste.gbp` | paste layers (only for a stencil; none is ordered) |
| `flarm-bridge-Edge_Cuts.gm1` | board outline, 46.60 × 48.55 mm, R1 corners |
| `flarm-bridge-job.gbrjob` | Gerber X2 job file (layer list, 2 layers, 1.6 mm). Its `Finish` reads `None`: the finish is chosen on the order form |
| `flarm-bridge-PTH.drl`, `-NPTH.drl` | Excellon drill files, mm, decimal, absolute origin: plated and non-plated holes in separate files |
| `flarm-bridge-PTH-drl_map.svg`, `-NPTH-drl_map.svg` | drill maps (for review, not for JLC) |
| `flarm-bridge-drill-report.txt` | holes per tool |
| `flarm-bridge-bom.csv` | BOM from the schematic: Reference, Value, Footprint, MPN, LCSC, Qty. `tools/fab/order_coverage.py` checks the order records against it |

Holes:
- **Plated:** 162 × 0.30 mm (vias), 6 × 0.80 (SW1 pins), 21 × 1.00 (J2 contacts, the two unnumbered J1 pads, TP1–TP3), 6 × 1.02 (J3), 8 × 1.10 (J2 LED tails), 2 × 1.50 (SW1 frame tabs), 2 × 1.80 (J2 shield tabs), 2 × 1.90 (J1 contacts).
- **Non-plated:** 2 × 3.20 (H1, H2, M3), 2 × 3.30 (J2 pegs), 1 × 3.00 (J3 peg).

Export settings are the HAT's (`~/code/atray-rpi-power-hat/tools/r2-6/fab.py`, following JLC's KiCad Gerber guide as quoted in the HAT's `fab/README.md`): Protel extensions, soldermask subtracted from silkscreen, drill in mm, decimal format, absolute origin, alternate oval mode. KiCad's defaults (X2 on) are kept.

## Order parameters (JLCPCB)

| Parameter | Value |
|---|---|
| Base material | FR-4 |
| Layers | **2** |
| Dimensions | 46.60 × 48.55 mm. JLC reads them from the outline; the job file says 46.65 × 48.6 because it counts the 0.05 mm outline stroke. Either is the same board |
| PCB quantity | **5** (Q7; parts are ordered for 2) |
| Different designs | 1 |
| Delivery format | single PCB |
| PCB thickness | **1.6 mm** |
| Outer copper weight | 1 oz (the board rules use JLC's 1 oz rows, `docs/sources/jlc-2layer.md`) |
| Surface finish | **OSP** (Q6). JLC offers it on 2-layer FR-4 at no extra charge (`docs/sources/jlc-finish.md`) |
| Solder mask / silkscreen | any colour (owner's choice). JLC lists a larger minimum mask bridge for black and white (0.13 mm, against 0.10 mm for green and other colours); this board was not checked against 0.13 mm, so pick green if unsure |
| Mark on PCB / order number | **"Remove order number" if it is free.** "Specify a location" is understood to need a `JLCJLCJLCJLC` placeholder text on the silkscreen (**unverified**: no JLC page on this was read; not in `docs/sources/`), and **this board has none** (the board is final). If removal costs extra, accept JLC's default placement or pay; that is the owner's choice |
| Min track / spacing | narrowest track 0.25 mm, clearances ≥ 0.20 mm (job file); JLC 2-layer minimum 0.10 / 0.10 mm |
| Min hole size | 0.30 mm (vias, 0.6 mm pad); JLC 2-layer 0.15–6.3 mm, 0.2 mm preferred |
| Via covering | tented (the mask files have no via openings) |
| Castellated holes, edge plating, gold fingers, impedance control | no |
| Stencil | no |
| PCB assembly | **no** (Q5: bare boards, hand assembly). No BOM or CPL goes to JLC |

## OSP handling (Q14, `docs/sources/jlc-finish.md`)

- Shelf life about 3 months unopened. Once the pack is open, about one week in normal indoor air: **assemble both boards in one session.**
- At most 2 reflow cycles, peak ≤ 260 °C. No hot-air gun and no plate at 300–400 °C.
- JLC reprocesses darkened (oxidised) boards for free.

## Hand assembly

- **Assembly drawing:** `docs/assembly-drawing.pdf`.
  - Sheet 1: whole board at 2:1.
  - Sheet 2: whole board at 4:1, the bench sheet.
  - Sheet 3: placement table with ref, value, LCSC code, orientation note and a tick box per board.
- **Test-fit before ordering the boards:**
  - Print `docs/testfit-1to1.pdf` at 100 % (not "fit to page") and check its 50 mm scale bar with a ruler.
  - Push J1, J2, J3 and SW1 onto the paper.
  - SW1's body-to-pin distance (2.15 mm to the front pin row) is scaled from the maker drawing, not dimensioned.
  - J2's shield-tab and LED-tail x positions are scaled or assumed.
- **Parts order:** `docs/order-1.md`: DigiKey `docs/digikey-order-2-boards.csv` and the LCSC lines `docs/order-1-lcsc-lines.csv` (coverage check: `python3 -I tools/fab/order_coverage.py`). The earlier LCSC-only files are in `docs/superseded/`.
