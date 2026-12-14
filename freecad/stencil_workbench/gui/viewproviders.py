# SPDX-License-Identifier: LGPL-2.1-or-later
"""View providers (icons, colors, tree children, double-click editing)."""

import FreeCADGui as Gui

from .. import icon_path

PREVIEW_COLORS = {
    "copper": (0.85, 0.55, 0.20),
    "silk": (0.95, 0.95, 0.95),
    "paste": (0.60, 0.62, 0.66),
}
BOARD_COLOR = (0.10, 0.45, 0.18)
STENCIL_COLOR = (0.72, 0.75, 0.78)
JIG_COLOR = (0.88, 0.62, 0.19)


def _style(vobj, color, transparency=0, display_mode=None):
    for name, value in (("ShapeColor", color), ("LineColor", color), ("Transparency", transparency)):
        try:
            setattr(vobj, name, value)
        except (AttributeError, ValueError, TypeError):
            pass
    if display_mode:
        try:
            vobj.DisplayMode = display_mode
        except (AttributeError, ValueError, TypeError):
            pass


class _ViewProvider:
    ICON = "Stencil.svg"

    def __init__(self, vobj):
        vobj.Proxy = self
        self.Object = vobj.Object

    def attach(self, vobj):
        self.Object = vobj.Object

    def getIcon(self):
        return icon_path(self.ICON)

    def dumps(self):
        return None

    def loads(self, state):
        return None

    __getstate__ = dumps
    __setstate__ = loads


class ViewProviderPcbSource(_ViewProvider):
    ICON = "PcbSource.svg"

    def claimChildren(self):
        return [o for o in self.Object.InList if getattr(o, "Type", "") == "StencilLayerPreview"]


class ViewProviderLayerPreview(_ViewProvider):
    ICON = "PcbSource.svg"

    def apply_style(self, vobj):
        kind = vobj.Object.Role.split("_")[0]
        _style(vobj, PREVIEW_COLORS.get(kind, (0.5, 0.5, 0.5)), 0, "Shaded")


class ViewProviderStencil(_ViewProvider):
    ICON = "Stencil.svg"

    def setEdit(self, vobj, mode=0):
        if mode != 0:
            return None
        from .task_stencil import StencilTaskPanel

        Gui.Control.showDialog(StencilTaskPanel(vobj.Object))
        return True

    def unsetEdit(self, vobj, mode=0):
        if mode != 0:
            return None
        Gui.Control.closeDialog()
        return True

    def doubleClicked(self, vobj):
        if Gui.Control.activeDialog():
            return False
        vobj.Document.setEdit(vobj.Object.Name, 0)
        return True

    def claimChildren(self):
        return []


class ViewProviderJig(_ViewProvider):
    ICON = "StencilJig.svg"


class ViewProviderCalibration(_ViewProvider):
    ICON = "StencilCalibration.svg"


_KINDS = {
    "source": (ViewProviderPcbSource, BOARD_COLOR, 60),
    "preview": (ViewProviderLayerPreview, None, 0),
    "stencil": (ViewProviderStencil, STENCIL_COLOR, 0),
    "jig": (ViewProviderJig, JIG_COLOR, 0),
    "calibration": (ViewProviderCalibration, STENCIL_COLOR, 0),
}


def attach(obj, kind):
    """Give a new document object its view provider and default style."""
    cls, color, transparency = _KINDS[kind]
    vobj = obj.ViewObject
    if vobj is None:
        return
    vp = cls(vobj)
    if color is not None:
        _style(vobj, color, transparency)
    if hasattr(vp, "apply_style"):
        vp.apply_style(vobj)
