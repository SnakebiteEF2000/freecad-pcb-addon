# SPDX-License-Identifier: LGPL-2.1-or-later
"""GUI entry point, imported by FreeCAD as ``freecad.stencil_workbench.init_gui``."""

import FreeCADGui as Gui

from freecad.stencil_workbench import ICON_DIR, icon_path


class StencilWorkbench(Gui.Workbench):
    """Solder stencil workbench: Gerber import, stencil, jig and exports."""

    MenuText = "Solder Stencil"
    ToolTip = "Import KiCad Gerbers and generate parametric solder-paste stencils"
    Icon = icon_path("StencilWorkbench.svg")

    def Initialize(self):
        from freecad.stencil_workbench.gui import commands

        commands.register()
        self.appendToolbar("Stencil", commands.TOOLBAR)
        self.appendMenu("Stencil", commands.MENU)

    def Activated(self):
        pass

    def Deactivated(self):
        pass

    def GetClassName(self):
        return "Gui::PythonWorkbench"


Gui.addIconPath(ICON_DIR)
Gui.addWorkbench(StencilWorkbench())
