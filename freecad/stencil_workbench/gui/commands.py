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


_COMMANDS = {
    "Stencil_Import": _Command(
        "StencilImport.svg",
        "Import Gerbers...",
        "Import a KiCad (or other) Gerber/Excellon set: auto-detects layers, creates the PCB source and previews",
        _import,
        _no_task_dialog,
    ),
}

# Command names shown in the toolbar and menu, in order.
TOOLBAR = ["Stencil_Import"]
MENU = ["Stencil_Import"]


def register():
    """Register every command with FreeCAD (idempotent)."""
    for name, command in _COMMANDS.items():
        if name not in Gui.listCommands():
            Gui.addCommand(name, command)
