# SPDX-License-Identifier: LGPL-2.1-or-later
"""Workbench commands."""

import FreeCADGui as Gui

# Command names shown in the toolbar and menu, in order.
TOOLBAR = []
MENU = []

_COMMANDS = {}


def register():
    """Register every command with FreeCAD (idempotent)."""
    for name, command in _COMMANDS.items():
        if name not in Gui.listCommands():
            Gui.addCommand(name, command)
