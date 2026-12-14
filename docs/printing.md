# Printing and XY calibration

[← Back to README](../README.md) · [User guide](user-guide.md) · [Bambu Studio export](bambu-studio.md)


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

