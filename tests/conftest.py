# SPDX-License-Identifier: LGPL-2.1-or-later
"""Make the repository root importable so ``freecad.stencil_workbench.core`` resolves
as a namespace package without FreeCAD installed."""

import os
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURE_DIR = os.path.join(REPO_ROOT, "tests", "fixtures", "flarm-bridge")

if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)
