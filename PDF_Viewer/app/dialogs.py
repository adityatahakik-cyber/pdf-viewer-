"""Dialogs for Phase 3 page operations: merge, split, extract, export."""
import os
import re

from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel,
                               QLineEdit, QPushButton, QComboBox, QSpinBox,
                               QDoubleSpinBox, QCheckBox, QRadioButton,
                               QButtonGroup, QGroupBox, QListWidget,
                               QListWidgetItem, QFileDialog, QMessageBox,
                               QDialogButtonBox, QGridLayout, QWidget,
                               QFrame, QProgressDialog, QApplication)

from . import icons
from . import printing

# ---------------------------------------------------------------------------
# page-range helper used by several dialogs
# ---------------------------------------------------------------------------
_RANGE_TOKEN = re.compile(r"^\s*(\d+)\s*(?:-\s*(\d+))?\s*$")


def parse_page_range(text, page_count):
    """Parse a page range like '1,3,5-10' into a sorted list of 0-based indices.

    Returns [] if empty or invalid. Out-of-range indices are clamped.
    """
    if not text or not text.strip():
        return []
    out = set()
    for piece in text.split(","):
        m = _RANGE_TOKEN.match(piece)
        if not m:
            return None  # invalid
        a = int(m.group(1))
        b = int(m.group(2)) if m.group(2) else a
        if b < a:
            a, b = b, a
        for p in range(a, b + 1):
            if 1 <= p <= page_count:
                out.add(p - 1)
    return sorted(out)


def format_page_range(indices):
    """Format a list of 0-based page indices back into a 1-based range string."""
    if not indices:
        return ""
    pages = sorted(set(indices))
    out = []
    i = 0
    while i < len(pages):
        j = i
        while j + 1 < len(pages) and pages[j + 1] == pages[j] + 1:
            j += 1
        a, b = pages[i] + 1, pages[j] + 1
        out.append("%d" % a if a == b else "%d-%d" % (a, b))
        i = j + 1
    return ", ".join(out)


# ---------------------------------------------------------------------------
# page-range selector widget (reused)
# ---------------------------------------------------------------------------
class PageRangeWidget(QGroupBox):
    """Radio buttons: All / Current / Range + custom field."""
    def __init__(self, page_count, current_page=0, title="Page range"):
        super().__init__(title)
        self.page_count = page_count
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        self.all_rb = QRadioButton("All pages (%d)" % page_count)
        self.cur_rb = QRadioButton("Current page (%d)" % (current_page + 1))
        self.rng_rb = QRadioButton("Pages:")
        self.all_rb.setChecked(True)
        lay.addWidget(self.all_rb)
        lay.addWidget(self.cur_rb)
        row = QHBoxLayout()
        row.addWidget(self.rng_rb)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("e.g.  1,3,5-10")
        row.addWidget(self.edit, 1)
        lay.addLayout(row)
        self.current_page = current_page
        self.edit.textChanged.connect(lambda _: self.rng_rb.setChecked(True))

    def selected_pages(self):
        """Return the 0-based page indices currently chosen, or None if the
        custom range is invalid."""
        if self.all_rb.isChecked():
            return list(range(self.page_count))
        if self.cur_rb.isChecked():
            return [self.current_page]
        pages = parse_page_range(self.edit.text(), self.page_count)
        return pages  # may be None (invalid) or [] (empty)


# ---------------------------------------------------------------------------
# Extract Pages dialog
# ---------------------------------------------------------------------------
class ExtractDialog(QDialog):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setWindowTitle("Extract Pages")
        self.setMinimumWidth(380)
        lay = QVBoxLayout(self)
        self.range_widget = PageRangeWidget(ctx.count, _current_page(parent),
                                            "Pages to extract")
        lay.addWidget(self.range_widget)
        self.each_page = QCheckBox("Save each page as a separate file")
        lay.addWidget(self.each_page)
        self.delete_after = QCheckBox("Delete extracted pages from this document")
        lay.addWidget(self.delete_after)
        self.namebox = QGroupBox("File names")
        nl = QGridLayout(self.namebox)
        nl.addWidget(QLabel("Name:"), 0, 0)
        self.name_edit = QLineEdit(os.path.splitext(ctx.name)[0])
        nl.addWidget(self.name_edit, 0, 1)
        self.name_hint = QLabel("Saved as  name_p001.pdf,  name_p002.pdf  ...")
        self.name_hint.setStyleSheet("color:#555;")
        nl.addWidget(self.name_hint, 1, 1)
        lay.addWidget(self.namebox)
        self.namebox.setVisible(False)
        self.each_page.toggled.connect(self.namebox.setVisible)
        self.name_edit.textChanged.connect(lambda _: self._update_hint())
        self._update_hint()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def _update_hint(self):
        self.name_hint.setText("Saved as  %s_p001.pdf,  %s_p002.pdf  ..."
                               % (self.file_stem(), self.file_stem()))

    def file_stem(self):
        return safe_stem((self.name_edit.text() or "").strip()) or "page"


# ---------------------------------------------------------------------------
# Combine PDFs dialog
# ---------------------------------------------------------------------------
class CombineDialog(QDialog):
    def __init__(self, initial_paths=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Combine PDFs")
        self.resize(560, 420)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Files to combine, in order:"))
        self.list = QListWidget()
        self.list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        lay.addWidget(self.list, 1)
        if initial_paths:
            for p in initial_paths:
                self._add_path(p)
        btn_row = QHBoxLayout()
        add_btn = QPushButton("Add Files...")
        add_btn.clicked.connect(self._add_files)
        rm_btn = QPushButton("Remove")
        rm_btn.clicked.connect(self._remove)
        up_btn = QPushButton("Move Up")
        up_btn.clicked.connect(lambda: self._move(-1))
        dn_btn = QPushButton("Move Down")
        dn_btn.clicked.connect(lambda: self._move(+1))
        btn_row.addWidget(add_btn)
        btn_row.addWidget(rm_btn)
        btn_row.addWidget(up_btn)
        btn_row.addWidget(dn_btn)
        btn_row.addStretch(1)
        lay.addLayout(btn_row)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Combine...")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def _add_path(self, path):
        it = QListWidgetItem(os.path.basename(path))
        it.setToolTip(path)
        it.setData(Qt.ItemDataRole.UserRole, path)
        self.list.addItem(it)

    def _add_files(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Add PDFs", "",
                                                 "PDF files (*.pdf)")
        for p in paths:
            self._add_path(p)

    def _remove(self):
        for it in self.list.selectedItems():
            self.list.takeItem(self.list.row(it))

    def _move(self, d):
        rows = sorted((self.list.row(i) for i in self.list.selectedItems()),
                      reverse=(d > 0))
        for r in rows:
            nr = r + d
            if 0 <= nr < self.list.count():
                it = self.list.takeItem(r)
                self.list.insertItem(nr, it)
                it.setSelected(True)

    def paths(self):
        return [self.list.item(i).data(Qt.ItemDataRole.UserRole)
                for i in range(self.list.count())]


# ---------------------------------------------------------------------------
# Split PDF dialog
# ---------------------------------------------------------------------------
class SplitDialog(QDialog):
    def __init__(self, page_count, default_stem="", parent=None):
        super().__init__(parent)
        self.setWindowTitle("Split PDF")
        self.setMinimumWidth(380)
        self.page_count = page_count
        lay = QVBoxLayout(self)
        box = QGroupBox("How to split")
        bl = QVBoxLayout(box)
        self.by_chunk = QRadioButton("Into chunks of")
        self.by_pages = QRadioButton("Into files with these pages:")
        self.single = QRadioButton("One PDF per page")
        self.by_chunk.setChecked(True)
        chunk_row = QHBoxLayout()
        chunk_row.addWidget(self.by_chunk)
        self.chunk_size = QSpinBox()
        self.chunk_size.setRange(1, max(1, page_count))
        self.chunk_size.setValue(min(10, page_count))
        chunk_row.addWidget(self.chunk_size)
        chunk_row.addWidget(QLabel("page(s) each"))
        chunk_row.addStretch(1)
        bl.addLayout(chunk_row)
        rng_row = QHBoxLayout()
        rng_row.addWidget(self.by_pages)
        self.ranges_edit = QLineEdit()
        self.ranges_edit.setPlaceholderText("e.g.  1-5, 6-10, 11-20")
        self.ranges_edit.textChanged.connect(lambda _: self.by_pages.setChecked(True))
        rng_row.addWidget(self.ranges_edit, 1)
        bl.addLayout(rng_row)
        bl.addWidget(self.single)
        lay.addWidget(box)
        namebox = QGroupBox("File names")
        nl = QGridLayout(namebox)
        nl.addWidget(QLabel("Name:"), 0, 0)
        self.name_edit = QLineEdit(default_stem or "split")
        nl.addWidget(self.name_edit, 0, 1)
        self.name_hint = QLabel()
        self.name_hint.setStyleSheet("color:#555;")
        nl.addWidget(self.name_hint, 1, 1)
        lay.addWidget(namebox)
        self.name_edit.textChanged.connect(self._update_hint)
        for b in (self.by_chunk, self.by_pages, self.single):
            b.toggled.connect(lambda _=False: self._update_hint())
        self._update_hint()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._maybe_accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def _maybe_accept(self):
        if self.by_pages.isChecked():
            ranges = self.ranges()
            if not ranges:
                QMessageBox.warning(self, "Split PDF",
                                    "Please enter page ranges like  1-5, 6-10")
                return
        self.accept()

    def _update_hint(self):
        stem = self.file_stem()
        if self.by_pages.isChecked():
            self.name_hint.setText("Saved as  %s_part01.pdf,  %s_part02.pdf  ..."
                                   % (stem, stem))
        else:
            self.name_hint.setText("Saved as  %s_001-010.pdf,  %s_011-020.pdf  ..."
                                   % (stem, stem))

    def file_stem(self):
        return safe_stem((self.name_edit.text() or "").strip()) or "split"

    def naming_pattern(self):
        """Pattern for page_ops.split_pdf / split_by_ranges."""
        stem = self.file_stem()
        if self.by_pages.isChecked():
            return stem + "_part{i:02d}.pdf"
        return stem + "_{a:03d}-{b:03d}.pdf"

    def mode(self):
        if self.by_chunk.isChecked():
            return "chunk"
        if self.by_pages.isChecked():
            return "ranges"
        return "single"

    def chunk(self):
        return self.chunk_size.value()

    def ranges(self):
        out = []
        for piece in self.ranges_edit.text().split(","):
            m = _RANGE_TOKEN.match(piece)
            if not m:
                return []
            a = int(m.group(1))
            b = int(m.group(2)) if m.group(2) else a
            if b < a:
                a, b = b, a
            if 1 <= a <= self.page_count and 1 <= b <= self.page_count:
                out.append((a, b))
        return out


# ---------------------------------------------------------------------------
# Export Pages as Images dialog
# ---------------------------------------------------------------------------
class ExportImagesDialog(QDialog):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setWindowTitle("Export Pages as Images")
        self.setMinimumWidth(380)
        lay = QVBoxLayout(self)
        self.range_widget = PageRangeWidget(ctx.count, _current_page(parent),
                                            "Pages to export")
        lay.addWidget(self.range_widget)
        opts = QGroupBox("Image settings")
        gl = QGridLayout(opts)
        gl.addWidget(QLabel("Format:"), 0, 0)
        self.fmt = QComboBox()
        self.fmt.addItems(["PNG", "JPG"])
        gl.addWidget(self.fmt, 0, 1)
        gl.addWidget(QLabel("Resolution:"), 1, 0)
        self.dpi = QComboBox()
        self.dpi.addItems(["72 dpi (screen)", "150 dpi", "200 dpi",
                           "300 dpi (print)", "600 dpi (high)"])
        self.dpi.setCurrentIndex(2)
        gl.addWidget(self.dpi, 1, 1)
        lay.addWidget(opts)
        namebox = QGroupBox("File names")
        nl = QGridLayout(namebox)
        nl.addWidget(QLabel("Name:"), 0, 0)
        self.name_edit = QLineEdit(os.path.splitext(ctx.name)[0])
        nl.addWidget(self.name_edit, 0, 1)
        self.name_hint = QLabel()
        self.name_hint.setStyleSheet("color:#555;")
        nl.addWidget(self.name_hint, 1, 1)
        lay.addWidget(namebox)
        self.name_edit.textChanged.connect(self._update_hint)
        self.fmt.currentIndexChanged.connect(lambda _: self._update_hint())
        self._update_hint()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def _update_hint(self):
        self.name_hint.setText("Saved as  %s_p001.%s,  %s_p002.%s  and so on"
                               % (self.file_stem(), self.selected_format(),
                                  self.file_stem(), self.selected_format()))

    def file_stem(self):
        t = (self.name_edit.text() or "").strip()
        return safe_stem(t) or "page"

    def selected_format(self):
        return self.fmt.currentText().lower()

    def selected_dpi(self):
        return [72, 150, 200, 300, 600][self.dpi.currentIndex()]


# ---------------------------------------------------------------------------
# Images to PDF dialog
# ---------------------------------------------------------------------------
PAGE_SIZE_CHOICES = [
    ("Match image size", None),
    ("A4 portrait", (595, 842)),
    ("A4 landscape", (842, 595)),
    ("A3 portrait", (842, 1191)),
    ("A3 landscape", (1191, 842)),
    ("Letter portrait", (612, 792)),
    ("Letter landscape", (792, 612)),
]


class ImagesToPdfDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Create PDF from Images")
        self.resize(560, 460)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Images (one page each, in order):"))
        self.list = QListWidget()
        self.list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        lay.addWidget(self.list, 1)
        btn_row = QHBoxLayout()
        add_btn = QPushButton("Add Images...")
        add_btn.clicked.connect(self._add_images)
        rm_btn = QPushButton("Remove")
        rm_btn.clicked.connect(self._remove)
        up_btn = QPushButton("Move Up")
        up_btn.clicked.connect(lambda: self._move(-1))
        dn_btn = QPushButton("Move Down")
        dn_btn.clicked.connect(lambda: self._move(+1))
        btn_row.addWidget(add_btn)
        btn_row.addWidget(rm_btn)
        btn_row.addWidget(up_btn)
        btn_row.addWidget(dn_btn)
        btn_row.addStretch(1)
        lay.addLayout(btn_row)
        opts = QGroupBox("Page settings")
        gl = QGridLayout(opts)
        gl.addWidget(QLabel("Page size:"), 0, 0)
        self.size = QComboBox()
        for name, _ in PAGE_SIZE_CHOICES:
            self.size.addItem(name)
        gl.addWidget(self.size, 0, 1)
        gl.addWidget(QLabel("Margin (mm):"), 1, 0)
        self.margin = QDoubleSpinBox()
        self.margin.setRange(0, 50)
        self.margin.setDecimals(1)
        self.margin.setValue(0.0)
        gl.addWidget(self.margin, 1, 1)
        lay.addWidget(opts)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Create PDF...")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def _add_images(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Add images", "",
            "Images (*.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff *.webp)")
        for p in paths:
            it = QListWidgetItem(os.path.basename(p))
            it.setToolTip(p)
            it.setData(Qt.ItemDataRole.UserRole, p)
            self.list.addItem(it)

    def _remove(self):
        for it in self.list.selectedItems():
            self.list.takeItem(self.list.row(it))

    def _move(self, d):
        rows = sorted((self.list.row(i) for i in self.list.selectedItems()),
                      reverse=(d > 0))
        for r in rows:
            nr = r + d
            if 0 <= nr < self.list.count():
                it = self.list.takeItem(r)
                self.list.insertItem(nr, it)
                it.setSelected(True)

    def paths(self):
        return [self.list.item(i).data(Qt.ItemDataRole.UserRole)
                for i in range(self.list.count())]

    def page_size(self):
        return PAGE_SIZE_CHOICES[self.size.currentIndex()][1]

    def margin_mm(self):
        return self.margin.value()


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------
def _current_page(parent):
    """Find the page the user is actually looking at.

    The MainWindow is nested inside the custom XP frame, so walking up the
    parent chain from a dialog does not reach it. Search the widget tree
    instead, then fall back to scanning every top-level window.
    """
    # 1. search downward from the dialog's top-level window
    try:
        root = parent.window() if parent is not None else None
        if root is not None:
            if hasattr(root, "active_view"):
                v = root.active_view()
                if v is not None:
                    return v.cur_page
            for w in root.findChildren(QWidget):
                if hasattr(w, "active_view"):
                    v = w.active_view()
                    if v is not None:
                        return v.cur_page
    except Exception:
        pass
    # 2. fall back to every top-level widget in the application
    try:
        app = QApplication.instance()
        if app is not None:
            for top in app.topLevelWidgets():
                if hasattr(top, "active_view"):
                    v = top.active_view()
                    if v is not None:
                        return v.cur_page
                for w in top.findChildren(QWidget):
                    if hasattr(w, "active_view"):
                        v = w.active_view()
                        if v is not None:
                            return v.cur_page
    except Exception:
        pass
    return 0


BAD_NAME_CHARS = '<>:"/\\|?*'


def safe_stem(text):
    """Strip characters Windows and macOS refuse in file names."""
    out = "".join(("_" if c in BAD_NAME_CHARS or ord(c) < 32 else c)
                  for c in (text or ""))
    return out.strip().strip(".")


def prompt_overwrite(parent, path):
    if not os.path.exists(path):
        return True
    ret = QMessageBox.question(parent, "File Exists",
                               "%s already exists.\nOverwrite?" % os.path.basename(path),
                               QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
    return ret == QMessageBox.StandardButton.Yes


def pretty_bytes(n):
    for unit, k in (("GB", 1024**3), ("MB", 1024**2), ("KB", 1024)):
        if n >= k:
            return "%.2f %s" % (n / k, unit)
    return "%d B" % n


# ---------------------------------------------------------------------------
# Compare Revisions dialog (Phase 4)
# ---------------------------------------------------------------------------
class CompareDialog(QDialog):
    def __init__(self, current_path="", parent=None):
        super().__init__(parent)
        self.setWindowTitle("Compare Revisions")
        self.setMinimumWidth(520)
        lay = QVBoxLayout(self)
        intro = QLabel("Overlays two revisions of the same drawing.\n"
                       "Geometry only in the old revision is drawn red, "
                       "geometry only in the new revision is drawn blue.")
        intro.setWordWrap(True)
        lay.addWidget(intro)

        box = QGroupBox("Files")
        gl = QGridLayout(box)
        gl.addWidget(QLabel("Old revision:"), 0, 0)
        self.old_edit = QLineEdit(current_path)
        gl.addWidget(self.old_edit, 0, 1)
        b1 = QPushButton("Browse...")
        b1.clicked.connect(lambda: self._pick(self.old_edit))
        gl.addWidget(b1, 0, 2)
        gl.addWidget(QLabel("New revision:"), 1, 0)
        self.new_edit = QLineEdit()
        gl.addWidget(self.new_edit, 1, 1)
        b2 = QPushButton("Browse...")
        b2.clicked.connect(lambda: self._pick(self.new_edit))
        gl.addWidget(b2, 1, 2)
        swap = QPushButton("Swap old and new")
        swap.clicked.connect(self._swap)
        gl.addWidget(swap, 2, 1)
        lay.addWidget(box)

        opts = QGroupBox("Settings")
        ol = QGridLayout(opts)
        ol.addWidget(QLabel("Detail:"), 0, 0)
        self.dpi = QComboBox()
        self.dpi.addItems(["100 dpi (fast)", "150 dpi (normal)",
                           "200 dpi (fine)", "300 dpi (very fine, slow)"])
        self.dpi.setCurrentIndex(1)
        ol.addWidget(self.dpi, 0, 1)
        ol.addWidget(QLabel("Sensitivity:"), 1, 0)
        self.sens = QComboBox()
        self.sens.addItems(["Low (ignore faint marks)", "Normal",
                            "High (catch every mark)"])
        self.sens.setCurrentIndex(1)
        ol.addWidget(self.sens, 1, 1)
        self.only_changed = QCheckBox("Only include pages that changed")
        ol.addWidget(self.only_changed, 2, 0, 1, 2)
        lay.addWidget(opts)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Compare...")
        buttons.accepted.connect(self._maybe_accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def _pick(self, edit):
        path, _ = QFileDialog.getOpenFileName(self, "Choose PDF", "",
                                               "PDF files (*.pdf)")
        if path:
            edit.setText(path)

    def _swap(self):
        a, b = self.old_edit.text(), self.new_edit.text()
        self.old_edit.setText(b)
        self.new_edit.setText(a)

    def _maybe_accept(self):
        if not os.path.exists(self.old_edit.text()):
            QMessageBox.warning(self, "Compare Revisions",
                                "Choose the old revision file.")
            return
        if not os.path.exists(self.new_edit.text()):
            QMessageBox.warning(self, "Compare Revisions",
                                "Choose the new revision file.")
            return
        if os.path.abspath(self.old_edit.text()) == os.path.abspath(self.new_edit.text()):
            QMessageBox.warning(self, "Compare Revisions",
                                "Both files are the same. Choose two different revisions.")
            return
        self.accept()

    def old_path(self):
        return self.old_edit.text()

    def new_path(self):
        return self.new_edit.text()

    def selected_dpi(self):
        return [100, 150, 200, 300][self.dpi.currentIndex()]

    def threshold(self):
        # higher threshold = less sensitive
        return [95, 60, 30][self.sens.currentIndex()]

    def changed_only(self):
        return self.only_changed.isChecked()


# ---------------------------------------------------------------------------
# OCR dialog (Phase 4)
# ---------------------------------------------------------------------------
class OcrDialog(QDialog):
    def __init__(self, ctx, langs, scan_pages, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Make Scanned Pages Searchable")
        self.setMinimumWidth(420)
        lay = QVBoxLayout(self)
        if scan_pages:
            msg = ("%d of %d pages look like scans with no text."
                   % (len(scan_pages), ctx.count))
        else:
            msg = ("Every page in this document already has text. "
                   "Running OCR is unlikely to add anything.")
        head = QLabel(msg)
        head.setWordWrap(True)
        lay.addWidget(head)

        self.range_widget = PageRangeWidget(ctx.count, _current_page(parent),
                                            "Pages to process")
        lay.addWidget(self.range_widget)

        opts = QGroupBox("Settings")
        gl = QGridLayout(opts)
        gl.addWidget(QLabel("Language:"), 0, 0)
        self.lang = QComboBox()
        self.lang.addItems(langs or ["eng"])
        idx = self.lang.findText("eng")
        if idx >= 0:
            self.lang.setCurrentIndex(idx)
        gl.addWidget(self.lang, 0, 1)
        gl.addWidget(QLabel("Resolution:"), 1, 0)
        self.dpi = QComboBox()
        self.dpi.addItems(["200 dpi (fast)", "300 dpi (recommended)",
                           "400 dpi (fine print)"])
        self.dpi.setCurrentIndex(1)
        gl.addWidget(self.dpi, 1, 1)
        self.skip_text = QCheckBox("Skip pages that already have text")
        self.skip_text.setChecked(True)
        gl.addWidget(self.skip_text, 2, 0, 1, 2)
        lay.addWidget(opts)

        note = QLabel("The original file is not changed. The searchable copy "
                      "is saved separately.")
        note.setWordWrap(True)
        note.setStyleSheet("color:#555;")
        lay.addWidget(note)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Run OCR...")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def selected_lang(self):
        return self.lang.currentText() or "eng"

    def selected_dpi(self):
        return [200, 300, 400][self.dpi.currentIndex()]

    def skip_pages_with_text(self):
        return self.skip_text.isChecked()


# ---------------------------------------------------------------------------
# Compress dialog
# ---------------------------------------------------------------------------
class CompressDialog(QDialog):
    LEVELS = [
        ("Tidy the file only - images untouched", "lossless",
         "Rebuilds the file and drops anything unused. Safe for drawings you "
         "will print or measure from. A scan will barely shrink, because the "
         "size is in its images."),
        ("Halve the image resolution", "half",
         "A 300 dpi scan becomes 150 dpi. Normally still fine to read on "
         "screen and to print at A4. This is the one to use most of the time."),
        ("Quarter the image resolution", "quarter",
         "A 300 dpi scan becomes 75 dpi. Much smaller, but small text and "
         "thin linework in scans will soften. Check the result before sending "
         "it on."),
    ]

    def __init__(self, path="", size=0, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Compress PDF")
        self.setMinimumWidth(520)
        lay = QVBoxLayout(self)

        box = QGroupBox("File")
        gl = QGridLayout(box)
        gl.addWidget(QLabel("PDF to compress:"), 0, 0)
        self.path_edit = QLineEdit(path)
        gl.addWidget(self.path_edit, 0, 1)
        b = QPushButton("Browse...")
        b.clicked.connect(self._pick)
        gl.addWidget(b, 0, 2)
        self.size_lbl = QLabel(pretty_bytes(size) if size else "")
        self.size_lbl.setStyleSheet("color:#555;")
        gl.addWidget(self.size_lbl, 1, 1)
        gl.setColumnStretch(1, 1)
        lay.addWidget(box)

        box = QGroupBox("How much to compress")
        vl = QVBoxLayout(box)
        # Built before the radio buttons: ticking one fires the handler, which
        # writes into this label.
        self.note = QLabel("")
        self.note.setWordWrap(True)
        self.note.setStyleSheet("color:#555; padding:2px 18px;")
        self.buttons = []
        for i, (label, key, _) in enumerate(self.LEVELS):
            rb = QRadioButton(label)
            rb.setProperty("level", key)
            rb.toggled.connect(self._level_changed)
            vl.addWidget(rb)
            self.buttons.append(rb)
        vl.addWidget(self.note)
        self.buttons[1].setChecked(True)      # halve: the sensible default
        lay.addWidget(box)

        self.keep = QCheckBox("Open the compressed file when it is done")
        self.keep.setChecked(True)
        lay.addWidget(self.keep)

        warn = QLabel("Your original file is never changed. The compressed "
                      "copy is saved separately.")
        warn.setWordWrap(True)
        warn.setStyleSheet("color:#555;")
        lay.addWidget(warn)

        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                              | QDialogButtonBox.StandardButton.Cancel)
        bb.button(QDialogButtonBox.StandardButton.Ok).setText("Compress...")
        bb.accepted.connect(self._maybe_accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._level_changed()

    def _pick(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose PDF to compress", "",
                                               "PDF files (*.pdf)")
        if path:
            self.path_edit.setText(path)
            try:
                self.size_lbl.setText(pretty_bytes(os.path.getsize(path)))
            except OSError:
                self.size_lbl.setText("")

    def _level_changed(self, *_):
        for rb, (_, _, hint) in zip(self.buttons, self.LEVELS):
            if rb.isChecked():
                self.note.setText(hint)
                return

    def _maybe_accept(self):
        if not os.path.exists(self.path_edit.text()):
            QMessageBox.warning(self, "Compress PDF", "Choose a PDF file first.")
            return
        self.accept()

    def source(self):
        return self.path_edit.text()

    def level(self):
        for rb in self.buttons:
            if rb.isChecked():
                return rb.property("level")
        return "half"

    def open_after(self):
        return self.keep.isChecked()


# ---------------------------------------------------------------------------
# Print options
# ---------------------------------------------------------------------------
class PrintOptionsDialog(QDialog):
    """How the page should be put on paper, before the printer is chosen.

    These are things the printer driver cannot do well for a drawing: it
    greyscales red markup into near-invisibility, and it has no idea that
    thin linework needs help at a reduced scale.
    """

    def __init__(self, settings=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Print")
        self.setMinimumWidth(460)
        self.settings = settings
        get = (settings.get if settings is not None
               else (lambda k, d=None: d))
        lay = QVBoxLayout(self)

        box = QGroupBox("Colour")
        vl = QVBoxLayout(box)
        self.colour_rb = QRadioButton("Print in colour")
        self.bw_rb = QRadioButton("Print in black and white")
        mode = get("print_colour_mode", "colour")
        (self.bw_rb if mode == "bw" else self.colour_rb).setChecked(True)
        vl.addWidget(self.colour_rb)
        vl.addWidget(self.bw_rb)
        self.black_markup = QCheckBox("Print coloured markup solid black")
        self.black_markup.setChecked(bool(get("print_markup_black", True)))
        self.black_markup.setToolTip(
            "On: red and blue markup prints black, so it stays readable "
            "beside the linework.\nOff: colours become grey by brightness, "
            "closer to how they look on screen.")
        vl.addWidget(self.black_markup)
        note = QLabel("Greys and scanned shading keep their tone either way.")
        note.setWordWrap(True)
        note.setStyleSheet("color:#555; padding-left:18px;")
        vl.addWidget(note)
        lay.addWidget(box)

        box = QGroupBox("Line weight")
        g = QGridLayout(box)
        g.addWidget(QLabel("Lines:"), 0, 0)
        self.weight_box = QComboBox()
        for label, key in printing.LINE_WEIGHT_LABELS:
            self.weight_box.addItem(label, key)
        i = self.weight_box.findData(get("print_line_weight", "normal"))
        self.weight_box.setCurrentIndex(max(0, i))
        g.addWidget(self.weight_box, 0, 1)
        wn = QLabel("Thin lines on a drawing printed at a reduced scale can "
                    "come out faint. This thickens them on paper only; the "
                    "file is not changed.")
        wn.setWordWrap(True)
        wn.setStyleSheet("color:#555;")
        g.addWidget(wn, 1, 1)
        g.setColumnStretch(1, 1)
        lay.addWidget(box)

        self.remember = QCheckBox("Use these settings next time as well")
        self.remember.setChecked(True)
        lay.addWidget(self.remember)

        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                              | QDialogButtonBox.StandardButton.Cancel)
        bb.button(QDialogButtonBox.StandardButton.Ok).setText("Continue...")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

        self.colour_rb.toggled.connect(self._sync)
        self._sync()

    def _sync(self, *_):
        self.black_markup.setEnabled(self.bw_rb.isChecked())

    def colour_mode(self):
        return "bw" if self.bw_rb.isChecked() else "colour"

    def line_weight(self):
        return self.weight_box.currentData() or "normal"

    def markup_black(self):
        return self.black_markup.isChecked()

    def save_if_asked(self):
        if self.settings is not None and self.remember.isChecked():
            self.settings.set("print_colour_mode", self.colour_mode())
            self.settings.set("print_line_weight", self.line_weight())
            self.settings.set("print_markup_black", self.markup_black())
