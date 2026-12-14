# M9: stencil task panel with per-pad report

Base: `feat/m8-alignment`

## What
- `gui/task_stencil.py`, `StencilTaskPanel` (PySide via FreeCAD's `from PySide import QtGui, QtCore` shim):
  - Tabs: Stencil, Print, Apertures, Alignment, Mounting & label, Report. The widgets are generated from the property types (enumeration, bool, integer, length/distance/float, file, string), with the property docs as tooltips.
  - Thickness follows LayerHeight x LayerCount live and is disabled for printed stencils; print settings are disabled for metal ones.
  - Apertures tab: free-text pad overrides.
  - Alignment tab: checkable list of all drill holes, NPTH and large ones first; holes in use are marked.
  - Report tab: one row per pad (area, final area, paste %, area ratio, width, scale, override, warnings). Pads with warnings are highlighted and disabled pads greyed. There is a "only pads with warnings" filter, and the Override column can be edited.
  - Summary line with counts and warnings.
  - Apply writes and recomputes, keeping the panel open. OK applies and closes. Cancel aborts the transaction opened with the panel, so everything applied is rolled back.
- `core/apertures.merge_overrides()` (pure, tested): merges table edits into the override lines, keeping component-wide and other lines, and rejecting invalid values.
- View provider: double-click / `setEdit` opens the panel; `Stencil_Create` opens it after creating; new `Stencil_Edit` command.
- GUI logic stays in `gui/`; the panel only reads and writes properties and calls core helpers.

## Test evidence
- `pytest`: 111 passed (merge_overrides added).
- `fc_gui_check.py` (FreeCAD 26.3 GUI, offscreen, isolated profile): GUI OK, 25 checks. New:
  - Create opens the panel through setEdit, with OK/Apply/Cancel buttons.
  - The report table has 116 rows and the hole list 214 entries.
  - Thickness follows the layer count.
  - Apply sets thickness 0.3, the `U3#1=off` override from the table, pin holes [210, 211] from the list and Rim mode: 115 apertures, report refreshed.
  - Cancel rolls back to 0.2 mm, no overrides, 116 apertures, and closes the edit.
  - OK applies Border 12 and closes.
