"""Windows XP 'Luna Blue' look for the whole application."""
import os
import tempfile

from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import QPixmap, QPainter, QColor, QPen, QPalette, QFont, QPolygonF

FACE = "#ECE9D8"        # XP 3D face colour
SELECT = "#316AC5"      # XP selection blue
EDGE = "#7F9DB9"        # XP text-box border
DARK_EDGE = "#ACA899"

import sys as _sys

UI_FONTS = ["Tahoma", "Segoe UI", "DejaVu Sans"]
if _sys.platform == "darwin":
    # Tahoma is a Windows face and macOS renders it small and thin. Use the
    # system face there, at the size macOS interfaces actually use: 8.25pt is
    # normal on Windows and unreadable on a Mac.
    UI_FONTS = ["SF Pro Text", "Helvetica Neue", "Lucida Grande", "Arial"]

# Base interface text size per platform, before the user's own adjustment.
BASE_PT = {"win32": 8.25, "darwin": 12.0}.get(_sys.platform, 9.0)
TEXT_SCALES = {"small": 0.88, "normal": 1.0, "large": 1.15, "larger": 1.3}
TITLE_FONTS = ["Trebuchet MS", "Tahoma", "DejaVu Sans"]


def _save(dirpath, name, draw, w, h):
    for scale, suffix in ((1, ""), (2, "@2x")):
        pm = QPixmap(w * scale, h * scale)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(scale, scale)
        draw(p)
        p.end()
        pm.save(os.path.join(dirpath, name + suffix + ".png"))


def _tri(direction, color="#4D6185"):
    pts = {"up": ((1, 6), (4.5, 2.5), (8, 6)), "down": ((1, 3), (4.5, 6.5), (8, 3)),
           "left": ((6, 1), (2.5, 4.5), (6, 8)), "right": ((3, 1), (6.5, 4.5), (3, 8))}[direction]

    def draw(p):
        p.setPen(QPen(QColor(color), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPolyline(QPolygonF([QPointF(x, y) for x, y in pts]))
    return draw


def _grip(vertical):
    def draw(p):
        for i in range(4):
            o = 1 + i * 2
            for col, d in (("#EEF4FE", 0), ("#8CB0F8", 1)):
                p.setPen(QPen(QColor(col), 1))
                if vertical:
                    p.drawLine(QPointF(0.5, o + d + 0.5), QPointF(6.5, o + d + 0.5))
                else:
                    p.drawLine(QPointF(o + d + 0.5, 0.5), QPointF(o + d + 0.5, 6.5))
    return draw


def _check(p):
    p.setPen(QPen(QColor("#21A121"), 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.drawPolyline(QPolygonF([QPointF(2, 4.8), QPointF(4, 7), QPointF(8, 2.5)]))


def _close(hover):
    def draw(p):
        if hover:
            p.setPen(QPen(QColor("#FFFFFF"), 1))
            p.setBrush(QColor("#D8492A"))
            p.drawRoundedRect(QRectF(0.5, 0.5, 13, 13), 2, 2)
        p.setPen(QPen(QColor("#FFFFFF" if hover else "#555555"), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(4, 4), QPointF(10, 10))
        p.drawLine(QPointF(10, 4), QPointF(4, 10))
    return draw


def _images():
    d = os.path.join(tempfile.gettempdir(), "pdf_viewer_theme_1")
    if not os.path.exists(os.path.join(d, "done")):
        os.makedirs(d, exist_ok=True)
        for k in ("up", "down", "left", "right"):
            _save(d, "arrow_" + k, _tri(k), 9, 9)
        _save(d, "grip_v", _grip(True), 7, 9)
        _save(d, "grip_h", _grip(False), 9, 7)
        _save(d, "check", _check, 10, 10)
        _save(d, "close", _close(False), 14, 14)
        _save(d, "close_hover", _close(True), 14, 14)
        open(os.path.join(d, "done"), "w").close()
    return d.replace("\\", "/")


QSS = r"""
QWidget { color: #000000; }
QMainWindow, QDialog, QStatusBar, QMenuBar { background: %(face)s; }

/* ---------- menus ---------- */
QMenuBar { border-bottom: 1px solid #D8D2BD; padding: 1px 0; }
QMenuBar::item { padding: 3px 7px; background: transparent; }
QMenuBar::item:selected, QMenuBar::item:pressed { background: %(sel)s; color: #FFFFFF; }
QMenu { background: #FFFFFF; border: 1px solid %(dark)s; padding: 2px 0; }
QMenu::item { padding: 3px 22px 3px 26px; }
QMenu::item:selected { background: %(sel)s; color: #FFFFFF; }
QMenu::item:disabled { color: %(dark)s; }
QMenu::separator { height: 1px; background: %(dark)s; margin: 3px 1px; }
QMenu::icon { padding-left: 4px; }
QMenu::icon:checked { background: #FCE7A9; border: 1px solid %(sel)s; }
QMenu::indicator { width: 13px; height: 13px; padding-left: 6px; }
QMenu::indicator:checked { image: url(%(img)s/check.png); }

/* ---------- toolbars (Explorer rebar) ---------- */
QToolBar { background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #FDFCF8, stop:0.5 #F3F1E7, stop:1 #E3DFCF);
           border: none; border-bottom: 1px solid #C9C4B0; padding: 2px; spacing: 1px; }
QToolBar::separator { width: 2px; margin: 4px 4px; background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
           stop:0 #C5C2B2, stop:0.5 #C5C2B2, stop:0.51 #FFFFFF, stop:1 #FFFFFF); }
QToolBar::handle { width: 5px; margin: 3px 1px;
           image: none; border-left: 1px dotted #A9A58F; }
QToolButton { background: transparent; border: 1px solid transparent; border-radius: 3px; padding: 2px; }
QToolButton:hover { border-color: #C2BDA6; background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
           stop:0 #FFFFFF, stop:1 #ECE8D9); }
QToolButton:pressed { border-color: #96917C; background: #E3E0D0; }
QToolButton:checked { border-color: #96917C; background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
           stop:0 #E0DDCE, stop:1 #F5F4EE); }
QToolButton:disabled { color: %(dark)s; }
QToolButton[popupMode="1"] { padding-right: 12px; }
QToolButton::menu-button { border: none; width: 11px; }
QToolButton::menu-arrow, QToolButton::menu-indicator { image: url(%(img)s/arrow_down.png); }

/* ---------- edit boxes ---------- */
QLineEdit, QSpinBox, QComboBox, QPlainTextEdit, QTextEdit, QTextBrowser {
    background: #FFFFFF; border: 1px solid %(edge)s; selection-background-color: %(sel)s;
    selection-color: #FFFFFF; padding: 1px 2px; }
QLineEdit:disabled, QComboBox:disabled { background: %(face)s; color: %(dark)s; }
QComboBox { padding-right: 18px; min-height: 16px; }
QComboBox::drop-down { width: 16px; margin: 1px; border: 1px solid #B9CDF4; border-radius: 2px;
    background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #E2EBFE, stop:1 #B4C8F6); }
QComboBox::drop-down:hover { background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #F2F7FF, stop:1 #C9DAFD); }
QComboBox::down-arrow { image: url(%(img)s/arrow_down.png); }
QComboBox QAbstractItemView { border: 1px solid #000000; selection-background-color: %(sel)s; }

/* ---------- buttons ---------- */
QPushButton { border: 1px solid #003C74; border-radius: 3px; padding: 3px 14px; min-height: 15px;
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #FFFFFF, stop:0.85 #F0F0EA, stop:1 #D6D0C5); }
QPushButton:hover { background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #FFF0CF, stop:0.12 #FFFFFF,
    stop:0.85 #F0F0EA, stop:0.93 #FBD27B, stop:1 #E5970D); }
QPushButton:pressed { background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #E5E4DE, stop:1 #F1F1ED); }
QPushButton:default { border-color: #003C74; }
QPushButton:disabled { color: %(dark)s; border-color: #C9C7BA; background: #F5F4EA; }

QCheckBox::indicator, QRadioButton::indicator { width: 13px; height: 13px; border: 1px solid #1C5180;
    background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #DCDCD7, stop:1 #FFFFFF); }
QRadioButton::indicator { border-radius: 7px; }
QCheckBox::indicator:hover, QRadioButton::indicator:hover { border-color: #F8B636; }
QCheckBox::indicator:checked { image: url(%(img)s/check.png); }
QRadioButton::indicator:checked { background: qradialgradient(cx:0.5, cy:0.5,
    radius:0.5, stop:0 #16417A, stop:0.44 #16417A, stop:0.48 #FFFFFF,
    stop:1 #DCDCD7); }
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled {
    border-color: #AFAFA2; background: #F0EFE6; }

QGroupBox { border: 1px solid #D0D0BF; border-radius: 4px; margin-top: 8px; padding-top: 6px; }
QGroupBox::title { subcontrol-origin: margin; left: 8px; padding: 0 3px; color: #0046D5; }

/* ---------- lists ---------- */
QListWidget, QTreeWidget, QTableWidget { background: #FFFFFF; border: 1px solid %(edge)s;
    selection-background-color: %(sel)s; selection-color: #FFFFFF; outline: 0; }
QListWidget::item:selected, QTreeWidget::item:selected { background: %(sel)s; color: #FFFFFF; }
QHeaderView::section { background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #FFFFFF, stop:1 #EBEADB);
    border: none; border-right: 1px solid #C7C5B2; border-bottom: 3px solid #D6D2C2; padding: 3px 6px; }

/* ---------- tabs (property-sheet style) ---------- */
QTabWidget::pane { border: 1px solid #919B9C; background: #FCFCFE; top: -1px; }
QTabBar::tab { background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #FFFFFF, stop:1 #ECEBE6);
    border: 1px solid #919B9C; border-bottom: none; border-top-left-radius: 3px; border-top-right-radius: 3px;
    padding: 3px 10px; margin-right: 1px; margin-top: 2px; }
QTabBar::tab:hover { border-top: 2px solid #FFC83C; }
QTabBar::tab:selected { background: #FCFCFE; border-top: 3px solid #FFA939; margin-top: 0; padding-bottom: 5px; }
QTabBar::close-button { image: url(%(img)s/close.png); subcontrol-position: right; }
QTabBar::close-button:hover { image: url(%(img)s/close_hover.png); }
QTabBar::scroller { width: 34px; }

/* ---------- scroll bars (Luna) ---------- */
QScrollBar:vertical { width: 17px; background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #EEEDE5, stop:1 #FEFEFB);
    margin: 17px 0 17px 0; border: none; }
QScrollBar:horizontal { height: 17px; background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #EEEDE5, stop:1 #FEFEFB);
    margin: 0 17px 0 17px; border: none; }
QScrollBar::handle { border: 1px solid #A9BEEB; border-radius: 3px; }
QScrollBar::handle:vertical { min-height: 24px; margin: 0 1px; image: url(%(img)s/grip_v.png);
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #C9D8FC, stop:0.5 #C1D3FB, stop:1 #B2C6F5); }
QScrollBar::handle:horizontal { min-width: 24px; margin: 1px 0; image: url(%(img)s/grip_h.png);
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #C9D8FC, stop:0.5 #C1D3FB, stop:1 #B2C6F5); }
QScrollBar::handle:hover { border-color: #8EAEF0;
    background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #DAE6FE, stop:1 #C3D6FD); }
QScrollBar::add-line, QScrollBar::sub-line { border: 1px solid #A9BEEB; border-radius: 3px;
    background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #E1EAFE, stop:1 #B6CBF8); }
QScrollBar::add-line:hover, QScrollBar::sub-line:hover {
    background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #F3F7FF, stop:1 #C9DAFD); }
QScrollBar::add-line:vertical { height: 15px; subcontrol-position: bottom; subcontrol-origin: margin; margin: 1px; }
QScrollBar::sub-line:vertical { height: 15px; subcontrol-position: top; subcontrol-origin: margin; margin: 1px; }
QScrollBar::add-line:horizontal { width: 15px; subcontrol-position: right; subcontrol-origin: margin; margin: 1px; }
QScrollBar::sub-line:horizontal { width: 15px; subcontrol-position: left; subcontrol-origin: margin; margin: 1px; }
QScrollBar::up-arrow { image: url(%(img)s/arrow_up.png); }
QScrollBar::down-arrow { image: url(%(img)s/arrow_down.png); }
QScrollBar::left-arrow { image: url(%(img)s/arrow_left.png); }
QScrollBar::right-arrow { image: url(%(img)s/arrow_right.png); }
QScrollBar::add-page, QScrollBar::sub-page { background: none; }
QAbstractScrollArea::corner { background: %(face)s; }

/* ---------- status bar ---------- */
QStatusBar { border-top: 1px solid #D8D2BD; }
QStatusBar::item { border: none; }
QStatusBar QLabel { border: 1px solid; border-color: %(dark)s #FFFFFF #FFFFFF %(dark)s; padding: 0 6px; min-height: 16px; }
QStatusBar QLabel#StatusMessage { border: none; }

QToolTip { background: #FFFFE1; color: #000000; border: 1px solid #000000; padding: 2px; }
QProgressBar { border: 1px solid #686868; border-radius: 3px; background: #FFFFFF; text-align: center; max-height: 12px; }
QProgressBar::chunk { width: 7px; margin: 1px;
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #C4F4BD, stop:0.5 #2BD02B, stop:1 #9DEC94); }
QSplitter::handle { background: %(face)s; }
QSplitter::handle:horizontal { width: 4px; }

/* ---------- Explorer task pane (sidebar, search, start page) ---------- */
#TaskPane { background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #7BA2E7, stop:1 #6375D6); }
#TaskHeader { color: #215DC6; font-weight: bold; padding: 5px 10px;
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #FFFFFF, stop:1 #C6D3F7);
    border-top-left-radius: 5px; border-top-right-radius: 5px; }
#TaskBody { background: #D6DFF7; border: 1px solid #FFFFFF; border-top: none; }
#TaskBody QLabel { color: #215DC6; }
QPushButton#TaskLink { border: none; background: transparent; color: #215DC6; text-align: left; padding: 3px 4px; }
QPushButton#TaskLink:hover { color: #428EFF; text-decoration: underline; }
#TaskPane QTabWidget::pane { border: 1px solid #FFFFFF; background: #FFFFFF; }
#TaskPane QTabBar::tab { color: #215DC6; font-weight: bold; border-color: #FFFFFF;
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #FFFFFF, stop:1 #C6D3F7); }
#TaskPane QTabBar::tab:!selected { color: #4A6FC0; font-weight: normal;
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #E3EAFC, stop:1 #B6C6F2); }
#TaskPane QListWidget, #TaskPane QTreeWidget { border: none; }
#ThumbList { background: #FFFFFF; }
#ThumbList::item { color: #000000; border: 2px solid transparent; border-radius: 3px; padding: 2px; }
#ThumbList::item:selected { background: #DCE7FB; color: #000000; border: 2px solid %(sel)s; }
#ThumbList::item:selected:!active { border: 2px solid %(sel)s; }
#StartRight { background: #FFFFFF; }
#SearchResults::item { padding: 4px 3px; border-bottom: 1px solid #E6E9F2; }
#SearchResults::item:selected { border-bottom: 1px solid %(sel)s; }
#RecentList { border: none; }
#RecentList::item { padding: 2px 4px; border-radius: 2px; }
#RecentList::item:hover { background: #E8EEFC; color: #000000; }
#StartTitle { color: #FFFFFF; font-size: 17pt; font-weight: bold; }
#StartBanner { background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #3D8AF7, stop:0.5 #0D57DD, stop:1 #0B45C2);
    border-bottom: 3px solid #F8A639; }
#StartSub { color: #DCE8FF; }
#Heading { color: #215DC6; font-size: 10pt; font-weight: bold; }
/* A real button, not a bare glyph: it has a border and a raised face at
   rest, so it reads as something you can press. */
QToolButton#CloseAllTabs { border: 1px solid #919B9C; border-bottom: none;
    border-top-left-radius: 3px; border-top-right-radius: 3px;
    padding: 2px 10px 1px 10px; margin-right: 2px; color: #1B3A68;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #FDFDFB, stop:1 #E2E1D4); }
QToolButton#CloseAllTabs:hover { color: #FFFFFF; border-color: #B8372A;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #F08A78, stop:1 #D8402C); }
QToolButton#CloseAllTabs:pressed { color: #FFFFFF;
    background: #B8372A; }
QToolButton#TaskClose { border: 1px solid #7F9DB9; border-radius: 2px;
    color: #1B3A68; font-weight: bold; padding: 0px;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #FFFFFF, stop:1 #D8E2EF); }
QToolButton#TaskClose:hover { border-color: #B8372A; color: #FFFFFF;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #F08A78, stop:1 #D8402C); }
QToolButton#TaskClose:pressed { border-color: #8E1C14; color: #FFFFFF;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #B8372A, stop:1 #D8402C); }
"""


def text_size(scale="normal"):
    """Interface text size in points for this platform and setting."""
    return round(BASE_PT * TEXT_SCALES.get(scale, 1.0), 2)


def apply(app, scale="normal"):
    app.setStyle("Fusion")
    # This app is styled for the Windows XP Luna look, so it must not follow
    # the system dark theme. Qt 6.8+ exposes a colour scheme hint; older
    # versions simply ignore it and rely on the explicit palette below.
    try:
        from PySide6.QtCore import Qt as _Qt
        app.styleHints().setColorScheme(_Qt.ColorScheme.Light)
    except Exception:
        pass
    pal = QPalette()
    face = QColor(FACE)
    for role, col in (
        (QPalette.ColorRole.Window, face), (QPalette.ColorRole.Button, face),
        (QPalette.ColorRole.Base, QColor("#FFFFFF")), (QPalette.ColorRole.AlternateBase, QColor("#F7F6F1")),
        (QPalette.ColorRole.Text, QColor("#000000")), (QPalette.ColorRole.WindowText, QColor("#000000")),
        (QPalette.ColorRole.ButtonText, QColor("#000000")), (QPalette.ColorRole.Highlight, QColor(SELECT)),
        (QPalette.ColorRole.HighlightedText, QColor("#FFFFFF")), (QPalette.ColorRole.ToolTipBase, QColor("#FFFFE1")),
        (QPalette.ColorRole.ToolTipText, QColor("#000000")), (QPalette.ColorRole.Link, QColor("#0000FF")),
        (QPalette.ColorRole.Light, QColor("#FFFFFF")), (QPalette.ColorRole.Mid, QColor(DARK_EDGE)),
        (QPalette.ColorRole.Dark, QColor("#716F64")), (QPalette.ColorRole.Shadow, QColor("#716F64")),
    ):
        pal.setColor(role, col)
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor(DARK_EDGE))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText, QColor(DARK_EDGE))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor(DARK_EDGE))
    app.setPalette(pal)
    f = QFont()
    f.setFamilies(UI_FONTS)
    f.setPointSizeF(text_size(scale))
    app.setFont(f)
    app.setStyleSheet(QSS % {"face": FACE, "sel": SELECT, "edge": EDGE, "dark": DARK_EDGE, "img": _images()})


def title_font(size=10, bold=True):
    f = QFont()
    f.setFamilies(TITLE_FONTS)
    f.setPointSizeF(size * (BASE_PT / 8.25))
    f.setBold(bold)
    return f
