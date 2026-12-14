# SPDX-License-Identifier: LGPL-2.1-or-later
"""Solder stencil workbench for FreeCAD.

Layout:
    core/  pure Python (Gerber/Excellon parsers, layer detection, scaling math,
           SVG/DXF writers). No FreeCAD import anywhere below core/.
    fcad/  FreeCAD document objects and Part geometry (needs FreeCAD, no GUI).
    gui/   commands, view providers and task panels (needs FreeCADGui).

This module is imported by FreeCAD's App-side init and by plain pytest, so it
must not import FreeCAD.
"""

import os

__version__ = "0.1.0"

PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))
ICON_DIR = os.path.join(PACKAGE_DIR, "resources", "icons")


def icon_path(name):
    """Absolute path of an icon file in resources/icons."""
    return os.path.join(ICON_DIR, name)
