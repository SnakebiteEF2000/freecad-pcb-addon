# SPDX-License-Identifier: LGPL-2.1-or-later
"""Task panel for a Stencil: every parameter on tabs, drill-hole picker for
alignment pins, and the per-pad report with editable overrides.

Values are written to the object on Apply/OK only; Cancel rolls back
everything applied while the panel was open (one undo transaction)."""

import re

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtGui

from ..core import alignment as al
from ..core import apertures as ap
from ..core import scaling as sc
from ..fcad import bambu, source

TABS = (
    ("Stencil", ("StencilType", "Side", "Thickness", "SizeMode", "Border", "OuterSizeX", "OuterSizeY", "CornerRadius")),
    ("Print", ("LayerHeight", "LayerCount", "ReferenceThickness", "ScalingMode", "NozzleDiameter",
               "MinOpeningFactor", "MinAreaRatio", "PrintXYCompensation")),
    ("Apertures", ("GlobalApertureOffset", "WindowpaneEnabled", "WindowpaneMinArea", "WindowpaneWebWidth",
                   "WindowpaneGridX", "WindowpaneGridY", "WindowpaneMaxCell")),
    ("Alignment", ("AlignmentMode", "PocketClearance", "PocketDepth", "RimHeight", "RimWidth", "RimClearance",
                   "AlignmentPins", "PinClearance", "PinLength")),
    ("Mounting && label", ("MountingHoles", "MountingHoleDiameter", "MountingHoleInset", "LabelText", "LabelSize",
                           "LabelDepth", "LabelFont")),
    ("Bambu", bambu.PROPERTY_NAMES),
)
REPORT_SHOWN = ("pad", "component", "area_mm2", "final_mm2", "model_mm2", "volume_pct", "area_ratio", "min_width",
                "scale", "override", "warnings")
REPORT_HEADERS = {
    "pad": "Pad",
    "component": "Ref",
    "area_mm2": "Area mm²",
    "final_mm2": "Final mm²",
    "model_mm2": "Model mm²",
    "volume_pct": "Paste %",
    "area_ratio": "Area ratio",
    "min_width": "Width mm",
    "scale": "Scale",
    "override": "Override",
    "warnings": "Warnings",
}
REPORT_TIPS = {
    "final_mm2": "Designed opening after scaling: what should come out of the printer. Paste %, area ratio and "
                 "width are computed on it",
    "model_mm2": "Opening in the model: the final opening grown by PrintXYCompensation on each side",
}
WARN_BRUSH = QtGui.QBrush(QtGui.QColor(255, 236, 200))
OFF_BRUSH = QtGui.QBrush(QtGui.QColor(225, 225, 225))


def _as_int(v):
    """Qt enums are ints in PySide2 and enum objects in PySide6."""
    return int(getattr(v, "value", v))


def _label(name):
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name).capitalize()


class _PropertyWidgets:
    """Widgets bound to object properties by their type."""

    def __init__(self, obj):
        self.obj = obj
        self.widgets = {}

    def create(self, name):
        obj = self.obj
        ptype = obj.getTypeIdOfProperty(name)
        value = getattr(obj, name)
        if ptype == "App::PropertyEnumeration":
            w = QtGui.QComboBox()
            w.addItems(obj.getEnumerationsOfProperty(name))
            w.setCurrentIndex(max(0, w.findText(value)))
        elif ptype == "App::PropertyBool":
            w = QtGui.QCheckBox()
            w.setChecked(bool(value))
        elif ptype == "App::PropertyInteger":
            w = QtGui.QSpinBox()
            w.setRange(0, 1000)
            w.setValue(int(value))
        elif ptype in ("App::PropertyLength", "App::PropertyDistance", "App::PropertyFloat"):
            w = QtGui.QDoubleSpinBox()
            w.setDecimals(3)
            w.setSingleStep(0.01 if ptype != "App::PropertyFloat" else 0.1)
            w.setRange(-1000.0 if ptype == "App::PropertyDistance" else 0.0, 10000.0)
            if ptype != "App::PropertyFloat":
                w.setSuffix(" mm")
            w.setValue(float(value.Value) if hasattr(value, "Value") else float(value))
        elif ptype == "App::PropertyFile":
            w = QtGui.QWidget()
            row = QtGui.QHBoxLayout(w)
            row.setContentsMargins(0, 0, 0, 0)
            edit = QtGui.QLineEdit(str(value))
            pick = QtGui.QToolButton()
            pick.setText("...")
            pick.clicked.connect(lambda checked=False, e=edit: self._pick_file(e))
            row.addWidget(edit, 1)
            row.addWidget(pick)
            w.edit = edit
        else:
            w = QtGui.QLineEdit(str(value))
        w.setToolTip(obj.getDocumentationOfProperty(name))
        self.widgets[name] = w
        return w

    def _pick_file(self, edit):
        path, _ = QtGui.QFileDialog.getOpenFileName(None, "Font file", edit.text(), "Fonts (*.ttf *.otf);;All (*)")
        if path:
            edit.setText(path)

    def value(self, name):
        w = self.widgets[name]
        if isinstance(w, QtGui.QComboBox):
            return w.currentText()
        if isinstance(w, QtGui.QCheckBox):
            return w.isChecked()
        if isinstance(w, (QtGui.QSpinBox, QtGui.QDoubleSpinBox)):
            return w.value()
        if hasattr(w, "edit"):
            return w.edit.text()
        return w.text()

    def apply(self):
        """Write changed values; returns the names written."""
        changed = []
        for name in self.widgets:
            if not self.widgets[name].isEnabled():
                continue
            new = self.value(name)
            old = getattr(self.obj, name)
            old_v = float(old.Value) if hasattr(old, "Value") else old
            if isinstance(new, float) and isinstance(old_v, (int, float)) and abs(new - float(old_v)) < 1e-9:
                continue
            if new == old_v:
                continue
            setattr(self.obj, name, new)
            changed.append(name)
        return changed


class StencilTaskPanel:
    current = None  # the open panel (Gui.Control only exposes a C++ wrapper)

    def __init__(self, obj):
        StencilTaskPanel.current = self
        self.obj = obj
        self.doc = obj.Document
        self.doc.openTransaction("Edit stencil")
        self.props = _PropertyWidgets(obj)
        self.form = QtGui.QWidget()
        self.form.setWindowTitle("Stencil: %s" % obj.Label)
        root = QtGui.QVBoxLayout(self.form)
        self.tabs = QtGui.QTabWidget()
        root.addWidget(self.tabs)
        for title, names in TABS:
            page = QtGui.QWidget()
            form = QtGui.QFormLayout(page)
            for name in names:
                if name in obj.PropertiesList:
                    form.addRow(_label(name), self.props.create(name))
            if title == "Apertures":
                self.overrides = QtGui.QPlainTextEdit("\n".join(obj.PadOverrides))
                self.overrides.setToolTip(obj.getDocumentationOfProperty("PadOverrides"))
                self.overrides.setMaximumHeight(90)
                form.addRow("Pad overrides", self.overrides)
            if title == "Alignment":
                self.hole_list = QtGui.QListWidget()
                self.hole_list.setToolTip("Holes for alignment pegs; none checked = automatic choice")
                self._fill_holes()
                form.addRow("Pin holes", self.hole_list)
            self.tabs.addTab(page, title.replace("&&", "&"))
        self.tabs.addTab(self._report_page(), "Report")
        self.summary = QtGui.QLabel()
        self.summary.setWordWrap(True)
        root.addWidget(self.summary)
        self.props.widgets["StencilType"].currentIndexChanged.connect(self._update_enabled)
        self.props.widgets["LayerHeight"].valueChanged.connect(self._update_enabled)
        self.props.widgets["LayerCount"].valueChanged.connect(self._update_enabled)
        if "UseRaft" in self.props.widgets:
            self.props.widgets["UseRaft"].toggled.connect(self._update_enabled)
        self._update_enabled()
        self.refresh()

    # -- building blocks
    def _fill_holes(self):
        self.hole_list.clear()
        try:
            holes = source.board_data(self.obj.Source).holes if self.obj.Source else []
        except Exception as exc:  # missing files: show why, keep the panel usable
            self.hole_list.addItem("drill data unavailable: %s" % exc)
            return
        chosen = set(self.obj.PinHoles)
        used = set(self.obj.PinHolesUsed)
        order = sorted(range(len(holes)), key=lambda i: (holes[i].plated is not False, -holes[i].diameter, i))
        for i in order:
            text = al.describe_hole(i, holes[i]) + ("  (in use)" if i in used else "")
            item = QtGui.QListWidgetItem(text)
            item.setData(QtCore.Qt.UserRole, i)
            item.setFlags(item.flags() | QtCore.Qt.ItemIsUserCheckable)
            item.setCheckState(QtCore.Qt.Checked if i in chosen else QtCore.Qt.Unchecked)
            self.hole_list.addItem(item)

    def _report_page(self):
        page = QtGui.QWidget()
        lay = QtGui.QVBoxLayout(page)
        self.only_warnings = QtGui.QCheckBox("Only pads with warnings")
        self.only_warnings.toggled.connect(self._fill_report)
        lay.addWidget(self.only_warnings)
        self.table = QtGui.QTableWidget(0, len(REPORT_SHOWN))
        self.table.setHorizontalHeaderLabels([REPORT_HEADERS[c] for c in REPORT_SHOWN])
        for c, key in enumerate(REPORT_SHOWN):
            if key in REPORT_TIPS:
                self.table.horizontalHeaderItem(c).setToolTip(REPORT_TIPS[key])
        self.table.setSortingEnabled(False)
        self.table.verticalHeader().setVisible(False)
        self.table.setToolTip("Edit the Override column (off or an offset in mm) and press Apply")
        lay.addWidget(self.table)
        return page

    def _fill_report(self):
        rows = sc.parse_report_lines(list(self.obj.Report))
        if self.only_warnings.isChecked():
            rows = [r for r in rows if r.get("warnings")]
        self.table.setRowCount(len(rows))
        override_col = REPORT_SHOWN.index("override")
        for r, row in enumerate(rows):
            disabled = "disabled" in row.get("warnings", "")
            for c, key in enumerate(REPORT_SHOWN):
                item = QtGui.QTableWidgetItem(row.get(key, ""))
                if c != override_col:
                    item.setFlags(item.flags() & ~QtCore.Qt.ItemIsEditable)
                if disabled:
                    item.setBackground(OFF_BRUSH)
                elif row.get("warnings"):
                    item.setBackground(WARN_BRUSH)
                self.table.setItem(r, c, item)
        self.table.resizeColumnsToContents()
        self.shown_overrides = {row["pad"]: row.get("override", "") for row in rows}

    def _update_enabled(self, *args):
        w = self.props.widgets
        printed = w["StencilType"].currentText() == "Printed"
        w["Thickness"].setEnabled(not printed)
        if printed:
            w["Thickness"].setValue(w["LayerHeight"].value() * w["LayerCount"].value())
        for name in ("LayerHeight", "LayerCount", "ReferenceThickness", "ScalingMode", "NozzleDiameter",
                     "MinOpeningFactor", "PrintXYCompensation"):
            w[name].setEnabled(printed)
        raft = "UseRaft" in w and w["UseRaft"].isChecked()
        for name in bambu.PROPERTY_NAMES:
            if name in w:
                w[name].setEnabled(printed and (raft or name not in bambu.RAFT_PROPERTIES))

    def refresh(self):
        self._fill_report()
        lines = list(self.obj.Warnings)
        self.summary.setText(
            "%d pads, %d apertures, %d openings. %s"
            % (self.obj.PadCount, self.obj.ApertureCount, self.obj.OpeningCount,
               ("Warnings: " + "; ".join(lines)) if lines else "No warnings.")
        )

    # -- apply
    def table_edits(self):
        edits = {}
        col = REPORT_SHOWN.index("override")
        for r in range(self.table.rowCount()):
            pad = self.table.item(r, 0).text()
            text = self.table.item(r, col).text().strip()
            if text != self.shown_overrides.get(pad, ""):
                edits[pad] = text
        return edits

    def apply(self):
        self.props.apply()
        lines = [ln for ln in self.overrides.toPlainText().splitlines() if ln.strip()]
        lines, errors = ap.merge_overrides(lines, self.table_edits())
        if errors:
            App.Console.PrintWarning("Stencil overrides: %s\n" % "; ".join(errors))
        if lines != list(self.obj.PadOverrides):
            self.obj.PadOverrides = lines
        picked = []
        for k in range(self.hole_list.count()):
            item = self.hole_list.item(k)
            idx = item.data(QtCore.Qt.UserRole)
            if idx is not None and item.checkState() == QtCore.Qt.Checked:
                picked.append(int(idx))
        if sorted(picked) != sorted(self.obj.PinHoles):
            self.obj.PinHoles = sorted(picked)
        self.doc.recompute()
        self.overrides.setPlainText("\n".join(self.obj.PadOverrides))
        self._fill_holes()
        self.refresh()

    # -- task dialog protocol
    def getStandardButtons(self):
        return QtGui.QDialogButtonBox.Ok | QtGui.QDialogButtonBox.Apply | QtGui.QDialogButtonBox.Cancel

    def clicked(self, button):
        if _as_int(button) == _as_int(QtGui.QDialogButtonBox.Apply):
            self.apply()

    def accept(self):
        self.apply()
        self.doc.commitTransaction()
        self._close()
        return True

    def reject(self):
        self.doc.abortTransaction()
        self.doc.recompute()
        self._close()
        return True

    def _close(self):
        StencilTaskPanel.current = None
        gdoc = Gui.getDocument(self.doc.Name)
        if gdoc is not None and gdoc.getInEdit() is not None:
            gdoc.resetEdit()
        else:
            Gui.Control.closeDialog()
