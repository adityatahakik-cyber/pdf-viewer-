"""Preferences: defaults, markup, keyboard shortcuts, appearance."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence, QPixmap, QColor, QIcon
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QGridLayout,
                               QLabel, QComboBox, QCheckBox, QTabWidget, QWidget,
                               QPushButton, QDialogButtonBox, QGroupBox,
                               QTreeWidget, QTreeWidgetItem, QLineEdit,
                               QKeySequenceEdit, QMessageBox, QDoubleSpinBox,
                               QHeaderView, QAbstractItemView,
                               QStyledItemDelegate)

from .annotations import COLORS, STAMPS

FIT_CHOICES = [("Fit Page", "page"), ("Fit Width", "width"), ("Actual Size (100%)", "actual")]
MODE_CHOICES = [("Single Page", "single"), ("Continuous", "continuous"),
                ("Two Page", "facing")]
SIDEBAR_CHOICES = [("Bookmarks, when the document has them", "auto"),
                   ("Always the Pages panel", "pages")]
THUMB_CHOICES = [("Small", "small"), ("Medium", "medium"), ("Large", "large")]
TEXT_CHOICES = [("Small", "small"), ("Normal", "normal"),
                ("Large", "large"), ("Larger", "larger")]
READING_CHOICES = [("Normal", "normal"), ("Night (light on dark)", "night"),
                   ("Sepia (warm paper)", "sepia")]
DATE_CHOICES = [("25-11-2026", "%d-%m-%Y"), ("25/11/2026", "%d/%m/%Y"),
                ("25 Nov 2026", "%d %b %Y"), ("2026-11-25", "%Y-%m-%d"),
                ("11/25/2026", "%m/%d/%Y")]

DEFAULTS = {
    "default_fit": "page", "always_default_zoom": False,
    "default_mode": "continuous", "sidebar_start": "auto",
    "restore_session": True,
    "default_color": "red", "default_stamp": "APPROVED", "pen_width": 1.8,
    "date_format": "%d-%m-%Y",
    "show_forms": True, "thumb_size": "medium", "reading_mode": "normal",
    "text_size": "normal",
}


def clean_name(text):
    t = (text or "").replace("&", "")
    return t[:-3].strip() if t.endswith("...") else t.strip()


def _combo(choices, current):
    box = QComboBox()
    for label, value in choices:
        box.addItem(label, value)
    i = box.findData(current)
    box.setCurrentIndex(i if i >= 0 else 0)
    return box


class ShortcutDelegate(QStyledItemDelegate):
    """Lets the Shortcut cell be edited in place by pressing the new keys."""

    def __init__(self, dialog):
        super().__init__(dialog)
        self.dialog = dialog

    def createEditor(self, parent, option, index):
        if index.column() != 1:
            return None
        ed = QKeySequenceEdit(parent)
        try:
            ed.setMaximumSequenceLength(1)
        except Exception:
            pass
        ed.editingFinished.connect(lambda: self._done(ed))
        return ed

    def _done(self, ed):
        # The editor reports "finished" on the key press and again when it
        # loses focus; act on the first only.
        if getattr(ed, "_committed", False):
            return
        ed._committed = True
        self.commitData.emit(ed)
        self.closeEditor.emit(ed)

    def setEditorData(self, editor, index):
        key = index.sibling(index.row(), 0).data(Qt.ItemDataRole.UserRole)
        editor.setKeySequence(QKeySequence(self.dialog.work.get(key, "")))

    def setModelData(self, editor, model, index):
        key = index.sibling(index.row(), 0).data(Qt.ItemDataRole.UserRole)
        seq = editor.keySequence().toString(QKeySequence.SequenceFormat.PortableText)
        # applied after the editor has closed, so a question box can be shown
        QTimer.singleShot(0, lambda: self.dialog.commit_inline(key, seq))


class PreferencesDialog(QDialog):
    """values: current settings. commands: list of (key, name, current, default)."""

    def __init__(self, values, commands, start_tab=0, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Preferences")
        self.resize(600, 540)
        v = dict(DEFAULTS)
        v.update({k: values[k] for k in values if values[k] is not None})
        lay = QVBoxLayout(self)
        self.tabs = QTabWidget()
        lay.addWidget(self.tabs)

        # ---------------- General ----------------
        gen = QWidget()
        gl = QVBoxLayout(gen)
        box = QGroupBox("When a document opens")
        g = QGridLayout(box)
        g.addWidget(QLabel("Zoom:"), 0, 0)
        self.fit = _combo(FIT_CHOICES, v["default_fit"])
        g.addWidget(self.fit, 0, 1)
        self.always_fit = QCheckBox("Use this zoom every time, even for files opened before")
        self.always_fit.setChecked(bool(v["always_default_zoom"]))
        g.addWidget(self.always_fit, 1, 1)
        note = QLabel("Left unticked, a file you have opened before returns to the "
                      "page and zoom you left it at.")
        note.setWordWrap(True)
        note.setStyleSheet("color:#555;")
        g.addWidget(note, 2, 1)
        g.addWidget(QLabel("Page layout:"), 3, 0)
        self.mode = _combo(MODE_CHOICES, v["default_mode"])
        g.addWidget(self.mode, 3, 1)
        g.addWidget(QLabel("Side panel shows:"), 4, 0)
        self.sidebar = _combo(SIDEBAR_CHOICES, v["sidebar_start"])
        g.addWidget(self.sidebar, 4, 1)
        g.setColumnStretch(1, 1)
        gl.addWidget(box)
        box = QGroupBox("When PDF_Viewer starts")
        g = QVBoxLayout(box)
        self.session = QCheckBox("Reopen the documents that were open last time")
        self.session.setChecked(bool(v["restore_session"]))
        g.addWidget(self.session)
        gl.addWidget(box)
        gl.addStretch(1)
        self.tabs.addTab(gen, "General")

        # ---------------- Markup ----------------
        mk = QWidget()
        ml = QVBoxLayout(mk)
        box = QGroupBox("Starting values for markup tools")
        g = QGridLayout(box)
        g.addWidget(QLabel("Colour:"), 0, 0)
        self.color = QComboBox()
        for name, rgb in COLORS.items():
            pm = QPixmap(14, 14)
            pm.fill(QColor(int(rgb[0] * 255), int(rgb[1] * 255), int(rgb[2] * 255)))
            self.color.addItem(QIcon(pm), name.capitalize(), name)
        self.color.setCurrentIndex(max(0, self.color.findData(v["default_color"])))
        g.addWidget(self.color, 0, 1)
        g.addWidget(QLabel("Stamp:"), 1, 0)
        self.stamp = QComboBox()
        self.stamp.addItems(STAMPS)
        self.stamp.setCurrentIndex(max(0, self.stamp.findText(v["default_stamp"])))
        g.addWidget(self.stamp, 1, 1)
        g.addWidget(QLabel("Line thickness:"), 2, 0)
        self.pen = QDoubleSpinBox()
        self.pen.setRange(0.5, 8.0)
        self.pen.setSingleStep(0.2)
        self.pen.setDecimals(1)
        self.pen.setSuffix(" pt")
        self.pen.setValue(float(v["pen_width"]))
        g.addWidget(self.pen, 2, 1)
        g.addWidget(QLabel("Date stamp format:"), 3, 0)
        self.datefmt = _combo(DATE_CHOICES, v["date_format"])
        g.addWidget(self.datefmt, 3, 1)
        g.setColumnStretch(1, 1)
        ml.addWidget(box)
        ml.addStretch(1)
        self.tabs.addTab(mk, "Markup")

        # ---------------- Shortcuts ----------------
        self.defaults = {key: default for key, _, _, default in commands}
        self.names = {key: name for key, name, _, _ in commands}
        self.work = {key: cur for key, _, cur, _ in commands}
        sc = QWidget()
        sl = QVBoxLayout(sc)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Type to find a command")
        self.filter.setClearButtonEnabled(True)
        self.filter.textChanged.connect(self._apply_filter)
        sl.addWidget(self.filter)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Command", "Shortcut"])
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(True)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree.setColumnWidth(1, 170)
        self.tree.setItemDelegate(ShortcutDelegate(self))
        self.tree.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked
                                  | QAbstractItemView.EditTrigger.EditKeyPressed)
        for key, name, _, _ in sorted(commands, key=lambda c: c[1].lower()):
            it = QTreeWidgetItem([name, ""])
            it.setData(0, Qt.ItemDataRole.UserRole, key)
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsEditable)
            self.tree.addTopLevelItem(it)
        sl.addWidget(self.tree, 1)
        row2 = QHBoxLayout()
        hint = QLabel("Double-click a shortcut and press the new keys. "
                      "Press Backspace to leave a command with no shortcut.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#555;")
        row2.addWidget(hint, 1)
        reset_all = QPushButton("Reset All to Default")
        reset_all.clicked.connect(self._reset_all)
        row2.addWidget(reset_all)
        sl.addLayout(row2)
        self.tabs.addTab(sc, "Shortcuts")
        self._refresh_rows()
        if self.tree.topLevelItemCount():
            self.tree.setCurrentItem(self.tree.topLevelItem(0))

        # ---------------- Appearance ----------------
        ap = QWidget()
        al = QVBoxLayout(ap)
        box = QGroupBox("Pages")
        g = QGridLayout(box)
        g.addWidget(QLabel("Reading mode:"), 0, 0)
        self.reading = _combo(READING_CHOICES, v["reading_mode"])
        g.addWidget(self.reading, 0, 1)
        rn = QLabel("Night and sepia only change how pages look on screen. "
                    "The file and anything you print stay as they are.")
        rn.setWordWrap(True)
        rn.setStyleSheet("color:#555;")
        g.addWidget(rn, 1, 1)
        self.forms = QCheckBox("Shade fillable form fields in light blue")
        self.forms.setChecked(bool(v["show_forms"]))
        g.addWidget(self.forms, 2, 1)
        g.setColumnStretch(1, 1)
        al.addWidget(box)
        box = QGroupBox("Menus and buttons")
        g = QGridLayout(box)
        g.addWidget(QLabel("Text size:"), 0, 0)
        self.text_size = _combo(TEXT_CHOICES, v["text_size"])
        g.addWidget(self.text_size, 0, 1)
        tn = QLabel("Changes the menus, ribbon and panels. Takes effect when "
                    "PDF_Viewer is started again.")
        tn.setWordWrap(True)
        tn.setStyleSheet("color:#555;")
        g.addWidget(tn, 1, 1)
        g.setColumnStretch(1, 1)
        al.addWidget(box)
        box = QGroupBox("Pages panel")
        g = QGridLayout(box)
        g.addWidget(QLabel("Thumbnail size:"), 0, 0)
        self.thumb = _combo(THUMB_CHOICES, v["thumb_size"])
        g.addWidget(self.thumb, 0, 1)
        g.setColumnStretch(1, 1)
        al.addWidget(box)
        al.addStretch(1)
        self.tabs.addTab(ap, "Appearance")

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        self.tabs.setCurrentIndex(start_tab)

    # ---- shortcut editor --------------------------------------------------
    @staticmethod
    def _native(seq):
        return QKeySequence(seq).toString(QKeySequence.SequenceFormat.NativeText) if seq else ""

    def _refresh_rows(self):
        for i in range(self.tree.topLevelItemCount()):
            it = self.tree.topLevelItem(i)
            key = it.data(0, Qt.ItemDataRole.UserRole)
            it.setText(1, self._native(self.work.get(key, "")))

    def _apply_filter(self, text):
        t = text.strip().lower()
        for i in range(self.tree.topLevelItemCount()):
            it = self.tree.topLevelItem(i)
            hit = (t in it.text(0).lower()) or (t in it.text(1).lower())
            it.setHidden(bool(t) and not hit)

    def set_shortcut(self, key, seq):
        """Give key the shortcut seq. Returns False if the user backed out."""
        if seq:
            clash = [k for k, v in self.work.items() if v == seq and k != key]
            if clash:
                other = self.names.get(clash[0], clash[0])
                ret = QMessageBox.question(
                    self, "Preferences",
                    "%s is already the shortcut for \"%s\".\n\n"
                    "Move it to \"%s\"? \"%s\" will be left without a shortcut."
                    % (self._native(seq), other, self.names.get(key, key), other),
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
                if ret != QMessageBox.StandardButton.Yes:
                    return False
                for k in clash:
                    self.work[k] = ""
        self.work[key] = seq
        self._refresh_rows()
        return True

    def commit_inline(self, key, seq):
        """Called when a Shortcut cell has been edited in place."""
        if seq == "Backspace":
            seq = ""                       # Backspace means: no shortcut
        if seq == self.work.get(key, ""):
            return
        self.set_shortcut(key, seq)        # asks first if the keys are taken
        self._refresh_rows()

    def _reset_all(self):
        ret = QMessageBox.question(self, "Preferences",
                                   "Put every shortcut back to how it came?",
                                   QMessageBox.StandardButton.Yes
                                   | QMessageBox.StandardButton.No)
        if ret == QMessageBox.StandardButton.Yes:
            self.work = dict(self.defaults)
            self._refresh_rows()

    # ---- results ----------------------------------------------------------
    def shortcut_overrides(self):
        """Only the commands whose shortcut differs from the original."""
        return {k: v for k, v in self.work.items() if v != self.defaults.get(k, "")}

    def values(self):
        return {
            "default_fit": self.fit.currentData(),
            "always_default_zoom": self.always_fit.isChecked(),
            "default_mode": self.mode.currentData(),
            "sidebar_start": self.sidebar.currentData(),
            "restore_session": self.session.isChecked(),
            "default_color": self.color.currentData(),
            "default_stamp": self.stamp.currentText(),
            "pen_width": round(self.pen.value(), 1),
            "date_format": self.datefmt.currentData(),
            "show_forms": self.forms.isChecked(),
            "thumb_size": self.thumb.currentData(),
            "text_size": self.text_size.currentData(),
            "reading_mode": self.reading.currentData(),
        }
