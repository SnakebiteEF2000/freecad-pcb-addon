# SPDX-License-Identifier: LGPL-2.1-or-later
"""GUI check, run by the FreeCAD GUI (offscreen works):

    QT_QPA_PLATFORM=offscreen STENCIL_GUI_OUT=/tmp/gui.txt \
        freecad -M <repo> <repo>/tests/fc_gui_check.py

Loads the workbench, runs the commands' task panels programmatically and
writes one line per check plus 'GUI OK' / 'GUI FAIL' to $STENCIL_GUI_OUT (the
GUI swallows stdout). Exit code 0/1.
"""

import os
import tempfile
import traceback

import FreeCAD as App
import FreeCADGui as Gui

OUT_FILE = os.environ.get("STENCIL_GUI_OUT") or os.path.join(tempfile.gettempdir(), "stencil-gui-check.txt")
LINES = []
FAILED = []


def _repo_root():
    here = globals().get("__file__")
    if here:
        return os.path.dirname(os.path.dirname(os.path.abspath(here)))
    return os.environ.get("STENCIL_REPO", os.getcwd())


FIXTURE = os.path.join(_repo_root(), "tests", "fixtures", "flarm-bridge")


def check(name, cond, detail=""):
    LINES.append("[%s] %s%s" % ("PASS" if cond else "FAIL", name, (" -- " + str(detail)) if detail else ""))
    if not cond:
        FAILED.append(name)


def workbench_checks():
    check("workbench registered", "StencilWorkbench" in Gui.listWorkbenches())
    Gui.activateWorkbench("StencilWorkbench")
    check("workbench active", Gui.activeWorkbench().name() == "StencilWorkbench")
    cmds = sorted(c for c in Gui.listCommands() if c.startswith("Stencil_"))
    from freecad.stencil_workbench.gui import commands

    expected = sorted(commands._COMMANDS)
    check("commands registered", all(c in cmds for c in expected), cmds)
    return cmds


def import_panel_checks():
    from freecad.stencil_workbench.gui.task_import import ImportTaskPanel

    App.newDocument("GuiCheck")
    panel = ImportTaskPanel(FIXTURE)
    check("import panel detects paste", panel.role_edits["paste_top"].text().endswith("F_Paste.gtp"))
    check("import panel thickness", abs(panel.thickness.value() - 1.6) < 1e-9)
    check("import panel: center on origin checked by default", panel.center.isChecked())
    Gui.Control.showDialog(panel)
    ok = panel.accept()
    doc = App.ActiveDocument
    srcs = [o for o in doc.Objects if getattr(o, "Type", "") == "StencilPcbSource"]
    check("import panel accept", ok and len(srcs) == 1, [o.Name for o in doc.Objects])
    src = srcs[0]
    check("source view provider", src.ViewObject.Proxy.__class__.__name__ == "ViewProviderPcbSource")
    children = src.ViewObject.Proxy.claimChildren()
    check("previews claimed as children", len(children) == 3, [c.Name for c in children])
    check("source valid after import", src.isValid() and src.PadCountTop == 116)
    bb = src.Shape.BoundBox
    check("imported board centred on the origin", src.CenterOnOrigin and abs(bb.Center.x) < 1e-4 and abs(bb.Center.y) < 1e-4,
          (src.CenterOnOrigin, bb.Center, src.OriginOffset))
    return src


def import_uncentred_checks():
    """Unticking 'Center board on origin' keeps the Gerber coordinates."""
    from freecad.stencil_workbench.gui.task_import import ImportTaskPanel

    doc = App.newDocument("GuiCheckGerber")
    panel = ImportTaskPanel(FIXTURE)
    panel.center.setChecked(False)
    Gui.Control.showDialog(panel)
    ok = panel.accept()
    src = [o for o in doc.Objects if getattr(o, "Type", "") == "StencilPcbSource"]
    bb = src[0].Shape.BoundBox if src else None
    check("import unticked: Gerber coordinates",
          ok and len(src) == 1 and not src[0].CenterOnOrigin and src[0].OriginOffset.Length == 0
          and abs(bb.XMin - 100.0) < 1e-4 and abs(bb.Center.y + 124.125) < 1e-4, bb)


def create_stencil_checks():
    doc = App.ActiveDocument
    src = [o for o in doc.Objects if getattr(o, "Type", "") == "StencilPcbSource"][0]
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(src)
    Gui.runCommand("Stencil_Create")
    st = [o for o in doc.Objects if getattr(o, "Type", "") == "StencilStencil"]
    check("Stencil_Create command", len(st) == 1, [o.Name for o in doc.Objects])
    st = st[0]
    check("stencil built", st.Shape.isValid() and st.ApertureCount == 116, (st.ApertureCount, list(st.Warnings)))
    check("stencil view provider", st.ViewObject.Proxy.__class__.__name__ == "ViewProviderStencil")
    return st


def stencil_panel_checks():
    from PySide import QtGui

    from freecad.stencil_workbench.gui.task_stencil import StencilTaskPanel

    doc = App.ActiveDocument
    st = [o for o in doc.Objects if getattr(o, "Type", "") == "StencilStencil"][0]
    # Stencil_Create opened the panel via setEdit
    gdoc = Gui.getDocument(doc.Name)
    check("create opens the task panel", bool(Gui.Control.activeDialog()) and gdoc.getInEdit() is not None)
    panel = Gui.Control.activeDialog() and _active_panel()
    check("active panel is the stencil panel", isinstance(panel, StencilTaskPanel), type(panel).__name__)
    boxes = Gui.getMainWindow().findChildren(QtGui.QDialogButtonBox)
    texts = sorted({b.text().replace("&", "") for box in boxes for b in box.buttons()})
    check("standard buttons OK/Apply/Cancel", {"OK", "Apply", "Cancel"} <= set(texts), texts)
    check("report table filled", panel.table.rowCount() == 116, panel.table.rowCount())
    check("hole list filled", panel.hole_list.count() == 214, panel.hole_list.count())
    w = panel.props.widgets
    titles = [panel.tabs.tabText(i) for i in range(panel.tabs.count())]
    headers = [panel.table.horizontalHeaderItem(c).text() for c in range(panel.table.columnCount())]
    check("Bambu tab, compensation field, model column",
          "Bambu" in titles and "PrintXYCompensation" in w and "Model mm²" in headers and headers[-1] == "Warnings",
          (titles, headers))
    check("raft fields disabled without UseRaft", not w["RaftLayers"].isEnabled() and w["Printer"].isEnabled())
    w["UseRaft"].setChecked(True)
    check("raft fields enabled with UseRaft", w["RaftLayers"].isEnabled() and w["RaftFirstLayerHeight"].isEnabled())
    w["UseRaft"].setChecked(False)
    # edit: printed 0.1 x 3, disable a pad in the table, pick two pin holes, alignment rim
    w["LayerCount"].setValue(3)
    check("thickness follows layers in the panel", abs(w["Thickness"].value() - 0.3) < 1e-9 and not w["Thickness"].isEnabled())
    col = list(panel.table.horizontalHeaderItem(c).text() for c in range(panel.table.columnCount())).index("Override")
    panel.table.item(0, col).setText("off")
    w["AlignmentMode"].setCurrentIndex(w["AlignmentMode"].findText("Rim"))
    w["AlignmentPins"].setChecked(True)
    for k in range(panel.hole_list.count()):
        item = panel.hole_list.item(k)
        if item.text().startswith("#210 ") or item.text().startswith("#211 "):
            from PySide import QtCore

            item.setCheckState(QtCore.Qt.Checked)
    panel.clicked(QtGui.QDialogButtonBox.Apply)
    check("apply: thickness 0.3, override, pins, rim",
          abs(st.Thickness.Value - 0.3) < 1e-9 and list(st.PadOverrides) == ["U3#1=off"]
          and list(st.PinHolesUsed) == [210, 211] and st.AlignmentMode == "Rim" and st.ApertureCount == 115,
          (st.Thickness.Value, list(st.PadOverrides), list(st.PinHolesUsed), st.ApertureCount))
    check("report refreshed after apply", "disabled" in panel.table.item(0, panel.table.columnCount() - 1).text())
    panel.reject()
    check("cancel rolls back to the state before the panel",
          abs(st.Thickness.Value - 0.2) < 1e-9 and list(st.PadOverrides) == [] and st.AlignmentMode == "None"
          and st.ApertureCount == 116, (st.Thickness.Value, list(st.PadOverrides), st.ApertureCount))
    check("panel closed", not Gui.Control.activeDialog() and gdoc.getInEdit() is None)
    gdoc.setEdit(st.Name, 0)
    panel = _active_panel()
    panel.props.widgets["Border"].setValue(12.0)
    panel.accept()
    check("OK applies and closes", abs(st.Border.Value - 12.0) < 1e-9 and not Gui.Control.activeDialog())


def _active_panel():
    from freecad.stencil_workbench.gui.task_stencil import StencilTaskPanel

    return StencilTaskPanel.current


def create_jig_checks():
    doc = App.ActiveDocument
    st = [o for o in doc.Objects if getattr(o, "Type", "") == "StencilStencil"][0]
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(st)
    Gui.runCommand("Stencil_CreateJig")
    jigs = [o for o in doc.Objects if getattr(o, "Type", "") == "StencilJig"]
    check("Stencil_CreateJig command", len(jigs) == 1 and jigs[0].Shape.isValid(), [o.Name for o in doc.Objects])
    check("jig view provider", jigs[0].ViewObject.Proxy.__class__.__name__ == "ViewProviderJig")


def create_calibration_checks():
    doc = App.ActiveDocument
    st = [o for o in doc.Objects if getattr(o, "Type", "") == "StencilStencil"][0]
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(st)
    Gui.runCommand("Stencil_CreateCalibration")
    cals = [o for o in doc.Objects if getattr(o, "Type", "") == "StencilCalibration"]
    check("Stencil_CreateCalibration command", len(cals) == 1 and cals[0].Shape.isValid() and cals[0].Stencil == st
          and cals[0].FeatureCount == 30, [o.Name for o in doc.Objects])
    check("calibration view provider", cals[0].ViewObject.Proxy.__class__.__name__ == "ViewProviderCalibration")


def export_command_checks():
    """Run the export commands with the save dialog stubbed to a scratch path."""
    from PySide import QtGui

    from freecad.stencil_workbench.gui import commands

    doc = App.ActiveDocument
    st = [o for o in doc.Objects if getattr(o, "Type", "") == "StencilStencil"][0]
    jg = [o for o in doc.Objects if getattr(o, "Type", "") == "StencilJig"][0]
    out_dir = os.path.join(os.path.dirname(os.path.abspath(OUT_FILE)), "gui-export")
    os.makedirs(out_dir, exist_ok=True)
    target = {}
    original = QtGui.QFileDialog.getSaveFileName
    QtGui.QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (target["path"], ""))
    try:
        for obj in (st, jg):
            Gui.Selection.clearSelection()
            Gui.Selection.addSelection(obj)
            for fmt in ("STEP", "STL", "3MF", "DXF", "SVG"):
                name = "Stencil_Export" + fmt
                active = commands._COMMANDS[name].IsActive()
                if obj is jg and fmt in ("DXF", "SVG"):
                    check("%s inactive for a jig" % name, not active)
                    continue
                path = os.path.join(out_dir, "%s.%s" % (obj.Name, fmt.lower()))  # extension appended if missing
                target["path"] = path
                if os.path.exists(path):
                    os.remove(path)
                Gui.runCommand(name)
                check("%s %s" % (name, obj.Name), active and os.path.exists(path) and os.path.getsize(path) > 0, path)
        bambu_export_checks(target, out_dir)
    finally:
        QtGui.QFileDialog.getSaveFileName = original


def bambu_export_checks(target, out_dir):
    import json
    import zipfile

    from freecad.stencil_workbench.core import bambu as bb
    from freecad.stencil_workbench.gui import commands

    try:
        bb.find_profiles()
    except bb.ProfileError as exc:
        LINES.append("(Bambu export command skipped: %s)" % exc)
        return
    doc = App.ActiveDocument
    jg = [o for o in doc.Objects if getattr(o, "Type", "") == "StencilJig"][0]
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(jg)
    check("Stencil_ExportBambu inactive for a jig", not commands._COMMANDS["Stencil_ExportBambu"].IsActive())
    for kind in ("StencilStencil", "StencilCalibration"):
        obj = [o for o in doc.Objects if getattr(o, "Type", "") == kind][0]
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(obj)
        path = os.path.join(out_dir, "%s_bambu" % obj.Name)  # extension appended
        target["path"] = path
        if os.path.exists(path + ".3mf"):
            os.remove(path + ".3mf")
        active = commands._COMMANDS["Stencil_ExportBambu"].IsActive()
        Gui.runCommand("Stencil_ExportBambu")
        ok = active and os.path.exists(path + ".3mf")
        if ok:
            with zipfile.ZipFile(path + ".3mf") as zf:
                cfg = json.loads(zf.read("Metadata/project_settings.config"))
            ok = cfg["layer_height"] == "0.1" and cfg["printer_settings_id"] == "Bambu Lab P1S 0.4 nozzle"
        check("Stencil_ExportBambu %s" % obj.Name, ok, path + ".3mf")


HOOKS = [workbench_checks, import_panel_checks, create_stencil_checks, stencil_panel_checks, create_jig_checks,
         create_calibration_checks, export_command_checks, import_uncentred_checks]


def main():
    for hook in HOOKS:
        try:
            hook()
        except Exception:
            LINES.append(traceback.format_exc())
            FAILED.append(hook.__name__)
    LINES.append("GUI %s" % ("FAIL: " + ", ".join(FAILED) if FAILED else "OK"))
    with open(OUT_FILE, "w") as fh:
        fh.write("\n".join(LINES) + "\n")
    os._exit(1 if FAILED else 0)


main()
