# SPDX-License-Identifier: LGPL-2.1-or-later
"""Property helpers shared by the FeaturePython proxies."""

PROP_OUTPUT = 8  # App::Prop_Output: changing it does not touch the object


def add_property(obj, ptype, name, group, doc, default=None, mode=None, output=False):
    """Add a property if missing (idempotent, also used on document restore).

    mode: editor mode (0 normal, 1 read-only, 2 hidden).
    output: mark as output so setting it in execute() does not re-touch.
    """
    if name not in obj.PropertiesList:
        obj.addProperty(ptype, name, group, doc, PROP_OUTPUT if output else 0)
        if default is not None:
            setattr(obj, name, default)
    if mode is not None:
        obj.setEditorMode(name, mode)


def set_if_changed(obj, name, value):
    if getattr(obj, name) != value:
        setattr(obj, name, value)


class StatelessProxy:
    """Proxies keep no state: everything lives in document properties."""

    def dumps(self):
        return None

    def loads(self, state):
        return None

    __getstate__ = dumps
    __setstate__ = loads
