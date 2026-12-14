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
    check("commands registered", "Stencil_Import" in cmds, cmds)
    return cmds


def import_panel_checks():
    from freecad.stencil_workbench.gui.task_import import ImportTaskPanel

    App.newDocument("GuiCheck")
    panel = ImportTaskPanel(FIXTURE)
    check("import panel detects paste", panel.role_edits["paste_top"].text().endswith("F_Paste.gtp"))
    check("import panel thickness", abs(panel.thickness.value() - 1.6) < 1e-9)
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
    return src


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


def create_jig_checks():
    doc = App.ActiveDocument
    st = [o for o in doc.Objects if getattr(o, "Type", "") == "StencilStencil"][0]
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(st)
    Gui.runCommand("Stencil_CreateJig")
    jigs = [o for o in doc.Objects if getattr(o, "Type", "") == "StencilJig"]
    check("Stencil_CreateJig command", len(jigs) == 1 and jigs[0].Shape.isValid(), [o.Name for o in doc.Objects])
    check("jig view provider", jigs[0].ViewObject.Proxy.__class__.__name__ == "ViewProviderJig")


HOOKS = [workbench_checks, import_panel_checks, create_stencil_checks, create_jig_checks]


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
