# SPDX-License-Identifier: LGPL-2.1-or-later
"""Workbench commands. Each command only wires the GUI to fcad/ functions."""

import FreeCADGui as Gui

from .. import icon_path


class _Command:
    def __init__(self, icon, menu, tooltip, run, active=None):
        self.icon = icon
        self.menu = menu
        self.tooltip = tooltip
        self.run = run
        self.active = active

    def GetResources(self):
        return {"Pixmap": icon_path(self.icon), "MenuText": self.menu, "ToolTip": self.tooltip}

    def IsActive(self):
        if self.active is None:
            return True
        return bool(self.active())

    def Activated(self):
        self.run()


def _no_task_dialog():
    return not Gui.Control.activeDialog()


def _import():
    from .task_import import ImportTaskPanel

    Gui.Control.showDialog(ImportTaskPanel())


def _selected_or_only_source():
    import FreeCAD as App

    from ..fcad import stencil

    doc = App.ActiveDocument
    if doc is None:
        return None
    for o in Gui.Selection.getSelection():
        if getattr(o, "Type", "") == "StencilPcbSource":
            return o
    sources = stencil.find_sources(doc)
    return sources[0] if len(sources) == 1 else None


def _create_stencil():
    import FreeCAD as App

    from ..fcad import stencil

    src = _selected_or_only_source()
    if src is None:
        App.Console.PrintError("Select the PCB source (imported Gerbers) first.\n")
        return
    doc = src.Document
    doc.openTransaction("Create stencil")
    obj = stencil.make_stencil(doc, src)
    doc.recompute()
    doc.commitTransaction()
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(obj)
    Gui.getDocument(doc.Name).setEdit(obj.Name, 0)


def _selected_stencil():
    for o in Gui.Selection.getSelection():
        if getattr(o, "Type", "") == "StencilStencil":
            return o
    return None


def _edit_stencil():
    st = _selected_stencil()
    if st is not None:
        Gui.getDocument(st.Document.Name).setEdit(st.Name, 0)


def _create_jig():
    from ..fcad import jig

    st = _selected_stencil()
    if st is None:
        return
    doc = st.Document
    doc.openTransaction("Create stencil jig")
    obj = jig.make_jig(doc, st)
    doc.recompute()
    doc.commitTransaction()
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(obj)


def _create_calibration():
    import FreeCAD as App

    from ..fcad import calibration

    st = _selected_stencil()
    doc = st.Document if st is not None else (App.ActiveDocument or App.newDocument("Calibration"))
    doc.openTransaction("Create XY calibration plate")
    obj = calibration.make_calibration(doc, st)
    doc.recompute()
    doc.commitTransaction()
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(obj)
    App.Console.PrintMessage(
        "Calibration plate %s: %d openings, %.2f mm thick%s\n"
        % (obj.Label, obj.FeatureCount, obj.Thickness.Value, " (settings from %s)" % st.Label if st else ""))


def _export_target(fmt):
    solid_formats = ("STEP", "STL", "3MF")
    for o in Gui.Selection.getSelection():
        t = getattr(o, "Type", "")
        if t == "StencilStencil" or (t in ("StencilJig", "StencilCalibration") and fmt in solid_formats):
            return o
    return None


def _bambu_target():
    for o in Gui.Selection.getSelection():
        t = getattr(o, "Type", "")
        if (t == "StencilStencil" and o.StencilType == "Printed") or t == "StencilCalibration":
            return o
    return None


def _export_bambu():
    import os

    import FreeCAD as App
    from PySide import QtGui

    from ..fcad import bambu

    obj = _bambu_target()
    if obj is None:
        return
    start_dir = os.path.dirname(obj.Document.FileName) if obj.Document.FileName else os.path.expanduser("~")
    default = os.path.join(start_dir, obj.Label.replace(" ", "_") + "_bambu.3mf")
    path, _ = QtGui.QFileDialog.getSaveFileName(
        Gui.getMainWindow(), "Export Bambu Studio project", default, "Bambu Studio project (*.3mf)"
    )
    if not path:
        return
    if not path.lower().endswith(".3mf"):
        path += ".3mf"
    try:
        info = bambu.export_project(obj, path)
    except Exception as exc:
        App.Console.PrintError("Bambu export failed: %s\n" % exc)
        return
    App.Console.PrintMessage("Exported %s to %s: %s\n" % (obj.Label, path, bambu.describe(info)))
    for w in info["warnings"]:
        App.Console.PrintWarning("Bambu export: %s\n" % w)


def _export(fmt):
    import os

    import FreeCAD as App
    from PySide import QtGui

    from ..fcad import export

    obj = _export_target(fmt)
    if obj is None:
        return
    ext = export.EXTENSIONS[fmt]
    start_dir = os.path.dirname(obj.Document.FileName) if obj.Document.FileName else os.path.expanduser("~")
    default = os.path.join(start_dir, obj.Label.replace(" ", "_") + ext)
    path, _ = QtGui.QFileDialog.getSaveFileName(
        Gui.getMainWindow(), "Export %s" % fmt, default, "%s (*%s)" % (fmt, ext)
    )
    if not path:
        return
    if not path.lower().endswith(ext):
        path += ext
    try:
        export.export(obj, fmt, path)
    except Exception as exc:
        App.Console.PrintError("Stencil export failed: %s\n" % exc)
        return
    App.Console.PrintMessage("Exported %s to %s\n" % (obj.Label, path))


_EXPORT_TIPS = {
    "STEP": "Export the selected stencil, jig or calibration plate as STEP (B-rep)",
    "STL": "Export the selected stencil, jig or calibration plate as STL mesh for slicing",
    "3MF": "Export the selected stencil, jig or calibration plate as 3MF mesh for slicing",
    "DXF": "Export the stencil's 2D cut layout (outline, openings, holes; board and label for reference) as DXF R12",
    "SVG": "Export the stencil's 2D cut layout as SVG (mm)",
}


_COMMANDS = {
    "Stencil_Import": _Command(
        "StencilImport.svg",
        "Import Gerbers...",
        "Import a KiCad (or other) Gerber/Excellon set: auto-detects layers, creates the PCB source and previews",
        _import,
        _no_task_dialog,
    ),
    "Stencil_Create": _Command(
        "Stencil.svg",
        "Create stencil",
        "Create a parametric solder-paste stencil from the selected (or only) PCB source",
        _create_stencil,
        lambda: _no_task_dialog() and _selected_or_only_source() is not None,
    ),
    "Stencil_Edit": _Command(
        "StencilEdit.svg",
        "Edit stencil...",
        "Open the stencil task panel: all parameters, pin holes and the per-pad report",
        _edit_stencil,
        lambda: _no_task_dialog() and _selected_stencil() is not None,
    ),
    "Stencil_CreateJig": _Command(
        "StencilJig.svg",
        "Create printing jig",
        "Create a carrier plate for the selected stencil: board-shaped pocket (PCB flush) and pins in the "
        "stencil's mounting holes",
        _create_jig,
        lambda: _no_task_dialog() and _selected_stencil() is not None,
    ),
    "Stencil_CreateCalibration": _Command(
        "StencilCalibration.svg",
        "Create XY calibration plate",
        "Create a plate with slots, square and round holes of labelled widths to measure the printer's XY "
        "shrink (PrintXYCompensation); with a stencil selected it uses that stencil's layer and Bambu settings",
        _create_calibration,
        _no_task_dialog,
    ),
    "Stencil_ExportBambu": _Command(
        "StencilExportBambu.svg",
        "Export Bambu Studio project...",
        "Export the selected printed stencil or calibration plate as a Bambu Studio project (P1S/P1P, PETG) "
        "with the stencil print profile",
        _export_bambu,
        lambda: _bambu_target() is not None,
    ),
}

# Command names shown in the toolbar and menu, in order.
for _fmt in ("STEP", "STL", "3MF", "DXF", "SVG"):
    _COMMANDS["Stencil_Export" + _fmt] = _Command(
        "StencilExport%s.svg" % _fmt,
        "Export %s..." % _fmt,
        _EXPORT_TIPS[_fmt],
        lambda f=_fmt: _export(f),
        lambda f=_fmt: _export_target(f) is not None,
    )

_EXPORTS = ["Stencil_Export" + f for f in ("STEP", "STL", "3MF", "DXF", "SVG")] + ["Stencil_ExportBambu"]
_CREATE = ["Stencil_Import", "Stencil_Create", "Stencil_Edit", "Stencil_CreateJig", "Stencil_CreateCalibration"]
TOOLBAR = _CREATE + ["Separator"] + _EXPORTS
MENU = _CREATE + ["Separator"] + _EXPORTS


def register():
    """Register every command with FreeCAD (idempotent)."""
    for name, command in _COMMANDS.items():
        if name not in Gui.listCommands():
            Gui.addCommand(name, command)
