import os

from PySide6.QtCore import Qt, Signal, QSize, QTimer, QByteArray, QRectF, QUrl
from PySide6.QtGui import QAction, QKeySequence, QActionGroup, QIntValidator, QImage, QPainter, QPixmap, QColor, QIcon, QDesktopServices
from PySide6.QtWidgets import (QMainWindow, QWidget, QTabWidget, QStackedWidget, QToolBar, QLabel,
                               QLineEdit, QComboBox, QFileDialog, QMessageBox, QInputDialog, QVBoxLayout,
                               QHBoxLayout, QFrame, QPushButton, QToolButton, QListWidget, QListWidgetItem, QDialog,
                               QFormLayout, QDialogButtonBox, QTextBrowser, QApplication, QProgressDialog,
                               QGroupBox, QSizePolicy, QMenu)
from PySide6.QtPrintSupport import QPrinter, QPrintDialog, QAbstractPrintDialog

from . import icons
from .document import DocContext, FILE_TYPES, paper_name
from .panels import DocTab
from .pdfview import PdfView
from .ribbon import Ribbon, RIBBON_QSS
from .pool import RenderPool
from .worker import fitz
from . import annotations as annots
from .annotations import COLORS, STAMPS
from . import page_ops
from . import printing
from . import dialogs
from . import compare as cmp_mod
from . import ocr as ocr_mod
from . import prefs as prefs_mod
from . import panels as panels_mod
from .signatures import SignatureStore, SignatureDialog
import re
import subprocess
import sys as _sys

APP_NAME = "PDF_Viewer"
VERSION = "1.0"
OPEN_FILTER = "PDF files (*.pdf);;All supported documents (%s);;All files (*)" % " ".join(
    "*" + e for e in FILE_TYPES)


# ==========================================================================
class StartPage(QWidget):
    openRequested = Signal()
    recentRequested = Signal(str)

    def __init__(self):
        super().__init__()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        banner = QFrame()
        banner.setObjectName("StartBanner")
        banner.setFixedHeight(74)
        bl = QHBoxLayout(banner)
        bl.setContentsMargins(22, 8, 22, 8)
        logo = QLabel()
        logo.setPixmap(icons.icon("app").pixmap(48, 48))
        bl.addWidget(logo)
        tl = QVBoxLayout()
        t = QLabel(APP_NAME)
        t.setObjectName("StartTitle")
        tl.addWidget(t)
        bl.addLayout(tl, 1)
        outer.addWidget(banner)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        pane = QFrame()
        pane.setObjectName("TaskPane")
        pane.setFixedWidth(230)
        pl = QVBoxLayout(pane)
        pl.setContentsMargins(12, 14, 12, 12)
        pl.setSpacing(0)
        head = QLabel("File Tasks")
        head.setObjectName("TaskHeader")
        pl.addWidget(head)
        box = QFrame()
        box.setObjectName("TaskBody")
        xl = QVBoxLayout(box)
        xl.setContentsMargins(10, 8, 10, 10)
        open_btn = QPushButton(icons.icon("open"), "  Open a PDF file...")
        open_btn.setObjectName("TaskLink")
        open_btn.setIconSize(QSize(16, 16))
        open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        open_btn.clicked.connect(self.openRequested.emit)
        xl.addWidget(open_btn)
        hint = QLabel("You can also drag PDF files onto this window.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#215DC6; padding:4px;")
        xl.addWidget(hint)
        pl.addWidget(box)
        pl.addStretch(1)
        body.addWidget(pane)

        right = QFrame()
        right.setObjectName("StartRight")
        rl = QVBoxLayout(right)
        rl.setContentsMargins(24, 18, 24, 18)
        h = QLabel("Recent documents")
        h.setObjectName("Heading")
        rl.addWidget(h)
        rl.addSpacing(6)
        self.recent = QListWidget()
        self.recent.setObjectName("RecentList")
        self.recent.setIconSize(QSize(24, 24))
        self.recent.itemActivated.connect(lambda it: self.recentRequested.emit(it.data(Qt.ItemDataRole.UserRole)))
        self.recent.itemClicked.connect(lambda it: self.recentRequested.emit(it.data(Qt.ItemDataRole.UserRole)))
        self.recent.setCursor(Qt.CursorShape.PointingHandCursor)
        rl.addWidget(self.recent, 1)
        self.empty = QLabel("Files you open will be listed here.")
        self.empty.setStyleSheet("color:#6F6F6F;")
        rl.addWidget(self.empty)
        self.empty_stretch = QWidget()
        rl.addWidget(self.empty_stretch, 1)
        body.addWidget(right, 1)
        outer.addLayout(body, 1)

    def set_recent(self, paths):
        self.recent.clear()
        for p in paths:
            it = QListWidgetItem(icons.icon("app"), "%s\n%s" % (os.path.basename(p), os.path.dirname(p)))
            it.setData(Qt.ItemDataRole.UserRole, p)
            it.setSizeHint(QSize(0, 38))
            self.recent.addItem(it)
        self.empty.setVisible(not paths)
        self.empty_stretch.setVisible(not paths)
        self.recent.setVisible(bool(paths))


# ==========================================================================
class PresentationWindow(QWidget):
    def __init__(self, ctx, pool, page):
        super().__init__(None, Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.setStyleSheet("background:#000000;")
        self.view = PdfView(ctx, pool, presentation=True, parent=self)
        self.view.cur_page = page
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.view)
        self.view.exitRequested.connect(self.close)
        self.view.pending_state = {"page": page, "fit": "page", "mode": "single"}
        self.setCursor(Qt.CursorShape.BlankCursor)
        self.view.viewport().setCursor(Qt.CursorShape.BlankCursor)

    def closeEvent(self, e):
        self.view.shutdown()
        super().closeEvent(e)


# ==========================================================================
class MainWindow(QMainWindow):
    def __init__(self, settings):
        super().__init__()
        self.settings = settings
        self.pool = RenderPool()
        self._down = False
        self.present_win = None
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(icons.icon("app"))
        self.setAcceptDrops(True)
        self.sidebar_on = settings.get("sidebar", True)

        self.stack = QStackedWidget()
        self.start = StartPage()
        self.start.openRequested.connect(self.open_dialog)
        self.start.recentRequested.connect(self.open_file)
        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setDocumentMode(False)
        self.tabs.setElideMode(Qt.TextElideMode.ElideMiddle)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        # A Close All button at the end of the tab row, shown once a second
        # document is open - one tab needs no sweep.
        self._close_all_btn = QToolButton()
        self._close_all_btn.setObjectName("CloseAllTabs")
        self._close_all_btn.setText("Close All")
        self._close_all_btn.setToolTip("Close every open document (Ctrl+Shift+W)")
        self._close_all_btn.clicked.connect(lambda: self.close_all_tabs())
        self._close_all_btn.hide()
        self.tabs.setCornerWidget(self._close_all_btn,
                                  Qt.Corner.TopRightCorner)
        self.tabs.tabBar().setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tabs.tabBar().customContextMenuRequested.connect(self._tab_bar_menu)
        self.tabs.currentChanged.connect(self._tab_changed)
        self.stack.addWidget(self.start)
        self.stack.addWidget(self.tabs)
        # One column: the ribbon on top, the documents below.
        central = QWidget()
        self._ribbon_host = QVBoxLayout(central)
        self._ribbon_host.setContentsMargins(0, 0, 0, 0)
        self._ribbon_host.setSpacing(0)
        self._ribbon_host.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        panels_mod.set_thumb_size(self.settings.get("thumb_size", "medium"))
        self.sig_store = SignatureStore(self.settings.dir)
        self._make_actions()
        self._build_registry()
        self._make_menus()
        self._make_toolbar()
        self._make_status()
        self._refresh_recent()
        self._update_ui()

    # ------------------------------------------------------------------ actions
    def _act(self, text, slot, shortcut=None, icon=None, checkable=False, tip=None):
        a = QAction(text, self)
        if icon:
            a.setIcon(icons.icon(icon))
        if shortcut:
            if isinstance(shortcut, (list, tuple)):
                a.setShortcuts([QKeySequence(s) for s in shortcut])
            else:
                a.setShortcut(QKeySequence(shortcut))
        a.setCheckable(checkable)
        if tip or shortcut:
            sc = a.shortcut().toString(QKeySequence.SequenceFormat.NativeText)
            a.setToolTip("%s%s" % (tip or text.replace("&", "").replace("...", ""), " (%s)" % sc if sc else ""))
        a.triggered.connect(slot)
        self.addAction(a)
        return a

    def _make_actions(self):
        v = lambda name: (lambda *_: self._on_view(name))
        vt = lambda name: (lambda *_: self._on_tool(name))
        A = self._act
        self.a_open = A("&Open...", self.open_dialog, QKeySequence.StandardKey.Open, "open")
        self.a_reload = A("&Reload", self.reload_current, "F5", "reload")
        self.a_close = A("&Close", lambda: self.close_tab(self.tabs.currentIndex()), "Ctrl+W")
        self.a_close_all = A("Close A&ll", self.close_all_tabs, "Ctrl+Shift+W",
                             None, False, "Close every open document")
        self.a_close_others = A("Close &Others", self.close_other_tabs, None,
                                None, False,
                                "Close every document except this one")
        self.a_print = A("&Print...", self.print_doc, QKeySequence.StandardKey.Print, "print")
        self.a_props = A("Document P&roperties...", self.show_properties, "Ctrl+D", "info")
        self.a_exit = A("E&xit", lambda: self.window().close(), "Ctrl+Q")
        self.a_copy = A("&Copy", v("copy"), QKeySequence.StandardKey.Copy, "copy")
        self.a_selall = A("Select &All", v("select_all"), QKeySequence.StandardKey.SelectAll)
        self.a_find = A("&Find...", self.find, QKeySequence.StandardKey.Find, "search")
        self.a_find_next = A("Find &Next", lambda: self._find_step(1), "F3")
        self.a_find_prev = A("Find Pre&vious", lambda: self._find_step(-1), "Shift+F3")
        self.a_zin = A("Zoom &In", v("zoom_in"), ["Ctrl+=", "Ctrl++"], "zoom_in")
        self.a_zout = A("Zoom &Out", v("zoom_out"), "Ctrl+-", "zoom_out")
        # The three zoom fits are states, not one-shot commands: the one in
        # force stays lit so it is obvious which is active. They are not in an
        # exclusive group, because a typed zoom percentage means none of them.
        self.a_actual = A("&Actual Size", v("actual"), "Ctrl+1", "actual", True,
                          "Show the page at 100%")
        self.a_fitpage = A("&Fit Page", v("fit_page"), "Ctrl+0", "fit_page", True,
                           "Fit the whole page in the window")
        self.a_fitwidth = A("Fit &Width", v("fit_width"), "Ctrl+2", "fit_width", True,
                            "Fit the page width to the window")
        self.a_single = A("&Single Page", v("single"), "Ctrl+4", "single", True)
        self.a_cont = A("Single Page &Continuous", v("continuous"), "Ctrl+5", "continuous", True)
        self.a_facing = A("&Two Page Continuous", v("facing"), "Ctrl+6", "facing", True)
        g = QActionGroup(self)
        for a in (self.a_single, self.a_cont, self.a_facing):
            g.addAction(a)
        self.a_rot_cw = A("Rotate C&lockwise", v("rot_cw"), "Ctrl+Shift+=", "rotate_cw")
        self.a_rot_ccw = A("Rotate Cou&nterclockwise", v("rot_ccw"), "Ctrl+Shift+-", "rotate_ccw")
        self.a_hand = A("&Hand Tool", v("hand"), "H", "hand", True, "Hand tool: drag to move the page")
        self.a_select = A("&Select Tool", v("select"), "V", "select", True, "Select text")
        self.a_zbox = A("&Marquee Zoom", v("zoombox"), "Z", "zoom_box", True,
                        "Marquee zoom: drag a box to zoom into it")
        # Markup tools
        self.a_highlight = A("&Highlight", vt("highlight"), "Ctrl+H", "highlight", True,
                             "Highlight text (select text, then click)")
        self.a_underline = A("&Underline", vt("underline"), "Ctrl+U", "underline", True, "Underline text")
        self.a_strike = A("&Strikethrough", vt("strikeout"), "Ctrl+Shift+K", "strikeout", True, "Strike through text")
        self.a_typewriter = A("&Text Box", vt("typewriter"), "T", "typewriter", True, "Type text on the page")
        self.a_pen = A("&Pen", vt("pen"), "P", "pen", True, "Freehand drawing")
        self.a_line = A("&Line", vt("line"), None, "line", True, "Draw a line")
        self.a_arrow = A("&Arrow", vt("arrow"), None, "arrow", True, "Draw an arrow")
        self.a_rect_shape = A("&Rectangle", vt("rectangle"), None, "rect_shape", True, "Draw a rectangle")
        self.a_ellipse = A("&Ellipse", vt("ellipse"), None, "ellipse", True, "Draw an ellipse")
        self.a_stamp = A("St&amp", vt("stamp"), None, "stamp", True, "Add a stamp")
        self.a_snapshot = A("S&napshot", vt("snapshot"), "S", "snapshot", True,
                            "Drag a box to copy that area as a picture")
        self.a_note = A("&Comment", vt("note"), "N", "note", True,
                        "Click a spot on the page and type a comment")
        self.a_signature = A("&Sign", vt("signature"), None, "signature", True,
                             "Click where your signature should go")
        self.a_balloon = A("Flag &Note", vt("balloon"), "B", "balloon", True,
                           tip="Place a numbered flag note against a dimension")
        self.a_date = A("&Date", vt("datestamp"), None, "datestamp", True,
                        "Click to place today's date")
        g2 = QActionGroup(self)
        for a in (self.a_hand, self.a_select, self.a_zbox, self.a_snapshot,
                  self.a_note, self.a_signature, self.a_date,
                  self.a_highlight, self.a_underline, self.a_strike,
                  self.a_typewriter, self.a_pen,
                  self.a_line, self.a_arrow, self.a_rect_shape, self.a_ellipse,
                  self.a_stamp):
            g2.addAction(a)
        self.a_select.setChecked(True)
        # Save / undo / redo / flatten / delete
        self.a_save = A("&Save", self.save_doc, QKeySequence.StandardKey.Save, "save",
                       tip="Save annotations into the PDF")
        self.a_save_as = A("Save &As...", self.save_as, "Ctrl+Shift+S",
                           tip="Save a copy with a new name")
        self.a_flatten = A("Flatten Annotations...", self.flatten_save, None, "flatten",
                           tip="Save a copy with annotations baked into the page")
        self.a_undo = A("&Undo", self.undo_annot, QKeySequence.StandardKey.Undo, "undo")
        self.a_redo = A("&Redo", self.redo_annot, QKeySequence.StandardKey.Redo, "redo")
        self.a_delete_annot = A("&Delete Annotation", self.delete_selected_annot,
                                "Del", "delete_annot")
        self.a_first = A("&First Page", v("first"), None)
        self.a_last = A("&Last Page", v("last"), None)
        self.a_prev = A("&Previous Page", v("prev"), None, "prev_page", tip="Previous page (Left arrow)")
        self.a_next = A("&Next Page", v("next"), None, "next_page", tip="Next page (Right arrow)")
        self.a_goto = A("&Go to Page...", self.goto_dialog, "Ctrl+Shift+N")
        self.a_back = A("&Back", v("back"), "Alt+Left", "back", tip="Previous view")
        self.a_fwd = A("For&ward", v("forward"), "Alt+Right", "forward", tip="Next view")
        self.a_sidebar = A("&Pages Panel", self.toggle_sidebar, "F4", "sidebar", True)
        self.a_sidebar.setChecked(self.sidebar_on)
        self.a_full = A("F&ull Screen", self.toggle_fullscreen, "F11", "fullscreen", True)
        self.a_present = A("&Presentation Mode", self.present, "Ctrl+L", "present")
        self.a_next_tab = A("Next Document", lambda: self._cycle_tab(1), "Ctrl+Tab")
        self.a_prev_tab = A("Previous Document", lambda: self._cycle_tab(-1), "Ctrl+Shift+Tab")
        self.a_xpframe = A("Use &XP Window Frame", self._toggle_frame, None, None, True)
        self.a_xpframe.setChecked(
            self.settings.get("xp_frame", _sys.platform == "win32"))
        self.a_keys = A("&Keyboard Shortcuts", self.show_keys, "F1")
        self.a_about = A("&About %s" % APP_NAME, self.show_about)
        # ---- Phase 3: page operations ----
        self.a_insert_before = A("Insert Blank Page &Before Current",
                                 self._insert_before, "Ctrl+Shift+I", "insert_before")
        self.a_insert_after  = A("Insert Blank Page &After Current",
                                 self._insert_after, None, "insert_after")
        self.a_delete_page   = A("&Delete Current Page",
                                 self._delete_current, None, "delete_page")
        self.a_duplicate_page = A("Du&plicate Current Page",
                                  self._duplicate_current, None, "duplicate_page")
        self.a_rot_cw_page   = A("Rotate Current Page &Clockwise (permanent)",
                                 self._rotate_current_cw, None, "rotate_cw_page")
        self.a_rot_ccw_page  = A("Rotate Current Page Counter-Clock&wise (permanent)",
                                 self._rotate_current_ccw, None, "rotate_ccw_page")
        self.a_extract       = A("&Extract Pages...",
                                 self._extract_dialog, None, "extract")
        self.a_reverse_order = A("Re&verse Page Order",
                                 self._reverse_pages, None)
        # ---- File-menu additions ----
        self.a_combine       = A("C&ombine PDFs...",
                                 self._combine_dialog, None, "combine")
        self.a_split         = A("&Split PDF...",
                                 self._split_dialog, None, "split")
        self.a_compress      = A("Co&mpress PDF...",
                                 self._compress_dialog, None, "compress")
        self.a_images_to_pdf = A("Create PDF from &Images...",
                                 self._images_to_pdf_dialog, None, "images_to_pdf")
        self.a_export_images = A("E&xport Pages as Images...",
                                 self._export_images_dialog, None, "export_image")
        self.a_compare = A("&Compare Revisions...", self._compare_dialog,
                           None, "compare",
                           tip="Overlay two revisions and colour what changed")
        self.a_ocr = A("Make Scanned Pages &Searchable...", self._ocr_dialog,
                       None, "ocr",
                       tip="Add a text layer to scanned pages using OCR")
        self.a_sig_manage = A("&Manage Signatures...", self._manage_signatures,
                              None, "signature",
                              tip="Draw, import or delete saved signatures")
        self.a_read_normal = A("&Normal", lambda: self._set_reading("normal"),
                               None, "page_plain", True, "Show pages as they are")
        self.a_read_night = A("N&ight", lambda: self._set_reading("night"),
                              None, "night", True,
                              "Light text on a dark page, easier in a dark room")
        self.a_read_sepia = A("&Sepia", lambda: self._set_reading("sepia"),
                              None, "sepia", True, "Warm paper tint")
        g3 = QActionGroup(self)
        for a in (self.a_read_normal, self.a_read_night, self.a_read_sepia):
            g3.addAction(a)
        {"night": self.a_read_night, "sepia": self.a_read_sepia}.get(
            self.settings.get("reading_mode", "normal"), self.a_read_normal).setChecked(True)
        self.a_ribbon = A("Show the &Ribbon", self._toggle_ribbon, "Ctrl+F1",
                          None, True,
                          "Hide the tools and keep just the tab names")
        self.a_ribbon.setChecked(not self.settings.get("ribbon_collapsed", False))
        self.a_cover = A("&Cover Page First", self._toggle_cover, None, "cover", True,
                         "In two-page view, show page 1 on its own like a book cover")
        self.a_cover.setChecked(bool(self.settings.get("cover_offset", False)))
        self.a_add_bookmark = A("Add &Bookmark", self._add_bookmark, "Ctrl+B",
                                "bookmark_add", tip="Bookmark the page you are on")
        self.a_show_folder = A("Show in &Folder", self._show_in_folder, None, "folder",
                               tip="Open the folder that holds this file")
        self.a_save_copy = A("Save a Cop&y...", self._save_copy, None, "save_copy",
                             tip="Save a copy and keep working on this file")
        self.a_pin = A("&Pin to Recent List", self._toggle_pin, None, "pin", True,
                       "Keep this file at the top of the recent list")
        self.a_open_folder = A("Open &All PDFs in a Folder...", self._open_folder,
                               None, "folder")
        self.a_prefs = A("&Preferences...", self._show_prefs, "Ctrl+,", "prefs",
                         tip="Defaults, keyboard shortcuts and appearance")
        self.a_default = A("Make De&fault PDF App...", self._make_default,
                           None, None, False,
                           tip="Make PDF_Viewer the app that opens PDF files")
        self.a_forms = A("Highlight &Form Fields", self._toggle_forms,
                         None, "form", True,
                         tip="Shade fillable form fields in light blue")
        self.a_forms.setChecked(self.settings.get("show_forms", True))
        self.doc_actions = [self.a_reload, self.a_close, self.a_close_all, self.a_close_others, self.a_print, self.a_props, self.a_selall,
                            self.a_find, self.a_zin, self.a_zout, self.a_actual, self.a_fitpage,
                            self.a_fitwidth, self.a_single, self.a_cont, self.a_facing, self.a_rot_cw,
                            self.a_rot_ccw, self.a_hand, self.a_select, self.a_zbox, self.a_first,
                            self.a_last, self.a_prev, self.a_next, self.a_goto, self.a_present,
                            self.a_find_next, self.a_find_prev,
                            self.a_highlight, self.a_underline, self.a_strike,
                            self.a_typewriter, self.a_pen, self.a_line, self.a_arrow,
                            self.a_rect_shape, self.a_ellipse, self.a_stamp,
                            self.a_save, self.a_save_as, self.a_flatten,
                            self.a_insert_before, self.a_insert_after, self.a_delete_page,
                            self.a_duplicate_page, self.a_rot_cw_page, self.a_rot_ccw_page,
                            self.a_extract, self.a_reverse_order, self.a_split,
                            self.a_compress, self.a_export_images,
                            self.a_snapshot, self.a_ocr,
                            self.a_note, self.a_signature, self.a_date,
                            self.a_add_bookmark, self.a_show_folder,
                            self.a_save_copy, self.a_pin]
        self.markup_tool_actions = {
            "highlight": self.a_highlight, "underline": self.a_underline,
            "strikeout": self.a_strike,
            "typewriter": self.a_typewriter, "pen": self.a_pen,
            "line": self.a_line, "arrow": self.a_arrow,
            "rectangle": self.a_rect_shape, "ellipse": self.a_ellipse,
            "stamp": self.a_stamp, "snapshot": self.a_snapshot,
            "note": self.a_note, "signature": self.a_signature,
            "datestamp": self.a_date,
            "balloon": self.a_balloon,
        }
        self.context_actions = [self.a_copy, self.a_selall, None, self.a_hand, self.a_select, self.a_zbox,
                                None, self.a_zin, self.a_zout, self.a_fitpage, self.a_fitwidth, None,
                                self.a_rot_cw, self.a_rot_ccw, None, self.a_print, self.a_props]

    def _make_menus(self):
        mb = self.menuBar()
        mb.setNativeMenuBar(False)  # keep the XP menu bar inside the window on every OS
        m = mb.addMenu("&File")
        m.addAction(self.a_open)
        m.addAction(self.a_open_folder)
        self.recent_menu = m.addMenu("Open &Recent")
        m.addAction(self.a_reload)
        m.addAction(self.a_close)
        m.addAction(self.a_close_all)
        m.addSeparator()
        m.addAction(self.a_save)
        m.addAction(self.a_save_as)
        m.addAction(self.a_flatten)
        m.addAction(self.a_save_copy)
        m.addSeparator()
        m.addAction(self.a_show_folder)
        m.addAction(self.a_pin)
        m.addSeparator()
        cm = m.addMenu(icons.icon("combine"), "&Create / Combine")
        cm.addAction(self.a_combine)
        cm.addAction(self.a_images_to_pdf)
        em = m.addMenu(icons.icon("extract"), "&Export")
        em.addAction(self.a_extract)
        em.addAction(self.a_export_images)
        em.addAction(self.a_split)
        m.addAction(self.a_compress)
        m.addSeparator()
        m.addAction(self.a_print)
        m.addSeparator()
        m.addAction(self.a_props)
        m.addSeparator()
        m.addAction(self.a_exit)
        m = mb.addMenu("&Edit")
        for a in (self.a_undo, self.a_redo, None, self.a_copy, self.a_selall, None,
                  self.a_delete_annot, None, self.a_find, self.a_find_next, self.a_find_prev,
                  None, self.a_default, self.a_prefs):
            m.addSeparator() if a is None else m.addAction(a)
        # No Markup menu: the Markup ribbon tab holds the same commands, and
        # two routes with the same name in the same place is clutter. The
        # actions still live on the window, so their shortcuts keep working.
        for a in (self.a_highlight, self.a_underline, self.a_strike,
                  self.a_typewriter, self.a_pen, self.a_line, self.a_arrow,
                  self.a_rect_shape, self.a_ellipse, self.a_stamp,
                  self.a_note, self.a_signature, self.a_sig_manage,
                  self.a_date):
            self.addAction(a)
        m = mb.addMenu("&Document")
        for a in (self.a_insert_before, self.a_insert_after,
                  self.a_duplicate_page, None,
                  self.a_rot_cw_page, self.a_rot_ccw_page, None,
                  self.a_delete_page, self.a_extract, None,
                  self.a_reverse_order):
            m.addSeparator() if a is None else m.addAction(a)
        m = mb.addMenu("&Review")
        m.addAction(self.a_compare)
        m.addAction(self.a_snapshot)
        m.addSeparator()
        m.addAction(self.a_ocr)
        m = mb.addMenu("&View")
        for a in (self.a_zin, self.a_zout, self.a_actual, self.a_fitpage, self.a_fitwidth, None,
                  self.a_single, self.a_cont, self.a_facing, None, self.a_rot_cw, self.a_rot_ccw, None):
            m.addSeparator() if a is None else m.addAction(a)
        tm = m.addMenu("&Tools")
        for a in (self.a_select, self.a_hand, self.a_zbox):
            tm.addAction(a)
        nm = m.addMenu("&Go To")
        for a in (self.a_first, self.a_prev, self.a_next, self.a_last, None, self.a_goto, None,
                  self.a_back, self.a_fwd):
            nm.addSeparator() if a is None else nm.addAction(a)
        rm = m.addMenu("&Reading Mode")
        for a in (self.a_read_normal, self.a_read_night, self.a_read_sepia):
            rm.addAction(a)
        m.addAction(self.a_cover)
        m.addAction(self.a_add_bookmark)
        for a in (None, self.a_ribbon, self.a_sidebar, self.a_forms, self.a_full, self.a_present,
                  None, self.a_xpframe):
            m.addSeparator() if a is None else m.addAction(a)
        m = mb.addMenu("&Help")
        m.addAction(self.a_keys)
        m.addSeparator()
        m.addAction(self.a_about)

    def _uw(self, px):
        """A pixel width that follows the interface text size.

        Fields given a fixed width in pixels clip their text once the text is
        bigger, which is what happens on macOS where the base size is larger.
        """
        try:
            from . import theme
            factor = max(0.8, min(1.8, self.font().pointSizeF() / 9.0))
        except Exception:
            factor = 1.0
        return int(round(px * factor))

    def _make_toolbar(self):
        """Build the Excel-style ribbon, one tab per group of related tools."""
        self.ribbon = Ribbon()
        self.ribbon.setStyleSheet(RIBBON_QSS)

        # ---------------- Home ----------------
        home = self.ribbon.add_tab("home", "Home")

        g = home.add_group("File")
        g.add_big(self.a_open)
        g.add_big(self.a_save)
        g.add_small(self.a_save_as, "Save As")
        g.add_small(self.a_print, "Print")
        g.add_small(self.a_close, "Close")

        g = home.add_group("Edit")
        g.add_big(self.a_undo)
        g.add_big(self.a_redo)
        g.add_small(self.a_copy, "Copy")
        g.add_small(self.a_selall, "Select All")

        g = home.add_group("Pages")
        self.page_edit = QLineEdit()
        self.page_edit.setFixedWidth(self._uw(52))
        self.page_edit.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.page_edit.returnPressed.connect(self._page_entered)
        self.page_total = QLabel(" / 0 ")
        pagerow = QWidget()
        prl = QHBoxLayout(pagerow)
        prl.setContentsMargins(0, 0, 0, 0)
        prl.setSpacing(2)
        prl.addWidget(self.page_edit)
        prl.addWidget(self.page_total)
        g.add_big(self.a_prev, "Prev")
        g.add_big(self.a_next, "Next")
        g.add_widget(pagerow)
        g.add_small(self.a_first, "First")
        g.add_small(self.a_last, "Last")

        g = home.add_group("Zoom")
        self.zoom_box = QComboBox()
        self.zoom_box.setEditable(True)
        self.zoom_box.setFixedWidth(self._uw(104))
        self.zoom_box.addItems(["Fit Width", "Fit Page", "Actual Size", "10%", "25%",
                                "50%", "75%", "100%", "125%", "150%", "200%", "300%",
                                "400%", "800%", "1600%", "3200%", "6400%"])
        self.zoom_box.activated.connect(lambda i: self._zoom_text(self.zoom_box.itemText(i)))
        self.zoom_box.lineEdit().returnPressed.connect(
            lambda: self._zoom_text(self.zoom_box.currentText()))
        g.add_big(self.a_fitpage, "Fit Page")
        g.add_big(self.a_fitwidth, "Fit Width")
        g.add_widget(self.zoom_box)
        g.add_small(self.a_zin, "Zoom In")
        g.add_small(self.a_zout, "Zoom Out")

        g = home.add_group("Tools")
        g.add_big(self.a_select, "Select")
        g.add_big(self.a_hand, "Hand")
        g.add_small(self.a_zbox, "Marquee")
        g.add_small(self.a_rot_ccw, "Rotate Left")
        g.add_small(self.a_rot_cw, "Rotate Right")

        g = home.add_group("Find")
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Find in document")
        self.search_edit.setFixedWidth(self._uw(150))
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.returnPressed.connect(lambda: self.find(self.search_edit.text()))
        g.add_big(self.a_find)
        g.add_widget(self.search_edit)
        home.finish()


        # ---------------- Markup ----------------
        mk = self.ribbon.add_tab("markup", "Markup")

        g = mk.add_group("Text")
        g.add_big(self.a_highlight)
        g.add_big(self.a_underline)
        g.add_big(self.a_strike, "Strike")
        g.add_big(self.a_typewriter, "Text Box")

        g = mk.add_group("Draw")
        g.add_big(self.a_pen)
        g.add_big(self.a_line)
        g.add_big(self.a_arrow)
        g.add_big(self.a_rect_shape, "Rectangle")
        g.add_big(self.a_ellipse)

        g = mk.add_group("Colour")
        self.color_box = QComboBox()
        self.color_box.setFixedWidth(self._uw(104))
        for cname, rgb in COLORS.items():
            pm = QPixmap(14, 14)
            pm.fill(QColor(int(rgb[0] * 255), int(rgb[1] * 255), int(rgb[2] * 255)))
            self.color_box.addItem(QIcon(pm), cname.capitalize(), cname)
        idx = self.color_box.findData(self.settings.get("default_color", "red"))
        self.color_box.setCurrentIndex(max(0, idx))
        self.color_box.currentIndexChanged.connect(self._color_changed)
        g.add_widget(self.color_box, "Colour")
        # Text size: for the next text box, and for the one selected now.
        self.text_size_box = QComboBox()
        self.text_size_box.setEditable(True)
        self.text_size_box.setFixedWidth(self._uw(72))
        for pt in (8, 9, 10, 11, 12, 14, 16, 18, 20, 24, 28, 36, 48, 72):
            self.text_size_box.addItem(str(pt), float(pt))
        want = float(self.settings.get("text_size", 11))
        i = self.text_size_box.findText(str(int(want)))
        if i >= 0:
            self.text_size_box.setCurrentIndex(i)
        else:
            self.text_size_box.setEditText(str(want))
        self.text_size_box.setToolTip(
            "Size of text boxes, in points. Changes the selected text box, "
            "and is used for the next one you draw.")
        self.text_size_box.currentTextChanged.connect(self._text_size_changed)
        g.add_widget(self.text_size_box, "Text size")

        g = mk.add_group("Comments")
        g.add_big(self.a_note, "Comment")
        g.add_big(self.a_undo)
        g.add_big(self.a_redo)
        g.add_small(self.a_delete_annot, "Delete")
        g.add_small(self.a_save)
        g.add_small(self.a_flatten, "Flatten")
        mk.finish()

        # ---------------- Pages ----------------
        pg = self.ribbon.add_tab("pages", "Pages")

        g = pg.add_group("Insert")
        g.add_big(self.a_insert_after, "Insert After")
        g.add_big(self.a_duplicate_page, "Duplicate")
        g.add_small(self.a_insert_before, "Insert Before")

        g = pg.add_group("Arrange")
        g.add_big(self.a_rot_cw_page, "Rotate Right")
        g.add_big(self.a_rot_ccw_page, "Rotate Left")
        g.add_big(self.a_delete_page, "Delete Page")
        g.add_small(self.a_reverse_order, "Reverse Order")

        g = pg.add_group("Combine and split")
        g.add_big(self.a_combine)
        g.add_big(self.a_split)
        g.add_big(self.a_extract, "Extract Pages")

        g = pg.add_group("Export")
        g.add_big(self.a_export_images, "As Images")
        g.add_big(self.a_images_to_pdf, "From Images")
        g.add_small(self.a_compress, "Compress")
        pg.finish()

        # ---------------- Review ----------------
        rv = self.ribbon.add_tab("review", "Review")
        g = rv.add_group("Compare")
        g.add_big(self.a_compare, "Compare Revisions")
        g = rv.add_group("Capture")
        g.add_big(self.a_snapshot, "Snapshot")
        g = rv.add_group("Scanned pages")
        g.add_big(self.a_ocr, "Make Searchable")
        rv.finish()

        # ---------------- Sign and Stamp ----------------
        sp = self.ribbon.add_tab("stamps", "Sign and Stamp")
        g = sp.add_group("Signature")
        g.add_big(self.a_signature, "Sign")
        g.add_big(self.a_sig_manage, "Manage")
        self.sig_size_box = QComboBox()
        self.sig_size_box.setFixedWidth(self._uw(96))
        for label, pts in (("Small", 110.0), ("Medium", 160.0), ("Large", 230.0)):
            self.sig_size_box.addItem(label, pts)
        self.sig_size_box.setCurrentIndex(1)
        g.add_widget(self.sig_size_box, "Size")
        g = sp.add_group("Date")
        g.add_big(self.a_date, "Date")
        g = sp.add_group("Flag note")
        g.add_big(self.a_balloon, "Flag\nNote")
        self.balloon_shape_box = QComboBox()
        self.balloon_shape_box.setFixedWidth(self._uw(104))
        for label, key in (("Circle", "circle"), ("Square", "square"),
                           ("Triangle", "triangle")):
            self.balloon_shape_box.addItem(label, key)
        i = self.balloon_shape_box.findData(
            self.settings.get("balloon_shape", "circle"))
        self.balloon_shape_box.setCurrentIndex(max(0, i))
        self.balloon_shape_box.currentIndexChanged.connect(self._balloon_changed)
        g.add_widget(self.balloon_shape_box, "Shape")
        self.balloon_size_box = QComboBox()
        self.balloon_size_box.setFixedWidth(self._uw(104))
        for label, pts in (("Small", 16.0), ("Medium", 22.0), ("Large", 30.0)):
            self.balloon_size_box.addItem(label, pts)
        self.balloon_size_box.setCurrentIndex(1)
        self.balloon_size_box.currentIndexChanged.connect(self._balloon_changed)
        g.add_widget(self.balloon_size_box, "Size")
        # What the NEXT balloon will be labelled. Editable, so letters are
        # typed here rather than only by editing a balloon after placing it:
        # type A1 and the run continues A2, A3...
        self.balloon_label_edit = QLineEdit()
        self.balloon_label_edit.setFixedWidth(self._uw(72))
        self.balloon_label_edit.setToolTip(
            "The label for the next flag note. Type letters if you want them "
            "(A1, B, 4a); numbering then continues from what you typed.")
        self.balloon_label_edit.editingFinished.connect(self._balloon_label_typed)
        g.add_widget(self.balloon_label_edit, "Next")
        # Its own colour, so flag notes can stay red while the pen is blue.
        self.balloon_color_box = QComboBox()
        self.balloon_color_box.setFixedWidth(self._uw(104))
        for cname, rgb in COLORS.items():
            pm = QPixmap(14, 14)
            pm.fill(QColor(int(rgb[0] * 255), int(rgb[1] * 255), int(rgb[2] * 255)))
            self.balloon_color_box.addItem(QIcon(pm), cname.capitalize(), cname)
        i = self.balloon_color_box.findData(
            self.settings.get("balloon_color", "red"))
        self.balloon_color_box.setCurrentIndex(max(0, i))
        self.balloon_color_box.setToolTip(
            "Colour of flag notes. Changes the selected one, and is used for "
            "the next one you place.")
        self.balloon_color_box.currentIndexChanged.connect(self._balloon_changed)
        g.add_widget(self.balloon_color_box, "Colour")
        g = sp.add_group("Stamp")
        g.add_big(self.a_stamp)
        self.stamp_box = QComboBox()
        self.stamp_box.setFixedWidth(self._uw(126))
        self.stamp_box.addItems(STAMPS)
        i = self.stamp_box.findText(self.settings.get("default_stamp", "APPROVED"))
        self.stamp_box.setCurrentIndex(max(0, i))
        self.stamp_box.currentIndexChanged.connect(self._stamp_changed)
        g.add_widget(self.stamp_box, "Type")
        sp.finish()

        # ---------------- View ----------------
        vw = self.ribbon.add_tab("view", "View")
        g = vw.add_group("Page layout")
        g.add_big(self.a_single, "Single")
        g.add_big(self.a_cont, "Continuous")
        g.add_big(self.a_facing, "Two Page")
        g.add_small(self.a_cover, "Cover First")
        g = vw.add_group("Reading mode")
        g.add_big(self.a_read_normal, "Normal")
        g.add_big(self.a_read_night, "Night")
        g.add_big(self.a_read_sepia, "Sepia")
        g = vw.add_group("Show")
        g.add_small(self.a_sidebar, "Panel")
        g.add_small(self.a_forms, "Form Fields")
        g.add_small(self.a_props, "Properties")
        g.add_small(self.a_full, "Full Screen")
        g.add_small(self.a_present, "Present")
        g = vw.add_group("Bookmarks")
        g.add_big(self.a_add_bookmark, "Add Bookmark")
        g = vw.add_group("Settings")
        g.add_big(self.a_prefs, "Preferences")
        vw.finish()

        # The ribbon tabs are what you reach for constantly, so they carry the
        # larger text; the menu bar is the occasional route and sits a step
        # smaller.
        base = self.font().pointSizeF()
        self.ribbon.set_tab_text_size(base * 1.18)
        f = self.menuBar().font()
        f.setPointSizeF(max(6.5, base * 0.9))
        self.menuBar().setFont(f)
        self.ribbon.fit_height()
        self.ribbon.show_tab("home")
        self.ribbon.collapsedChanged.connect(
            lambda on: self.a_ribbon.setChecked(not on))
        if self.settings.get("ribbon_collapsed", False):
            self.ribbon.set_collapsed(True)
        # The ribbon sits directly in the window, not inside a QToolBar.
        # A widget embedded in a toolbar is handled differently on macOS and
        # can stop receiving clicks there, which made every ribbon button
        # dead while the scroll wheel still worked.
        holder = QWidget()
        holder.setObjectName("RibbonHolder")
        holder.setAutoFillBackground(True)
        hl = QVBoxLayout(holder)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(0)
        hl.addWidget(self.ribbon)
        self.ribbon_bar = holder
        self._ribbon_host.insertWidget(0, holder)

    def _spacer(self, w):
        s = QWidget()
        s.setFixedWidth(w)
        return s

    def _make_status(self):
        sb = self.statusBar()
        self.st_msg = QLabel("Ready")
        self.st_msg.setObjectName("StatusMessage")
        self.st_page = QLabel()
        self.st_zoom = QLabel()
        self.st_size = QLabel()
        self.st_pos = QLabel()
        self.st_pos.setMinimumWidth(150)
        sb.addWidget(self.st_msg, 1)
        for w in (self.st_page, self.st_zoom, self.st_size, self.st_pos):
            sb.addPermanentWidget(w)

    # ------------------------------------------------------------------ helpers
    def tab(self):
        w = self.tabs.currentWidget()
        return w if isinstance(w, DocTab) else None

    def view(self):
        t = self.tab()
        return t.view if t else None

    def _sync_tool(self, name):
        action = {"hand": self.a_hand, "select": self.a_select, "zoombox": self.a_zbox}
        action.update(self.markup_tool_actions)
        if name in action:
            action[name].setChecked(True)

    TOOL_HINTS = {
        "select": "",
        "hand": "Drag to move the page around.",
        "zoombox": "Drag a box around the area to zoom into.",
        "snapshot": "Drag a box around the area to copy it as a picture.",
        "highlight": "Select the text you want to highlight.",
        "underline": "Select the text you want to underline.",
        "strikeout": "Select the text you want to strike through.",
        "note": "Click where the comment belongs, then type it.",
        "typewriter": "Drag a box where the text should go, then type it.",
        "pen": "Hold the left button and draw.",
        "line": "Drag from one end of the line to the other.",
        "arrow": "Drag from the tail of the arrow to its point.",
        "rectangle": "Drag across the area the rectangle should cover.",
        "ellipse": "Drag across the area the ellipse should cover.",
        "stamp": "Click where the stamp should go.",
        "signature": "Click where your signature should go.",
        "datestamp": "Click where today's date should go.",
        "balloon": "Click to drop a flag note; it numbers itself. "
                   "Double-click one to change its label. (Esc to stop)",
    }

    def _tool_hint(self):
        v = self.view()
        if v is None:
            return
        hint = self.TOOL_HINTS.get(v.tool, "")
        if hint:
            self.st_msg.setText(hint + "   (Esc to stop)")
        else:
            self.st_msg.setText("Ready")

    def _on_tool(self, name):
        v = self.view()
        if v is None: return
        # Tapping the tool that is already active turns it off and goes back
        # to the normal select tool, so there is always a way out.
        if v.tool == name and name != "select":
            v.set_tool("select")
            self.a_select.setChecked(True)
        else:
            v.annot_color = self.color_box.currentData() or "red"
            v.annot_stamp = self.stamp_box.currentText()
            v.annot_width = float(self.settings.get("pen_width", 1.8))
            v.date_format = self.settings.get("date_format", "%d-%m-%Y")
            if name == "signature":
                path = self._current_signature() or self._pick_signature()
                if not path:
                    self.a_select.setChecked(True)
                    self._update_ui()
                    return
                v.sig_path = path
                v.sig_width = float(self.sig_size_box.currentData() or 160.0)
                v.balloon_shape = self.balloon_shape_box.currentData() or "circle"
                v.balloon_size = float(self.balloon_size_box.currentData() or 22.0)
                # the markup colour already on the view; balloons follow it
                v.balloon_color = (self.balloon_color_box.currentData()
                                   or "red")
                try:
                    v.text_size = float(str(self.text_size_box.currentText()))
                except (ValueError, AttributeError):
                    pass
                v._sig_cache.pop(path, None)
            v.set_tool(name)
        v.setFocus()
        self._update_ui()
        self._tool_hint()

    def _color_changed(self, _):
        v = self.view()
        if v is None: return
        name = self.color_box.currentData() or "red"
        v.annot_color = name

    def _text_size_changed(self, *_):
        """Apply the size to the next text box, and to the selected one."""
        try:
            pt = float(str(self.text_size_box.currentText()).strip())
        except ValueError:
            return
        pt = max(4.0, min(400.0, pt))
        self.settings.set("text_size", pt)
        v = self.view()
        if v is None:
            return
        v.text_size = pt
        a = v.selected_annot
        if a is not None and a.get("kind") == annots.TOOL_TYPEWRITER:
            if abs(float(a.get("fontsize", 11)) - pt) > 0.01:
                a["fontsize"] = pt
                v.ctx.dirty = True
                v.annotationsChanged.emit()
                v.viewport().update()

    def refresh_text_size(self):
        """Show the selected text box's own size when one is picked."""
        v = self.view()
        if v is None or not hasattr(self, "text_size_box"):
            return
        if self.text_size_box.lineEdit() and self.text_size_box.lineEdit().hasFocus():
            return
        a = v.selected_annot
        if a is not None and a.get("kind") == annots.TOOL_TYPEWRITER:
            pt = float(a.get("fontsize", 11))
            txt = str(int(pt)) if abs(pt - int(pt)) < 0.01 else str(pt)
            if self.text_size_box.currentText() != txt:
                self.text_size_box.blockSignals(True)
                self.text_size_box.setEditText(txt)
                self.text_size_box.blockSignals(False)

    def _balloon_label_typed(self):
        """Use what was typed for the next balloon, and continue from it."""
        v = self.view()
        if v is None:
            return
        v.balloon_next = self.balloon_label_edit.text().strip()
        v.viewport().update()

    def refresh_balloon_label(self):
        """Show the label the next click will place."""
        v = self.view()
        if v is None or not hasattr(self, "balloon_label_edit"):
            return
        if self.balloon_label_edit.hasFocus():
            return
        try:
            self.balloon_label_edit.setText(v.pending_balloon_label())
        except Exception:
            pass

    def _balloon_changed(self, *_):
        shape = self.balloon_shape_box.currentData() or "circle"
        colour = self.balloon_color_box.currentData() or "red"
        self.settings.set("balloon_shape", shape)
        self.settings.set("balloon_color", colour)
        v = self.view()
        if v is None:
            return
        v.balloon_shape = shape
        v.balloon_color = colour
        v.balloon_size = float(self.balloon_size_box.currentData() or 22.0)
        # Apply to the flag note selected now, the way the text size box does.
        a = v.selected_annot
        if a is not None and a.get("kind") == annots.TOOL_BALLOON:
            changed = False
            if a.get("color") != colour:
                a["color"] = colour
                changed = True
            if a.get("shape") != shape:
                a["shape"] = shape
                changed = True
            if changed:
                v.ctx.dirty = True
                v.annotationsChanged.emit()
        v.viewport().update()

    def refresh_balloon_controls(self):
        """Show the selected flag note's own colour and shape."""
        v = self.view()
        if v is None or not hasattr(self, "balloon_color_box"):
            return
        a = v.selected_annot
        if a is None or a.get("kind") != annots.TOOL_BALLOON:
            return
        for box, key, default in ((self.balloon_color_box, "color", "red"),
                                  (self.balloon_shape_box, "shape", "circle")):
            i = box.findData(a.get(key, default))
            if i >= 0 and i != box.currentIndex():
                box.blockSignals(True)
                box.setCurrentIndex(i)
                box.blockSignals(False)

    def _stamp_changed(self, _):
        v = self.view()
        if v is None: return
        v.annot_stamp = self.stamp_box.currentText()

    def save_doc(self):
        t = self.tab()
        if not t: return
        try:
            t.ctx.save()
            self.st_msg.setText("Saved %s" % t.ctx.name)
        except Exception as e:
            QMessageBox.warning(self.window(), APP_NAME,
                                "Could not save: %s" % e)

    def save_as(self):
        t = self.tab()
        if not t: return
        from PySide6.QtWidgets import QFileDialog
        start = os.path.splitext(t.ctx.path)[0] + " - marked.pdf"
        path, _ = QFileDialog.getSaveFileName(self.window(), "Save As", start, "PDF files (*.pdf)")
        if not path: return
        if not path.lower().endswith(".pdf"): path += ".pdf"
        try:
            t.ctx.save(path)
            self.st_msg.setText("Saved as %s" % os.path.basename(path))
        except Exception as e:
            QMessageBox.warning(self.window(), APP_NAME, "Could not save: %s" % e)

    def flatten_save(self):
        t = self.tab()
        if not t: return
        from PySide6.QtWidgets import QFileDialog
        start = os.path.splitext(t.ctx.path)[0] + " - flattened.pdf"
        path, _ = QFileDialog.getSaveFileName(self.window(), "Flatten and Save",
                                              start, "PDF files (*.pdf)")
        if not path: return
        if not path.lower().endswith(".pdf"): path += ".pdf"
        try:
            t.ctx.save(path, flatten=True)
            self.st_msg.setText("Flattened copy saved as %s" % os.path.basename(path))
        except Exception as e:
            QMessageBox.warning(self.window(), APP_NAME,
                                "Could not flatten: %s" % e)

    # ======================================================================
    # Phase 3 — page operations
    # ======================================================================
    def active_view(self):
        return self.view()

    def _ctx(self):
        t = self.tab()
        return t.ctx if t else None

    def _current_page(self):
        v = self.view()
        return v.cur_page if v else 0

    def _insert_before(self):
        ctx = self._ctx()
        if not ctx: return
        page_ops.insert_blank(ctx, self._current_page() - 1)
        self.st_msg.setText("Inserted blank page")

    def _insert_after(self):
        ctx = self._ctx()
        if not ctx: return
        page_ops.insert_blank(ctx, self._current_page())
        self.st_msg.setText("Inserted blank page")

    def _delete_current(self):
        ctx = self._ctx()
        if not ctx: return
        if ctx.count <= 1:
            QMessageBox.warning(self.window(), APP_NAME, "You can't delete the only page.")
            return
        pno = self._current_page()
        ret = QMessageBox.question(self.window(), APP_NAME,
                                   "Delete page %d from this document?" % (pno + 1),
                                   QMessageBox.StandardButton.Yes
                                   | QMessageBox.StandardButton.No)
        if ret != QMessageBox.StandardButton.Yes:
            return
        page_ops.delete_pages(ctx, [pno])
        self.st_msg.setText("Deleted page")

    def _duplicate_current(self):
        ctx = self._ctx()
        if not ctx: return
        page_ops.duplicate_page(ctx, self._current_page())
        self.st_msg.setText("Duplicated page")

    def _rotate_current_cw(self):
        ctx = self._ctx()
        if not ctx: return
        page_ops.rotate_pages(ctx, [self._current_page()], 90)
        self.st_msg.setText("Rotated page clockwise")

    def _rotate_current_ccw(self):
        ctx = self._ctx()
        if not ctx: return
        page_ops.rotate_pages(ctx, [self._current_page()], -90)
        self.st_msg.setText("Rotated page counter-clockwise")

    def _reverse_pages(self):
        ctx = self._ctx()
        if not ctx or ctx.count < 2: return
        ret = QMessageBox.question(self.window(), APP_NAME,
                                   "Reverse the order of all %d pages?" % ctx.count,
                                   QMessageBox.StandardButton.Yes
                                   | QMessageBox.StandardButton.No)
        if ret != QMessageBox.StandardButton.Yes:
            return
        page_ops.reorder_pages(ctx, list(range(ctx.count - 1, -1, -1)))
        self.st_msg.setText("Reversed page order")

    def _extract_dialog(self):
        _c = self._ctx()
        if _c:
            _c.sync_markup()      # include markup that is not saved yet
        ctx = self._ctx()
        if not ctx: return
        dlg = dialogs.ExtractDialog(ctx, parent=self.window())
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        pages = dlg.range_widget.selected_pages()
        if pages is None:
            QMessageBox.warning(self.window(), APP_NAME,
                                "The page range is not valid.")
            return
        if not pages:
            return
        each = dlg.each_page.isChecked()
        delete_after = dlg.delete_after.isChecked()
        if each:
            d = QFileDialog.getExistingDirectory(self.window(), "Choose folder for extracted files")
            if not d: return
            stem = dlg.file_stem()
            n = 0
            for p in pages:
                out = os.path.join(d, "%s_p%03d.pdf" % (stem, p + 1))
                page_ops.extract_pages_to(ctx, [p], out)
                n += 1
            QMessageBox.information(self.window(), APP_NAME,
                                    "Extracted %d page%s to\n%s" %
                                    (n, "s" if n > 1 else "", d))
        else:
            default = os.path.splitext(ctx.path)[0] + "_pages.pdf"
            path, _ = QFileDialog.getSaveFileName(self.window(), "Extract Pages",
                                                  default, "PDF files (*.pdf)")
            if not path: return
            if not path.lower().endswith(".pdf"): path += ".pdf"
            n = page_ops.extract_pages_to(ctx, pages, path)
            QMessageBox.information(self.window(), APP_NAME,
                                    "Extracted %d page%s to\n%s" %
                                    (n, "s" if n > 1 else "", path))
        if delete_after and len(pages) < ctx.count:
            page_ops.delete_pages(ctx, pages)
            self.st_msg.setText("Extracted and removed pages")

    def _combine_dialog(self):
        initial = []
        t = self.tab()
        if t:
            initial.append(t.ctx.path)
        dlg = dialogs.CombineDialog(initial_paths=initial, parent=self.window())
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        paths = dlg.paths()
        if len(paths) < 2:
            QMessageBox.warning(self.window(), APP_NAME,
                                "Add at least two PDFs to combine.")
            return
        default = os.path.splitext(paths[0])[0] + "_combined.pdf"
        out, _ = QFileDialog.getSaveFileName(self.window(), "Save combined PDF",
                                              default, "PDF files (*.pdf)")
        if not out: return
        if not out.lower().endswith(".pdf"): out += ".pdf"
        prog = QProgressDialog("Combining PDFs...", "Cancel", 0, len(paths), self.window())
        prog.setWindowModality(Qt.WindowModality.WindowModal)
        prog.show()
        def cb(i, n):
            prog.setValue(i)
            QApplication.processEvents()
        n = page_ops.merge_pdfs(paths, out, progress_cb=cb)
        prog.close()
        if n:
            ret = QMessageBox.information(self.window(), APP_NAME,
                                          "Combined %d PDF%s into\n%s\n\nOpen it now?" %
                                          (n, "s" if n > 1 else "", out),
                                          QMessageBox.StandardButton.Yes
                                          | QMessageBox.StandardButton.No)
            if ret == QMessageBox.StandardButton.Yes:
                self.open_file(out)
        else:
            QMessageBox.warning(self.window(), APP_NAME,
                                "No files could be combined (all were protected or invalid).")

    def _split_dialog(self):
        _c = self._ctx()
        if _c and (_c.annotations or _c.dirty):
            _c.sync_markup()
            _c.apply_working()    # these tools read the file on disk
        ctx = self._ctx()
        t = self.tab()
        if not (ctx and t): return
        dlg = dialogs.SplitDialog(ctx.count,
                                  default_stem=os.path.splitext(ctx.name)[0],
                                  parent=self.window())
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        out_dir = QFileDialog.getExistingDirectory(self.window(),
                                                    "Choose folder for split files")
        if not out_dir: return
        mode = dlg.mode()
        try:
            pattern = dlg.naming_pattern()
            if mode == "chunk":
                outputs = page_ops.split_pdf(ctx.working_path, out_dir,
                                             dlg.chunk(), naming=pattern)
            elif mode == "single":
                outputs = page_ops.split_pdf(ctx.working_path, out_dir, 1,
                                             naming=pattern)
            else:
                outputs = page_ops.split_by_ranges(ctx.working_path, out_dir,
                                                   dlg.ranges(), naming=pattern)
        except Exception as e:
            QMessageBox.warning(self.window(), APP_NAME, "Could not split: %s" % e)
            return
        QMessageBox.information(self.window(), APP_NAME,
                                "Created %d file%s in\n%s" %
                                (len(outputs), "s" if len(outputs) != 1 else "",
                                 out_dir))

    def _make_default(self):
        from . import defaults
        if not defaults.can_offer():
            QMessageBox.information(self.window(), APP_NAME,
                                    "Setting a default app is handled by the "
                                    "operating system here.")
            return
        ok, msg = defaults.make_default(self.window())
        box = QMessageBox.information if ok else QMessageBox.warning
        box(self.window(), APP_NAME, msg)

    def _compress_dialog(self):
        ctx = self._ctx()
        start = ctx.path if ctx else ""
        size = 0
        if start:
            try:
                size = os.path.getsize(start)
            except OSError:
                size = 0
        dlg = dialogs.CompressDialog(start, size, parent=self.window())
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        src, level = dlg.source(), dlg.level()
        default = os.path.splitext(src)[0] + "_compressed.pdf"
        out, _ = QFileDialog.getSaveFileName(self.window(), "Save compressed PDF",
                                              default, "PDF files (*.pdf)")
        if not out:
            return
        if not out.lower().endswith(".pdf"):
            out += ".pdf"
        if os.path.normcase(os.path.abspath(out)) == os.path.normcase(os.path.abspath(src)):
            QMessageBox.information(self.window(), APP_NAME,
                                    "Choose a different name for the compressed "
                                    "copy, so your original is kept.")
            return
        prog = QProgressDialog("Compressing...", None, 0, 4, self.window())
        prog.setWindowModality(Qt.WindowModality.WindowModal)
        prog.setMinimumDuration(0)
        prog.show()

        def cb(i, n, what):
            prog.setLabelText(what + "...")
            prog.setValue(i)
            QApplication.processEvents()

        try:
            orig_size = os.path.getsize(src)
            new_size, detail = page_ops.compress_pdf(src, out, level=level,
                                                     progress_cb=cb)
        except Exception as e:
            prog.close()
            QMessageBox.warning(self.window(), APP_NAME,
                                "Could not compress: %s" % e)
            return
        prog.close()
        saved = orig_size - new_size
        pct = (saved / orig_size * 100.0) if orig_size else 0.0
        if saved <= 0:
            body = ("This file is already about as small as it goes at this "
                    "setting.\n\nBefore: %s\nAfter: %s\n\nTry a stronger "
                    "setting if you need it smaller."
                    % (dialogs.pretty_bytes(orig_size),
                       dialogs.pretty_bytes(new_size)))
            QMessageBox.information(self.window(), APP_NAME, body)
            return
        body = ("Before: %s\nAfter: %s\nSaved: %s (%.1f%%)\n\nWhat was done: %s"
                % (dialogs.pretty_bytes(orig_size),
                   dialogs.pretty_bytes(new_size),
                   dialogs.pretty_bytes(saved), pct, detail))
        self.st_msg.setText("Compressed to %s, %.0f%% smaller"
                            % (dialogs.pretty_bytes(new_size), pct))
        if dlg.open_after():
            QMessageBox.information(self.window(), APP_NAME, body)
            self.open_file(out)
        else:
            QMessageBox.information(self.window(), APP_NAME, body)

    def _images_to_pdf_dialog(self):
        dlg = dialogs.ImagesToPdfDialog(parent=self.window())
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        paths = dlg.paths()
        if not paths:
            QMessageBox.warning(self.window(), APP_NAME, "Add at least one image.")
            return
        default = os.path.splitext(paths[0])[0] + ".pdf"
        out, _ = QFileDialog.getSaveFileName(self.window(), "Save PDF",
                                              default, "PDF files (*.pdf)")
        if not out: return
        if not out.lower().endswith(".pdf"): out += ".pdf"
        try:
            n = page_ops.images_to_pdf(paths, out,
                                       page_size=dlg.page_size(),
                                       margin_mm=dlg.margin_mm())
        except Exception as e:
            QMessageBox.warning(self.window(), APP_NAME, "Could not create PDF: %s" % e)
            return
        if n:
            ret = QMessageBox.information(self.window(), APP_NAME,
                                          "Created PDF with %d page%s\n\nOpen it now?" %
                                          (n, "s" if n > 1 else ""),
                                          QMessageBox.StandardButton.Yes
                                          | QMessageBox.StandardButton.No)
            if ret == QMessageBox.StandardButton.Yes:
                self.open_file(out)

    # ======================================================================
    # Phase 4 - compare, snapshot, OCR
    # ======================================================================
    def _compare_dialog(self):
        ctx = self._ctx()
        dlg = dialogs.CompareDialog(ctx.path if ctx else "", parent=self.window())
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        old_p, new_p = dlg.old_path(), dlg.new_path()
        a, b = cmp_mod.quick_page_count_check(old_p, new_p)
        if a and b and a != b:
            ret = QMessageBox.question(
                self.window(), APP_NAME,
                "The two files have different page counts (%d and %d).\n\n"
                "Pages are compared one to one, and pages that exist in only "
                "one file are shown on their own.\n\nCarry on?" % (a, b),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if ret != QMessageBox.StandardButton.Yes:
                return
        default = os.path.splitext(new_p)[0] + "_compared.pdf"
        out, _ = QFileDialog.getSaveFileName(self.window(), "Save comparison",
                                              default, "PDF files (*.pdf)")
        if not out:
            return
        if not out.lower().endswith(".pdf"):
            out += ".pdf"
        total = max(a, b) or 1
        prog = QProgressDialog("Comparing revisions...", "Cancel", 0, total,
                               self.window())
        prog.setWindowModality(Qt.WindowModality.WindowModal)
        prog.show()
        cancelled = {"v": False}

        def cb(i, n):
            prog.setValue(i)
            QApplication.processEvents()
            if prog.wasCanceled():
                cancelled["v"] = True

        try:
            res = cmp_mod.compare_documents(
                old_p, new_p, out, dpi=dlg.selected_dpi(),
                threshold=dlg.threshold(), progress_cb=cb,
                only_changed=dlg.changed_only())
        except Exception as e:
            prog.close()
            QMessageBox.warning(self.window(), APP_NAME,
                                "Could not compare: %s" % e)
            return
        prog.close()
        if cancelled["v"]:
            self.st_msg.setText("Compare cancelled")
            return
        changed = res["changed_pages"]
        if changed:
            nums = ", ".join(str(n) for n in res["changed_page_numbers"][:18])
            if len(res["changed_page_numbers"]) > 18:
                nums += ", ..."
            body = ("%d of %d pages changed.\n\nPages: %s\n\n"
                    "Red is geometry only in the old revision, blue is only "
                    "in the new one.\n\nOpen the comparison now?"
                    % (changed, res["total_pages"], nums))
        else:
            body = ("No differences found across %d pages.\n\n"
                    "Open the comparison now?" % res["total_pages"])
        ret = QMessageBox.information(self.window(), APP_NAME, body,
                                      QMessageBox.StandardButton.Yes
                                      | QMessageBox.StandardButton.No)
        if ret == QMessageBox.StandardButton.Yes:
            self.open_file(out)

    def _on_snapshot(self, img):
        try:
            w, h = img.width(), img.height()
        except Exception:
            w = h = 0
        self.st_msg.setText("Copied %d x %d picture to the clipboard" % (w, h))

    def _ocr_dialog(self):
        _c = self._ctx()
        if _c and (_c.annotations or _c.dirty):
            _c.sync_markup()
            _c.apply_working()    # these tools read the file on disk
        ctx = self._ctx()
        if not ctx:
            return
        if not ocr_mod.is_available():
            QMessageBox.information(self.window(), APP_NAME,
                                    ocr_mod.DOWNLOAD_NOTE)
            return
        try:
            scans = [i for i in range(ctx.count)
                     if ocr_mod.page_needs_ocr(ctx.doc, i)]
        except Exception:
            scans = []
        dlg = dialogs.OcrDialog(ctx, ocr_mod.languages(), scans,
                                parent=self.window())
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        pages = dlg.range_widget.selected_pages()
        if pages is None:
            QMessageBox.warning(self.window(), APP_NAME,
                                "The page range is not valid.")
            return
        if not pages:
            return
        default = os.path.splitext(ctx.path)[0] + "_searchable.pdf"
        out, _ = QFileDialog.getSaveFileName(self.window(), "Save searchable PDF",
                                              default, "PDF files (*.pdf)")
        if not out:
            return
        if not out.lower().endswith(".pdf"):
            out += ".pdf"
        prog = QProgressDialog("Reading pages with OCR...", "Cancel", 0,
                               ctx.count, self.window())
        prog.setWindowModality(Qt.WindowModality.WindowModal)
        prog.show()

        def cb(i, n):
            prog.setValue(i)
            QApplication.processEvents()

        try:
            res = ocr_mod.ocr_document(
                ctx.working_path, out, pages=pages, dpi=dlg.selected_dpi(),
                lang=dlg.selected_lang(), progress_cb=cb,
                skip_text_pages=dlg.skip_pages_with_text())
        except RuntimeError:
            prog.close()
            QMessageBox.information(self.window(), APP_NAME,
                                    ocr_mod.DOWNLOAD_NOTE)
            return
        except Exception as e:
            prog.close()
            QMessageBox.warning(self.window(), APP_NAME,
                                "OCR failed: %s" % e)
            return
        prog.close()
        done = len(res["processed"])
        parts = ["Read %d page%s." % (done, "s" if done != 1 else "")]
        if res["skipped"]:
            parts.append("%d already had text and were left alone."
                         % len(res["skipped"]))
        if res["failed"]:
            parts.append("%d could not be read." % len(res["failed"]))
        parts.append("\nOpen the searchable copy now?")
        ret = QMessageBox.information(self.window(), APP_NAME,
                                      "\n".join(parts),
                                      QMessageBox.StandardButton.Yes
                                      | QMessageBox.StandardButton.No)
        if ret == QMessageBox.StandardButton.Yes:
            self.open_file(out)

    # ======================================================================
    # Shortcuts and preferences
    # ======================================================================
    def _build_registry(self):
        """Every command, by name, with the shortcut it shipped with."""
        P = QKeySequence.SequenceFormat.PortableText
        N = QKeySequence.SequenceFormat.NativeText
        self.registry = {name: obj for name, obj in vars(self).items()
                         if name.startswith("a_") and isinstance(obj, QAction)}
        self.default_seqs = {n: list(a.shortcuts()) for n, a in self.registry.items()}
        self.default_shortcuts = {n: a.shortcut().toString(P)
                                  for n, a in self.registry.items()}
        self.base_tips = {}
        for n, a in self.registry.items():
            tip, sc = a.toolTip(), a.shortcut().toString(N)
            if sc and tip.endswith(" (%s)" % sc):
                tip = tip[:-len(" (%s)" % sc)]
            self.base_tips[n] = tip
        self._apply_shortcuts()

    def _apply_shortcuts(self):
        N = QKeySequence.SequenceFormat.NativeText
        over = self.settings.get("shortcuts", {}) or {}
        for n, a in self.registry.items():
            if n in over:
                a.setShortcuts([QKeySequence(over[n])] if over[n] else [])
            else:
                a.setShortcuts(list(self.default_seqs[n]))
            sc = a.shortcut().toString(N)
            a.setToolTip(self.base_tips[n] + (" (%s)" % sc if sc else ""))

    def _commands(self):
        P = QKeySequence.SequenceFormat.PortableText
        return [(n, prefs_mod.clean_name(a.text()), a.shortcut().toString(P),
                 self.default_shortcuts[n])
                for n, a in self.registry.items() if a.text()]

    def _show_prefs(self, start_tab=0):
        if isinstance(start_tab, bool) or not isinstance(start_tab, int):
            start_tab = 0
        cur = {k: self.settings.get(k) for k in prefs_mod.DEFAULTS}
        dlg = prefs_mod.PreferencesDialog(cur, self._commands(), start_tab,
                                          parent=self.window())
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        for k, val in dlg.values().items():
            self.settings.set(k, val)
        self.settings.set("shortcuts", dlg.shortcut_overrides())
        self.settings.save()
        self.apply_prefs()
        self.st_msg.setText("Preferences saved")

    def _doc_tabs(self):
        return [self.tabs.widget(i) for i in range(self.tabs.count())
                if isinstance(self.tabs.widget(i), DocTab)]

    def apply_prefs(self):
        """Push saved preferences into everything that is already open."""
        self._apply_shortcuts()
        panels_mod.set_thumb_size(self.settings.get("thumb_size", "medium"))
        mode = self.settings.get("reading_mode", "normal")
        {"night": self.a_read_night, "sepia": self.a_read_sepia}.get(
            mode, self.a_read_normal).setChecked(True)
        forms = bool(self.settings.get("show_forms", True))
        self.a_forms.setChecked(forms)
        i = self.color_box.findData(self.settings.get("default_color", "red"))
        if i >= 0:
            self.color_box.setCurrentIndex(i)
        i = self.stamp_box.findText(self.settings.get("default_stamp", "APPROVED"))
        if i >= 0:
            self.stamp_box.setCurrentIndex(i)
        for t in self._doc_tabs():
            t.view.show_forms = forms
            t.view.set_reading_mode(mode)
            t.view.annot_width = float(self.settings.get("pen_width", 1.8))
            t.view.date_format = self.settings.get("date_format", "%d-%m-%Y")
            t.sidebar.thumbs.apply_size()
        self._update_ui()

    # ======================================================================
    # Reading comfort
    # ======================================================================
    def _set_reading(self, mode):
        self.settings.set("reading_mode", mode)
        self.settings.save()
        for t in self._doc_tabs():
            t.view.set_reading_mode(mode)
        self.st_msg.setText({"night": "Night mode on", "sepia": "Sepia mode on"}.get(
            mode, "Normal page colours"))

    def _toggle_ribbon(self):
        on = not self.a_ribbon.isChecked()
        self.ribbon.set_collapsed(on)
        self.settings.set("ribbon_collapsed", on)
        self.settings.save()
        self.st_msg.setText("Ribbon hidden - double-click a tab name to bring it back"
                            if on else "Ready")

    def _toggle_cover(self):
        on = self.a_cover.isChecked()
        self.settings.set("cover_offset", on)
        self.settings.save()
        for t in self._doc_tabs():
            t.view.set_cover_offset(on)
        v = self.view()
        if on and v is not None and v.mode != "facing":
            self.a_facing.trigger()   # the option only shows in two-page view

    def _add_bookmark(self):
        t = self.tab()
        if not t:
            return
        if t.sidebar.marks.add_current():
            t.sidebar.show_bookmarks()
            self.st_msg.setText("Bookmarked page %d" % (t.view.cur_page + 1))

    # ======================================================================
    # Workflow
    # ======================================================================
    def _show_in_folder(self, path=None):
        if not path:
            ctx = self._ctx()
            if not ctx:
                return
            path = ctx.path
        path = os.path.normpath(path)
        try:
            if _sys.platform == "win32":
                subprocess.Popen(["explorer", "/select,", path])
            elif _sys.platform == "darwin":
                subprocess.Popen(["open", "-R", path])
            else:
                QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(path)))
        except Exception as e:
            QMessageBox.warning(self.window(), APP_NAME,
                                "Could not open the folder: %s" % e)

    def _save_copy(self):
        ctx = self._ctx()
        if not ctx:
            return
        start = os.path.splitext(ctx.path)[0] + " - copy.pdf"
        path, _ = QFileDialog.getSaveFileName(self.window(), "Save a Copy", start,
                                              "PDF files (*.pdf)")
        if not path:
            return
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        if os.path.normcase(os.path.abspath(path)) == os.path.normcase(ctx.path):
            QMessageBox.information(self.window(), APP_NAME,
                                    "That is the file you have open. Choose a "
                                    "different name for the copy, or use Save.")
            return
        try:
            ctx.save_copy(path)
            self.st_msg.setText("Copy saved as %s" % os.path.basename(path))
        except Exception as e:
            QMessageBox.warning(self.window(), APP_NAME,
                                "Could not save the copy: %s" % e)

    def _toggle_pin(self):
        ctx = self._ctx()
        if not ctx:
            return
        on = self.a_pin.isChecked()
        self.settings.set_pinned(ctx.path, on)
        self.settings.save()
        self._refresh_recent()
        self.st_msg.setText("Pinned to the recent list" if on else "Unpinned")

    def _open_folder(self):
        start = self.settings.get("last_dir", os.path.expanduser("~"))
        d = QFileDialog.getExistingDirectory(self.window(),
                                             "Open all PDFs in a folder", start)
        if not d:
            return
        files = sorted(f for f in os.listdir(d) if f.lower().endswith(".pdf"))
        if not files:
            QMessageBox.information(self.window(), APP_NAME,
                                    "There are no PDF files in that folder.")
            return
        if len(files) > 15:
            ret = QMessageBox.question(
                self.window(), APP_NAME,
                "That folder holds %d PDF files. Open all of them?" % len(files),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if ret != QMessageBox.StandardButton.Yes:
                return
        for f in files:
            self.open_file(os.path.join(d, f))

    # ======================================================================
    # Signatures
    # ======================================================================
    def _current_signature(self):
        path = self.settings.get("signature_current")
        if path and os.path.exists(path):
            return path
        saved = self.sig_store.paths()
        return saved[-1] if saved else None

    def _pick_signature(self):
        """Open the signature window; return the one chosen, or None."""
        dlg = SignatureDialog(self.sig_store, self._current_signature(),
                              parent=self.window())
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        path = dlg.selected_path()
        if path:
            self.settings.set("signature_current", path)
            self.settings.save()
        return path

    def _manage_signatures(self, *_):
        path = self._pick_signature()
        v = self.view()
        if path and v is not None and v.tool != "signature":
            self._on_tool("signature")
        return path

    def _toggle_forms(self):
        on = self.a_forms.isChecked()
        self.settings.set("show_forms", on)
        for i in range(self.tabs.count()):
            t = self.tabs.widget(i)
            if isinstance(t, DocTab):
                t.view.show_forms = on
                t.view.viewport().update()

    def _export_images_dialog(self):
        _c = self._ctx()
        if _c:
            _c.sync_markup()      # include markup that is not saved yet
        ctx = self._ctx()
        if not ctx: return
        dlg = dialogs.ExportImagesDialog(ctx, parent=self.window())
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        pages = dlg.range_widget.selected_pages()
        if pages is None:
            QMessageBox.warning(self.window(), APP_NAME, "The page range is not valid.")
            return
        if not pages: return
        out_dir = QFileDialog.getExistingDirectory(self.window(),
                                                    "Choose folder for images")
        if not out_dir: return
        try:
            outputs = page_ops.export_pages_as_images(
                ctx, pages, out_dir, dpi=dlg.selected_dpi(),
                fmt=dlg.selected_format(), stem=dlg.file_stem())
        except Exception as e:
            QMessageBox.warning(self.window(), APP_NAME, "Could not export: %s" % e)
            return
        QMessageBox.information(self.window(), APP_NAME,
                                "Saved %d image%s to\n%s" %
                                (len(outputs), "s" if len(outputs) != 1 else "",
                                 out_dir))

    def undo_annot(self):
        v = self.view()
        if v: v.undo_annot()

    def redo_annot(self):
        v = self.view()
        if v: v.redo_annot()

    def delete_selected_annot(self):
        v = self.view()
        if v: v.delete_selected_annot()

    def _on_view(self, name):
        v = self.view()
        if v is None:
            return
        ops = {
            "copy": v.copy, "select_all": v.select_all,
            "zoom_in": v.zoom_in, "zoom_out": v.zoom_out, "actual": v.actual_size,
            "fit_page": lambda: v.fit("page"), "fit_width": lambda: v.fit("width"),
            "single": lambda: v.set_mode("single"), "continuous": lambda: v.set_mode("continuous"),
            "facing": lambda: v.set_mode("facing"), "rot_cw": lambda: v.rotate(90),
            "rot_ccw": lambda: v.rotate(-90), "hand": lambda: v.set_tool("hand"),
            "select": lambda: v.set_tool("select"), "zoombox": lambda: v.set_tool("zoombox"),
            "first": lambda: v.go_to_page(0), "last": lambda: v.go_to_page(v.ctx.count - 1),
            "prev": lambda: v.step_page(-1), "next": lambda: v.step_page(1),
            "back": v.back, "forward": v.forward,
        }
        ops[name]()
        if name not in ("copy",):
            v.setFocus()
        self._update_ui()

    def _zoom_text(self, text):
        v = self.view()
        if v is None:
            return
        t = text.strip().lower()
        if t == "fit width":
            v.fit("width")
        elif t == "fit page":
            v.fit("page")
        elif t == "actual size":
            v.actual_size()
        else:
            try:
                v.set_zoom(float(t.replace("%", "").strip()) / 100.0)
            except ValueError:
                pass
        v.setFocus()
        self._update_ui()

    def _page_entered(self):
        v = self.view()
        if v and self.page_edit.text():
            v.go_to_page(int(self.page_edit.text()) - 1)
            v.setFocus()

    def _cycle_tab(self, d):
        n = self.tabs.count()
        if n > 1:
            self.tabs.setCurrentIndex((self.tabs.currentIndex() + d) % n)

    # ------------------------------------------------------------------ files
    def open_dialog(self):
        start = self.settings.get("last_dir", os.path.expanduser("~"))
        paths, _ = QFileDialog.getOpenFileNames(self.window(), "Open", start, OPEN_FILTER)
        for p in paths:
            self.open_file(p)

    def open_files(self, paths):
        for p in paths:
            self.open_file(p)
        top = self.window()
        if top.isMinimized():
            top.showNormal()
        top.raise_()
        top.activateWindow()

    def open_file(self, path, index=None, state=None):
        if not path:
            return
        path = os.path.abspath(path)
        for i in range(self.tabs.count()):
            if os.path.normcase(self.tabs.widget(i).ctx.path) == os.path.normcase(path):
                self.tabs.setCurrentIndex(i)
                return
        if not os.path.isfile(path):
            QMessageBox.warning(self.window(), APP_NAME, "This file could not be found:\n%s" % path)
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            ctx = DocContext(path)
        except Exception as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self.window(), APP_NAME,
                                "This file could not be opened. It may be damaged or not a PDF.\n\n%s\n\n%s" % (path, e))
            return
        QApplication.restoreOverrideCursor()
        if ctx.needs_password:
            prompt = "\u201c%s\u201d is protected. Enter the document password:" % ctx.name
            while True:
                pw, ok = QInputDialog.getText(self.window(), "Password", prompt, QLineEdit.EchoMode.Password)
                if not ok:
                    ctx.close()
                    return
                if ctx.authenticate(pw):
                    break
                prompt = "That password is not correct. Try again:"
        ctx.finalize()
        if ctx.count == 0:
            QMessageBox.warning(self.window(), APP_NAME, "This document has no pages.")
            ctx.close()
            return
        ctx.pool = self.pool  # used by apply_working() after page edits
        ctx.settings = self.settings
        tab = DocTab(ctx, self.pool)
        tab.set_sidebar(self.sidebar_on)
        self._wire(tab)
        st = state or self.settings.file_state(path)
        fit = self.settings.get("default_fit", "page")
        fresh = not st
        if fresh:
            st = {"page": 0, "mode": self.settings.get("default_mode", "continuous")}
        if fresh or (state is None and self.settings.get("always_default_zoom", False)):
            st = dict(st)
            if fit == "actual":
                st["fit"], st["zoom"] = None, 1.0
            else:
                st["fit"] = fit if fit in ("page", "width") else "page"
        tab.view.pending_state = st
        if index is None:
            index = self.tabs.addTab(tab, icons.icon("app"), ctx.name)
        else:
            index = self.tabs.insertTab(index, tab, icons.icon("app"), ctx.name)
        self.tabs.setTabToolTip(index, path)
        self.stack.setCurrentWidget(self.tabs)
        self.tabs.setCurrentIndex(index)
        self.settings.add_recent(path)
        self.settings.set("last_dir", os.path.dirname(path))
        self._refresh_recent()
        self.st_msg.setText("Opened %s" % ctx.name)

    def _wire(self, tab):
        v = tab.view
        v.context_actions = self.context_actions
        v.show_forms = self.settings.get("show_forms", True)
        v.snapshotTaken.connect(self._on_snapshot)
        v.escapePressed.connect(self._tool_hint)
        v.set_reading_mode(self.settings.get("reading_mode", "normal"))
        v.cover_offset = bool(self.settings.get("cover_offset", False))
        v.annot_color = self.settings.get("default_color", "red")
        v.annot_width = float(self.settings.get("pen_width", 1.8))
        v.date_format = self.settings.get("date_format", "%d-%m-%Y")
        cur = lambda: self.tab() is tab
        v.pageChanged.connect(lambda _: cur() and self._update_ui())
        v.zoomChanged.connect(lambda _: cur() and self._update_ui())
        v.navChanged.connect(lambda: cur() and self._update_ui())
        v.toolChanged.connect(lambda _: cur() and self._update_ui())
        v.selectionChanged.connect(lambda _: cur() and self._update_ui())
        v.cursorInfo.connect(lambda info: cur() and self._cursor(info))
        v.annotationsChanged.connect(lambda: cur() and self._update_ui())
        v.toolChanged.connect(lambda name: cur() and self._sync_tool(name))

    def close_all_tabs(self):
        """Close every tab, asking about unsaved work one file at a time.

        Cancel on any file stops the whole operation, leaving that file and
        the ones not yet reached still open - nothing is discarded silently.
        """
        while self.tabs.count():
            before = self.tabs.count()
            self.close_tab(self.tabs.count() - 1)
            if self.tabs.count() == before:      # the user pressed Cancel
                return

    def close_other_tabs(self, keep_index=None):
        if keep_index is None or keep_index is False:
            keep_index = self.tabs.currentIndex()
        keep = self.tabs.widget(keep_index)
        i = self.tabs.count() - 1
        while i >= 0:
            if self.tabs.widget(i) is not keep:
                before = self.tabs.count()
                self.close_tab(i)
                if self.tabs.count() == before:  # Cancel stops the sweep
                    return
            i -= 1

    def _tab_bar_menu(self, pos):
        bar = self.tabs.tabBar()
        index = bar.tabAt(pos)
        if index < 0:
            return
        menu = QMenu(self.window())
        act_close = menu.addAction("Close")
        act_others = menu.addAction("Close Others")
        act_all = menu.addAction("Close All")
        act_others.setEnabled(self.tabs.count() > 1)
        menu.addSeparator()
        act_folder = menu.addAction("Show in Folder")
        chosen = menu.exec(bar.mapToGlobal(pos))
        if chosen is act_close:
            self.close_tab(index)
        elif chosen is act_others:
            self.close_other_tabs(index)
        elif chosen is act_all:
            self.close_all_tabs()
        elif chosen is act_folder:
            self._show_in_folder(self.tabs.widget(index).ctx.path)

    def close_tab(self, index):
        """Close one tab; returns True if it closed, False if the user kept it."""
        if index < 0:
            return False
        tab = self.tabs.widget(index)
        if tab.ctx.dirty:
            resp = QMessageBox.question(self.window(), APP_NAME,
                "There are unsaved annotations in %s.\nSave before closing?" % tab.ctx.name,
                QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard
                | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Save)
            if resp == QMessageBox.StandardButton.Cancel:
                return False
            if resp == QMessageBox.StandardButton.Save:
                try:
                    tab.ctx.save()
                except Exception as e:
                    QMessageBox.warning(self.window(), APP_NAME, "Save failed: %s" % e)
                    return False
        self.settings.set_file_state(tab.ctx.path, tab.view.state())
        self.tabs.removeTab(index)
        tab.shutdown()
        tab.deleteLater()
        if self.tabs.count() == 0:
            self.stack.setCurrentWidget(self.start)
            self._refresh_recent()
        self._update_ui()

        return True
    def reload_current(self):
        t = self.tab()
        if not t:
            return
        i, path, st = self.tabs.currentIndex(), t.ctx.path, t.view.state()
        self.close_tab(i)
        self.open_file(path, index=i, state=st)

    def _refresh_recent(self):
        pinned = self.settings.pinned()
        pkeys = {os.path.normcase(p) for p in pinned}
        rec = [p for p in self.settings.recent() if os.path.normcase(p) not in pkeys]
        self.recent_menu.clear()
        for p in pinned:
            a = self.recent_menu.addAction(icons.icon("pin"), p)
            a.triggered.connect(lambda _=False, p=p: self.open_file(p))
        if pinned:
            self.recent_menu.addSeparator()
        for i, p in enumerate(rec):
            a = self.recent_menu.addAction("&%d  %s" % ((i + 1) % 10, p))
            a.triggered.connect(lambda _=False, p=p: self.open_file(p))
        rec = pinned + rec
        if rec:
            self.recent_menu.addSeparator()
            self.recent_menu.addAction("Clear List", self._clear_recent)
        else:
            a = self.recent_menu.addAction("(empty)")
            a.setEnabled(False)
        self.start.set_recent(rec)

    def _clear_recent(self):
        self.settings.clear_recent()
        self._refresh_recent()

    # ------------------------------------------------------------------ ui state
    def _tab_changed(self, _):
        t = self.tab()
        name = t.ctx.name if t else None
        self.setWindowTitle("%s - %s" % (name, APP_NAME) if name else APP_NAME)
        if t:
            t.view.setFocus()
        self._update_ui()

    def _update_ui(self):
        v = self.view()
        has = v is not None
        for a in self.doc_actions:
            a.setEnabled(has)
        self.page_edit.setEnabled(has)
        self.zoom_box.setEnabled(has)
        self.search_edit.setEnabled(has)
        self.a_copy.setEnabled(has and v.has_selection())
        self.a_back.setEnabled(has and v.can_back())
        self.a_fwd.setEnabled(has and v.can_forward())
        self.a_pin.setChecked(bool(has and self.settings.is_pinned(v.ctx.path)))
        if has:
            self.a_undo.setEnabled(v.ctx.undo.can_undo())
            self.a_redo.setEnabled(v.ctx.undo.can_redo())
            self.a_delete_annot.setEnabled(v.selected_annot is not None)
            self.a_save.setEnabled(v.ctx.dirty)
        else:
            self.a_undo.setEnabled(False)
            self.a_redo.setEnabled(False)
            self.a_delete_annot.setEnabled(False)
            self.a_save.setEnabled(False)
        if not has:
            self.page_edit.setText("")
            self.page_total.setText(" / 0 ")
            self.zoom_box.setEditText("")
            for w in (self.st_page, self.st_zoom, self.st_size, self.st_pos):
                w.setText("")
                w.hide()
            return
        for w in (self.st_page, self.st_zoom, self.st_size, self.st_pos):
            w.show()
        n = v.ctx.count
        self.page_edit.setText(str(v.cur_page + 1))
        self.page_total.setText(" / %d " % n)
        self.a_prev.setEnabled(v.cur_page > 0)
        self.a_next.setEnabled(v.cur_page < n - 1)
        if not self.zoom_box.lineEdit().hasFocus():
            self.zoom_box.setEditText("%g%%" % round(v.zoom * 100, 1))
        # Light the fit that is actually in force. fit_mode is cleared as soon
        # as the user zooms by any other means, so none of them stays lit
        # while showing a zoom that is no longer a fit.
        self.refresh_balloon_label()
        self.refresh_text_size()
        self.refresh_balloon_controls()
        self._close_all_btn.setVisible(self.tabs.count() >= 2)
        self.a_close_all.setEnabled(self.tabs.count() >= 1)
        self.a_fitpage.setChecked(v.fit_mode == "page")
        self.a_fitwidth.setChecked(v.fit_mode == "width")
        self.a_actual.setChecked(v.fit_mode is None and abs(v.zoom - 1.0) < 0.005)
        # Everything else that shows an on/off state is read back from the
        # thing it controls, so a button can never claim a state the document
        # is not actually in - whichever route changed it.
        {"night": self.a_read_night, "sepia": self.a_read_sepia}.get(
            v.reading_mode, self.a_read_normal).setChecked(True)
        self.a_cover.setChecked(bool(v.cover_offset))
        self.a_forms.setChecked(bool(v.show_forms))
        self.a_sidebar.setChecked(self.tab().sidebar.isVisible())
        self.a_full.setChecked(self.window().isFullScreen())
        self.a_ribbon.setChecked(not self.ribbon.collapsed)
        {"single": self.a_single, "continuous": self.a_cont, "facing": self.a_facing}[v.mode].setChecked(True)
        act = {"hand": self.a_hand, "select": self.a_select,
               "zoombox": self.a_zbox}.get(v.tool)
        if act is None:
            act = self.markup_tool_actions.get(v.tool)
        if act is not None:
            act.setChecked(True)
        self.st_page.setText("Page %d of %d" % (v.cur_page + 1, n))
        self.st_zoom.setText("%g%%" % round(v.zoom * 100, 1))
        w, h = v.ctx.sizes[v.cur_page]
        name = paper_name(w, h)
        dims = "%.0f \u00d7 %.0f mm" % (w * 25.4 / 72, h * 25.4 / 72)
        self.st_size.setText("%s (%s)" % (name, dims) if name else dims)

    def _cursor(self, info):
        if info is None:
            self.st_pos.setText("")
        else:
            self.st_pos.setText("X: %.1f  Y: %.1f mm" % (info[1], info[2]))

    # ------------------------------------------------------------------ commands
    def find(self, term=None):
        t = self.tab()
        if not t:
            return
        if isinstance(term, str) and term.strip():
            t.show_search(term.strip())
        else:
            # No term given: the Find button acts as a toggle.
            if t.search.isVisible():
                t.hide_search()
                t.view.setFocus()
                return
            sel = t.view.selected_text().strip()
            if sel and "\n" not in sel and len(sel) < 80:
                t.show_search(sel)
                self.search_edit.setText(sel)
            else:
                t.show_search()

    def _find_step(self, d):
        t = self.tab()
        if t:
            if not t.search.isVisible():
                t.search.show()
            t.search.step(d)

    def toggle_sidebar(self):
        self.sidebar_on = self.a_sidebar.isChecked()
        self.settings.set("sidebar", self.sidebar_on)
        for i in range(self.tabs.count()):
            self.tabs.widget(i).set_sidebar(self.sidebar_on)

    def toggle_fullscreen(self):
        top = self.window()
        # Only delegate to a DIFFERENT top-level widget (the XP shell).
        # When the native window frame is in use, top IS this window, and
        # delegating would call this method forever.
        if top is not self and hasattr(top, "toggle_fullscreen"):
            on = top.toggle_fullscreen()
        else:
            on = not top.isFullScreen()
            top.showFullScreen() if on else top.showNormal()
        self.a_full.setChecked(on)

    def present(self):
        t = self.tab()
        if not t:
            return
        if self.present_win is not None:
            self.present_win.close()
        self.present_win = PresentationWindow(t.ctx, self.pool, t.view.cur_page)
        screen = self.window().screen()
        self.present_win.setGeometry(screen.geometry())
        self.present_win.showFullScreen()
        self.present_win.activateWindow()
        self.present_win.view.setFocus()

    def goto_dialog(self):
        v = self.view()
        if not v:
            return
        n, ok = QInputDialog.getInt(self.window(), "Go to Page", "Page number (1 - %d):" % v.ctx.count,
                                    v.cur_page + 1, 1, v.ctx.count)
        if ok:
            v.go_to_page(n - 1)

    def print_doc(self):
        _c = self._ctx()
        if _c:
            _c.sync_markup()      # include markup that is not saved yet
        t = self.tab()
        if not t:
            return
        ctx, v = t.ctx, t.view
        # How it should look on paper, before the printer is chosen: the
        # driver cannot tell markup from linework, so these are ours to do.
        opts = dialogs.PrintOptionsDialog(self.settings, self.window())
        if opts.exec() != QDialog.DialogCode.Accepted:
            return
        opts.save_if_asked()
        colour_mode = opts.colour_mode()
        line_weight = opts.line_weight()
        markup_black = opts.markup_black()

        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setDocName(ctx.name)
        printer.setFromTo(1, ctx.count)
        dlg = QPrintDialog(printer, self.window())
        dlg.setWindowTitle("Print")
        dlg.setOption(QAbstractPrintDialog.PrintDialogOption.PrintPageRange, True)
        dlg.setOption(QAbstractPrintDialog.PrintDialogOption.PrintCurrentPage, True)
        try:
            dlg.setMinMax(1, ctx.count)
        except Exception:
            pass
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        rng = printer.printRange()
        if rng == QPrinter.PrintRange.CurrentPage:
            pages = [v.cur_page]
        elif rng == QPrinter.PrintRange.PageRange:
            pages = list(range(max(1, printer.fromPage()) - 1, min(ctx.count, printer.toPage())))
        else:
            pages = list(range(ctx.count))
        if not pages:
            return
        painter = QPainter()
        if not painter.begin(printer):
            QMessageBox.warning(self.window(), APP_NAME, "The printer could not be started.")
            return
        res = printer.resolution()
        area = printer.pageLayout().paintRectPixels(res)
        aw, ah = area.width(), area.height()
        dpi = min(res, 300)
        prog = QProgressDialog("Printing %s..." % ctx.name, "Cancel", 0, len(pages), self.window())
        prog.setWindowTitle("Printing")
        prog.setWindowModality(Qt.WindowModality.WindowModal)
        prog.setMinimumDuration(300)
        for k, pno in enumerate(pages):
            if prog.wasCanceled():
                printer.abort()
                break
            if k:
                printer.newPage()
            page = ctx.doc.load_page(pno)
            pw, ph = page.rect.width, page.rect.height
            turn = (pw > ph) != (aw > ah)
            tw, th = ((ph, pw) if turn else (pw, ph))
            tw, th = tw / 72 * res, th / 72 * res
            f = min(1.0, aw / tw, ah / th)          # shrink oversized pages, never enlarge
            z = dpi / 72 * f
            pix = page.get_pixmap(matrix=fitz.Matrix(z, z).prerotate(90 if turn else 0), alpha=False)
            img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888)
            if colour_mode != "colour" or line_weight != "normal":
                import numpy as np
                arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(
                    pix.height, pix.stride)[:, :pix.width * 3].reshape(
                    pix.height, pix.width, 3)
                arr = printing.prepare(arr, colour_mode, line_weight,
                                       dpi=int(dpi),
                                       colour_to_black=markup_black)
                arr = np.ascontiguousarray(arr)
                self._print_buf = arr        # keep alive while it is drawn
                img = QImage(arr.data, arr.shape[1], arr.shape[0],
                             arr.shape[1] * 3, QImage.Format.Format_RGB888)
            dw, dh = tw * f, th * f
            painter.drawImage(QRectF((aw - dw) / 2, (ah - dh) / 2, dw, dh), img)
            prog.setValue(k + 1)
            QApplication.processEvents()
        painter.end()
        prog.close()
        self._print_buf = None
        how = []
        if colour_mode == "bw":
            how.append("black and white")
        if line_weight != "normal":
            how.append("%s lines" % line_weight)
        self.st_msg.setText("Sent %d page%s to the printer%s." % (
            len(pages), "" if len(pages) == 1 else "s",
            (" (%s)" % ", ".join(how)) if how else ""))

    def show_properties(self):
        t = self.tab()
        if not t:
            return
        ctx = t.ctx
        md = ctx.doc.metadata or {}
        dlg = QDialog(self.window())
        dlg.setWindowTitle("Document Properties")
        dlg.setMinimumWidth(460)
        lay = QVBoxLayout(dlg)
        def group(title, rows):
            g = QGroupBox(title)
            f = QFormLayout(g)
            f.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
            for k, val in rows:
                lab = QLabel(str(val) if val else "-")
                lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                lab.setWordWrap(True)
                f.addRow(k + ":", lab)
            lay.addWidget(g)
        size = ctx.file_size
        nice = "%.2f MB" % (size / 1048576) if size > 1048576 else "%.1f KB" % (size / 1024)
        group("Description", [("File", ctx.path), ("Title", md.get("title")), ("Author", md.get("author")),
                              ("Subject", md.get("subject")), ("Keywords", md.get("keywords"))])
        w, h = ctx.sizes[t.view.cur_page]
        group("Advanced", [("Created", _pdf_date(md.get("creationDate"))),
                           ("Modified", _pdf_date(md.get("modDate"))),
                           ("Application", md.get("creator")), ("PDF producer", md.get("producer")),
                           ("PDF version", md.get("format")), ("File size", "%s (%s bytes)" % (nice, format(size, ","))),
                           ("Pages", ctx.count),
                           ("Page size", "%.1f \u00d7 %.1f mm" % (w * 25.4 / 72, h * 25.4 / 72)),
                           ("Security", md.get("encryption") or "No security")])
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
        bb.accepted.connect(dlg.accept)
        lay.addWidget(bb)
        dlg.exec()

    def show_keys(self):
        """List the shortcuts as they are now, including any the user changed."""
        N = QKeySequence.SequenceFormat.NativeText
        rows = sorted((prefs_mod.clean_name(act.text()), act.shortcut().toString(N))
                      for act in self.registry.values()
                      if act.text() and not act.shortcut().isEmpty())
        mouse = [
            ("Ctrl + mouse wheel", "Zoom at the mouse"),
            ("Middle mouse drag", "Move the page with any tool"),
            ("Click an active tool again", "Leave that tool"),
            ("Double-click a markup", "Add or edit its comment"),
            ("Drag a thumbnail", "Move a page to a new position"),
            ("Ctrl + click thumbnails", "Select several pages"),
            ("Right-click a thumbnail", "Insert, rotate, duplicate, extract, delete"),
        ]
        def table(pairs):
            return "<table cellspacing=0 cellpadding=3>" + "".join(
                "<tr><td><b>%s</b></td><td>&nbsp;&nbsp;%s</td></tr>" % pr
                for pr in pairs) + "</table>"
        html = ("<p style='margin:6px 0 2px 0'><b>Keyboard</b></p>"
                + table([(sc, name) for name, sc in rows])
                + "<p style='margin:12px 0 2px 0'><b>Mouse</b></p>" + table(mouse))
        dlg = QDialog(self.window())
        dlg.setWindowTitle("Keyboard Shortcuts")
        dlg.resize(460, 620)
        lay = QVBoxLayout(dlg)
        tb = QTextBrowser()
        tb.setHtml(html)
        lay.addWidget(tb)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
        change = bb.addButton("Change Shortcuts...",
                              QDialogButtonBox.ButtonRole.ActionRole)
        change.clicked.connect(dlg.accept)
        change.clicked.connect(lambda: QTimer.singleShot(0, lambda: self._show_prefs(2)))
        bb.accepted.connect(dlg.accept)
        lay.addWidget(bb)
        dlg.exec()

    def show_about(self):
        box = QMessageBox(self.window())
        box.setWindowTitle("About %s" % APP_NAME)
        box.setIconPixmap(icons.icon("app").pixmap(48, 48))
        box.setText("<b>%s</b> &nbsp;version %s" % (APP_NAME, VERSION))
        box.setInformativeText("Offline PDF viewer for Windows.<br><br>"
                               "PDF engine: MuPDF via PyMuPDF %s (AGPL licence).<br>"
                               "Interface: Qt for Python (LGPL licence)." % fitz.VersionBind)
        box.exec()

    def _toggle_frame(self):
        self.settings.set("xp_frame", self.a_xpframe.isChecked())
        QMessageBox.information(self.window(), APP_NAME, "The window frame changes the next time you start the viewer.")

    # ------------------------------------------------------------------ drag & drop
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        for url in e.mimeData().urls():
            if url.isLocalFile():
                self.open_file(url.toLocalFile())

    # ------------------------------------------------------------------ shutdown
    def shutdown(self):
        if self._down:
            return True
        self._down = True
        if self.present_win is not None:
            self.present_win.close()
        top = self.window()
        maxed = getattr(top, "maximized", top.isMaximized())
        if hasattr(top, "set_maximized_state") and maxed:
            top.set_maximized_state(False)
        if getattr(top, "fullscreen", False):
            top.toggle_fullscreen()
        self.settings.set("geometry", bytes(top.saveGeometry().toBase64()).decode())
        self.settings.set("maximized", bool(maxed))
        session = [self.tabs.widget(i).ctx.path for i in range(self.tabs.count())
                   if isinstance(self.tabs.widget(i), DocTab)]
        self.settings.set("session", session)
        self.settings.set("session_index", self.tabs.currentIndex())
        while self.tabs.count():
            self.close_tab(0)
        self.settings.save()
        self.pool.shutdown()
        return True

    def closeEvent(self, e):
        self.shutdown()
        e.accept()


def _pdf_date(s):
    if not s or not s.startswith("D:") or len(s) < 10:
        return s
    s = s[2:]
    try:
        out = "%s-%s-%s" % (s[0:4], s[4:6], s[6:8])
        if len(s) >= 12:
            out += " %s:%s" % (s[8:10], s[10:12])
        return out
    except Exception:
        return s
