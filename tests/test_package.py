# SPDX-License-Identifier: LGPL-2.1-or-later
"""The package must import without FreeCAD (pure-Python core contract)."""

import importlib
import os
import pkgutil
import sys
import xml.etree.ElementTree as ET

from conftest import REPO_ROOT


def test_package_imports_without_freecad():
    import freecad.stencil_workbench as wb

    assert wb.__version__
    assert os.path.isfile(wb.icon_path("StencilWorkbench.svg"))
    assert "FreeCAD" not in sys.modules


def test_core_modules_import_without_freecad():
    import freecad.stencil_workbench.core as core

    for mod in pkgutil.iter_modules(core.__path__, core.__name__ + "."):
        importlib.import_module(mod.name)
    assert "FreeCAD" not in sys.modules
    assert "Part" not in sys.modules


def test_package_xml_matches_version_and_icon():
    import freecad.stencil_workbench as wb

    ns = {"p": "https://wiki.freecad.org/Package_Metadata"}
    root = ET.parse(os.path.join(REPO_ROOT, "package.xml")).getroot()
    assert root.find("p:version", ns).text == wb.__version__
    wbnode = root.find("p:content/p:workbench", ns)
    assert wbnode.find("p:classname", ns).text == "StencilWorkbench"
    for icon in root.iter("{%s}icon" % ns["p"]):
        assert os.path.isfile(os.path.join(REPO_ROOT, icon.text))
