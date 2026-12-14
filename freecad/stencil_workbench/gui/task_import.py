# SPDX-License-Identifier: LGPL-2.1-or-later
"""Task panel: pick a fabrication directory, review/override detected layers,
create the PcbSource (and optional previews)."""

import os

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtGui

from ..core import layers
from ..fcad import source

DEFAULT_PREVIEWS = ("copper_top", "silk_top", "paste_top")


class ImportTaskPanel:
    def __init__(self, directory=""):
        self.form = QtGui.QWidget()
        self.form.setWindowTitle("Import Gerbers")
        root = QtGui.QVBoxLayout(self.form)

        row = QtGui.QHBoxLayout()
        self.dir_edit = QtGui.QLineEdit(directory)
        self.dir_edit.setPlaceholderText("Directory with Gerber/Excellon files or a .gbrjob")
        browse = QtGui.QPushButton("...")
        browse.setToolTip("Choose the fabrication output directory")
        detect = QtGui.QPushButton("Detect")
        row.addWidget(QtGui.QLabel("Directory"))
        row.addWidget(self.dir_edit, 1)
        row.addWidget(browse)
        row.addWidget(detect)
        root.addLayout(row)
        browse.clicked.connect(self.choose_directory)
        detect.clicked.connect(self.detect)

        box = QtGui.QGroupBox("Layers (detected, editable)")
        grid = QtGui.QGridLayout(box)
        self.role_edits = {}
        for i, (_, role) in enumerate(source.FILE_PROPS):
            grid.addWidget(QtGui.QLabel(layers.ROLE_LABELS[role]), i, 0)
            edit = QtGui.QLineEdit()
            grid.addWidget(edit, i, 1)
            pick = QtGui.QToolButton()
            pick.setText("...")
            pick.clicked.connect(lambda checked=False, r=role: self.choose_file(r))
            grid.addWidget(pick, i, 2)
            self.role_edits[role] = edit
        root.addWidget(box)

        form = QtGui.QFormLayout()
        self.thickness = QtGui.QDoubleSpinBox()
        self.thickness.setRange(0.1, 10.0)
        self.thickness.setDecimals(3)
        self.thickness.setSingleStep(0.1)
        self.thickness.setSuffix(" mm")
        self.thickness.setValue(1.6)
        form.addRow("Board thickness", self.thickness)
        self.center = QtGui.QCheckBox("Center board on origin")
        self.center.setChecked(True)
        self.center.setToolTip("Move the board centre (outline bounding box) to X/Y 0; off keeps the Gerber "
                               "coordinates. Can be changed later with the PCB's CenterOnOrigin property.")
        form.addRow("", self.center)
        root.addLayout(form)

        prev = QtGui.QGroupBox("Preview layers (flat, colored)")
        pl = QtGui.QGridLayout(prev)
        self.preview_checks = {}
        for i, role in enumerate(source.PREVIEW_ROLES):
            cb = QtGui.QCheckBox(layers.ROLE_LABELS[role])
            cb.setChecked(role in DEFAULT_PREVIEWS)
            pl.addWidget(cb, i // 2, i % 2)
            self.preview_checks[role] = cb
        root.addWidget(prev)

        self.status = QtGui.QLabel("")
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        root.addStretch(1)
        self.project = None
        if directory:
            self.detect()

    # -- actions
    def choose_directory(self):
        d = QtGui.QFileDialog.getExistingDirectory(self.form, "Fabrication directory", self.dir_edit.text())
        if d:
            self.dir_edit.setText(d)
            self.detect()

    def choose_file(self, role):
        start = self.role_edits[role].text() or self.dir_edit.text()
        path, _ = QtGui.QFileDialog.getOpenFileName(self.form, layers.ROLE_LABELS[role], start)
        if path:
            self.role_edits[role].setText(path)

    def detect(self):
        path = self.dir_edit.text().strip()
        if not path or not os.path.exists(path):
            self.status.setText("Directory not found.")
            return
        ls = layers.detect_layers(path)
        for role, edit in self.role_edits.items():
            edit.setText(ls.files.get(role, ""))
            edit.setToolTip("detected via %s" % ls.how[role] if role in ls.how else "not found")
        if ls.board_thickness:
            self.thickness.setValue(ls.board_thickness)
        self.project = ls.project
        for role, cb in self.preview_checks.items():
            cb.setEnabled(role in ls.files)
        found = ", ".join(layers.ROLE_LABELS[r] for r in layers.ROLES if r in ls.files)
        text = "Found: %s." % (found or "nothing")
        if "paste_top" not in ls.files and "paste_bottom" not in ls.files:
            text += " No paste layer found."
        if ls.warnings:
            text += "\nWarnings: " + "; ".join(ls.warnings)
        self.status.setText(text)

    def layerset(self):
        ls = layers.LayerSet()
        for role, edit in self.role_edits.items():
            p = edit.text().strip()
            if p:
                ls.files[role] = p
                ls.how[role] = "user"
        ls.board_thickness = self.thickness.value()
        ls.project = self.project
        return ls

    # -- task dialog protocol
    def getStandardButtons(self):
        return QtGui.QDialogButtonBox.Ok | QtGui.QDialogButtonBox.Cancel

    def accept(self):
        ls = self.layerset()
        if not ls.files:
            self.status.setText("Select at least a paste layer or an outline.")
            return False
        doc = App.ActiveDocument or App.newDocument(ls.project or "Stencil")
        roles = [r for r, cb in self.preview_checks.items() if cb.isChecked() and cb.isEnabled() and r in ls.files]
        doc.openTransaction("Import Gerbers")
        try:
            src, _, _ = source.import_directory(doc, self.dir_edit.text(), roles, layerset=ls,
                                                center_on_origin=self.center.isChecked())
            doc.recompute()
        finally:
            doc.commitTransaction()
        self.created = src
        Gui.Control.closeDialog()
        if Gui.ActiveDocument and Gui.ActiveDocument.ActiveView:
            Gui.SendMsgToActiveView("ViewFit")
        return True

    def reject(self):
        Gui.Control.closeDialog()
        return True

    def isAllowedAlterDocument(self):
        return True

    def needsFullSpace(self):
        return False

