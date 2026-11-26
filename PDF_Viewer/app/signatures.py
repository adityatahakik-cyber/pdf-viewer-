"""Signatures: bring in a scan or photo of your signature and place it.

Signatures are stored as transparent PNG files in the user's settings folder,
next to settings.json. Nothing leaves this computer.
"""
import os
import time

class _LazyNumpy:
    """numpy, loaded on first use: importing it costs real launch time and
    it is only needed for signature paper removal."""

    _mod = None

    def __getattr__(self, name):
        if _LazyNumpy._mod is None:
            import numpy
            _LazyNumpy._mod = numpy
        return getattr(_LazyNumpy._mod, name)


np = _LazyNumpy()

from PySide6.QtCore import Qt, QSize, QPointF, QRectF, QRect
from PySide6.QtGui import QImage, QPixmap, QPainter, QColor, QIcon
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel,
                               QPushButton, QListWidget, QListWidgetItem,
                               QListView, QWidget, QCheckBox, QFileDialog,
                               QMessageBox, QFrame)

class SignatureStore:
    def __init__(self, settings_dir):
        self.dir = os.path.join(settings_dir, "signatures")
        os.makedirs(self.dir, exist_ok=True)

    def paths(self):
        out = [os.path.join(self.dir, f) for f in os.listdir(self.dir)
               if f.lower().endswith(".png")]
        return sorted(out, key=lambda p: os.path.getmtime(p))

    def add(self, image):
        path = os.path.join(self.dir, "signature_%d.png" % int(time.time() * 1000))
        image.save(path, "PNG")
        return path

    def remove(self, path):
        try:
            if os.path.dirname(os.path.abspath(path)) == os.path.abspath(self.dir):
                os.remove(path)
        except OSError:
            pass


def crop_to_ink(img, margin=6):
    """Trim transparent borders so the signature fills its box."""
    img = img.convertToFormat(QImage.Format.Format_ARGB32)
    w, h = img.width(), img.height()
    if w == 0 or h == 0:
        return None
    buf = np.frombuffer(img.constBits(), dtype=np.uint8)
    arr = buf.reshape(h, img.bytesPerLine())[:, :w * 4].reshape(h, w, 4)
    mask = arr[:, :, 3] > 12
    if not mask.any():
        return None
    ys, xs = np.where(mask)
    x0, x1 = max(0, xs.min() - margin), min(w, xs.max() + 1 + margin)
    y0, y1 = max(0, ys.min() - margin), min(h, ys.max() + 1 + margin)
    return img.copy(QRect(int(x0), int(y0), int(x1 - x0), int(y1 - y0)))


def paper_to_transparent(img):
    """Turn the white paper of a scanned signature transparent.

    Light pixels fade out, dark ink stays, with a soft edge between so the
    strokes do not look cut out with scissors.
    """
    img = img.convertToFormat(QImage.Format.Format_ARGB32)
    w, h = img.width(), img.height()
    buf = np.frombuffer(img.constBits(), dtype=np.uint8)
    arr = buf.reshape(h, img.bytesPerLine())[:, :w * 4].reshape(h, w, 4).copy()
    lum = arr[:, :, :3].astype(np.float32).mean(axis=2)
    paper = float(np.percentile(lum, 90))          # the paper's own brightness
    hi = max(120.0, paper - 18.0)
    lo = max(40.0, hi - 70.0)
    alpha = np.clip((hi - lum) / max(1.0, hi - lo), 0.0, 1.0) * 255.0
    arr[:, :, 3] = np.minimum(arr[:, :, 3], alpha.astype(np.uint8))
    out = QImage(arr.tobytes(), w, h, w * 4, QImage.Format.Format_ARGB32).copy()
    return out


class SignatureDialog(QDialog):
    def __init__(self, store, current=None, parent=None):
        super().__init__(parent)
        self.store = store
        self._import_img = None
        self.setWindowTitle("Signatures")
        lay = QVBoxLayout(self)

        lay.addWidget(QLabel("Saved signatures:"))
        self.list = QListWidget()
        self.list.setViewMode(QListView.ViewMode.IconMode)
        self.list.setIconSize(QSize(164, 70))
        self.list.setGridSize(QSize(170, 76))
        self.list.setMovement(QListView.Movement.Static)
        self.list.setResizeMode(QListView.ResizeMode.Adjust)
        self.list.setFixedHeight(92)
        self.list.setWrapping(False)
        self.list.setFlow(QListView.Flow.LeftToRight)
        lay.addWidget(self.list)
        self.empty_note = QLabel("None yet. Choose a photo or scan of your signature "
                                 "below, then press Save Signature.")
        self.empty_note.setStyleSheet("color:#555;")
        self.empty_note.setWordWrap(True)
        lay.addWidget(self.empty_note)

        imp = QWidget()
        il = QVBoxLayout(imp)
        il.setContentsMargins(0, 0, 0, 0)
        self.preview = QLabel("Choose a photo or scan of your signature on white paper.")
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setFixedSize(520, 190)
        self.preview.setFrameShape(QFrame.Shape.Box)
        self.preview.setStyleSheet("background:#FFFFFF; color:#555; border:1px solid #7F9DB9;")
        self.preview.setWordWrap(True)
        il.addWidget(self.preview, 0, Qt.AlignmentFlag.AlignHCenter)
        row2 = QHBoxLayout()
        browse = QPushButton("Choose Picture...")
        browse.clicked.connect(self._browse)
        row2.addWidget(browse)
        self.strip = QCheckBox("Remove the paper background")
        self.strip.setChecked(True)
        self.strip.toggled.connect(lambda _: self._refresh_preview())
        row2.addWidget(self.strip)
        row2.addStretch(1)
        il.addLayout(row2)
        lay.addWidget(imp)

        btns = QHBoxLayout()
        save = QPushButton("Save Signature")
        save.clicked.connect(self._save_new)
        btns.addWidget(save)
        self.del_btn = QPushButton("Delete Selected")
        self.del_btn.clicked.connect(self._delete)
        btns.addWidget(self.del_btn)
        btns.addStretch(1)
        self.use_btn = QPushButton("Use Selected")
        self.use_btn.setDefault(True)
        self.use_btn.clicked.connect(self._use)
        btns.addWidget(self.use_btn)
        close = QPushButton("Close")
        close.clicked.connect(self.reject)
        btns.addWidget(close)
        lay.addLayout(btns)
        self._reload(select=current)

    # --- saved list ---
    def _reload(self, select=None):
        self.list.clear()
        for path in self.store.paths():
            pm = QPixmap(path)
            if pm.isNull():
                continue
            canvas = QPixmap(164, 70)
            canvas.fill(QColor("#FFFFFF"))
            p = QPainter(canvas)
            p.setPen(QColor("#C8CCD4"))
            p.drawRect(0, 0, 163, 69)
            sc = pm.scaled(QSize(150, 56), Qt.AspectRatioMode.KeepAspectRatio,
                           Qt.TransformationMode.SmoothTransformation)
            p.drawPixmap((164 - sc.width()) // 2, (70 - sc.height()) // 2, sc)
            p.end()
            it = QListWidgetItem(QIcon(canvas), "")
            it.setData(Qt.ItemDataRole.UserRole, path)
            self.list.addItem(it)
            if select and os.path.normcase(path) == os.path.normcase(select):
                self.list.setCurrentItem(it)
        if self.list.count() and self.list.currentItem() is None:
            self.list.setCurrentRow(self.list.count() - 1)
        has = self.list.count() > 0
        self.empty_note.setVisible(not has)
        self.use_btn.setEnabled(has)
        self.del_btn.setEnabled(has)

    def selected_path(self):
        it = self.list.currentItem()
        return it.data(Qt.ItemDataRole.UserRole) if it else None

    # --- import ---
    def _browse(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose a picture of your signature", "",
            "Pictures (*.png *.jpg *.jpeg *.bmp *.tif *.tiff *.webp)")
        if not path:
            return
        img = QImage(path)
        if img.isNull():
            QMessageBox.warning(self, "Signatures", "That picture could not be opened.")
            return
        if max(img.width(), img.height()) > 2400:
            img = img.scaled(QSize(2400, 2400), Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
        self._import_img = img
        self._refresh_preview()

    def _import_result(self):
        if self._import_img is None:
            return None
        img = self._import_img
        if self.strip.isChecked():
            img = paper_to_transparent(img)
            return crop_to_ink(img, margin=8)
        return img.convertToFormat(QImage.Format.Format_ARGB32)

    def _refresh_preview(self):
        img = self._import_result()
        if img is None:
            if self._import_img is not None:
                self.preview.setText("No ink found in that picture.")
            return
        pm = QPixmap.fromImage(img).scaled(
            QSize(500, 170), Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation)
        self.preview.setPixmap(pm)

    # --- buttons ---
    def _save_new(self):
        img = self._import_result()
        if img is None:
            QMessageBox.information(self, "Signatures",
                                    "Choose a picture of your signature first.")
            return
        path = self.store.add(img)
        self._reload(select=path)

    def _delete(self):
        path = self.selected_path()
        if not path:
            return
        ret = QMessageBox.question(self, "Signatures",
                                   "Delete this saved signature?\n\n"
                                   "Documents you have already signed are not affected.",
                                   QMessageBox.StandardButton.Yes
                                   | QMessageBox.StandardButton.No)
        if ret == QMessageBox.StandardButton.Yes:
            self.store.remove(path)
            self._reload()

    def _use(self):
        if self.selected_path():
            self.accept()
