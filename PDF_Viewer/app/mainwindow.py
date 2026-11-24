import os

from PySide6.QtCore import Qt, Signal, QSize, QTimer, QByteArray, QRectF
from PySide6.QtGui import QAction, QKeySequence, QActionGroup, QIntValidator, QImage, QPainter, QPixmap, QColor, QIcon
from PySide6.QtWidgets import (QMainWindow, QWidget, QTabWidget, QStackedWidget, QToolBar, QLabel,
                               QLineEdit, QComboBox, QFileDialog, QMessageBox, QInputDialog, QVBoxLayout,
                               QHBoxLayout, QFrame, QPushButton, QListWidget, QListWidgetItem, QDialog,
                               QFormLayout, QDialogButtonBox, QTextBrowser, QApplication, QProgressDialog,
                               QGroupBox, QSizePolicy)
from PySide6.QtPrintSupport import QPrinter, QPrintDialog, QAbstractPrintDialog

from . import icons
from .document import DocContext, FILE_TYPES, paper_name
from .panels import DocTab
from .pdfview import PdfView
from .pool import RenderPool
from .worker import fitz
from . import annotations as annots
from .annotations import COLORS, STAMPS
from . import page_ops
from . import dialogs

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
        s = QLabel("Opens PDF files on this computer. No internet connection needed.")
        s.setObjectName("StartSub")
        tl.addWidget(t)
        tl.addWidget(s)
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
        pl.addSpacing(14)
        head2 = QLabel("Details")
        head2.setObjectName("TaskHeader")
        pl.addWidget(head2)
        box2 = QFrame()
        box2.setObjectName("TaskBody")
        yl = QVBoxLayout(box2)
        yl.setContentsMargins(10, 8, 10, 10)
        det = QLabel("Ctrl+O  Open\nCtrl+P  Print\nCtrl+F  Find\nF4  Pages panel\nCtrl+L  Present")
        det.setStyleSheet("color:#000000;")
        yl.addWidget(det)
        pl.addWidget(box2)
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
        self.tabs.currentChanged.connect(self._tab_changed)
        self.stack.addWidget(self.start)
        self.stack.addWidget(self.tabs)
        self.setCentralWidget(self.stack)

        self._make_actions()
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
        self.a_actual = A("&Actual Size", v("actual"), "Ctrl+1", "actual")
        self.a_fitpage = A("&Fit Page", v("fit_page"), "Ctrl+0", "fit_page")
        self.a_fitwidth = A("Fit &Width", v("fit_width"), "Ctrl+2", "fit_width")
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
        self.a_note = A("Sticky &Note", vt("note"), "N", "note", True, "Add a sticky note")
        self.a_typewriter = A("&Text Box", vt("typewriter"), "T", "typewriter", True, "Type text on the page")
        self.a_pen = A("&Pen", vt("pen"), "P", "pen", True, "Freehand drawing")
        self.a_line = A("&Line", vt("line"), None, "line", True, "Draw a line")
        self.a_arrow = A("&Arrow", vt("arrow"), None, "arrow", True, "Draw an arrow")
        self.a_rect_shape = A("&Rectangle", vt("rectangle"), None, "rect_shape", True, "Draw a rectangle")
        self.a_ellipse = A("&Ellipse", vt("ellipse"), None, "ellipse", True, "Draw an ellipse")
        self.a_cloud = A("&Cloud", vt("cloud"), "C", "cloud", True,
                         "Draw a revision cloud (click to add points, Enter or double-click to finish)")
        self.a_stamp = A("St&amp", vt("stamp"), None, "stamp", True, "Add a stamp")
        g2 = QActionGroup(self)
        for a in (self.a_hand, self.a_select, self.a_zbox,
                  self.a_highlight, self.a_underline, self.a_strike,
                  self.a_note, self.a_typewriter, self.a_pen,
                  self.a_line, self.a_arrow, self.a_rect_shape, self.a_ellipse,
                  self.a_cloud, self.a_stamp):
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
        self.a_xpframe.setChecked(self.settings.get("xp_frame", True))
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
        self.a_forms = A("Highlight &Form Fields", self._toggle_forms,
                         None, "form", True,
                         tip="Shade fillable form fields in light blue")
        self.a_forms.setChecked(self.settings.get("show_forms", True))
        self.doc_actions = [self.a_reload, self.a_close, self.a_print, self.a_props, self.a_selall,
                            self.a_find, self.a_zin, self.a_zout, self.a_actual, self.a_fitpage,
                            self.a_fitwidth, self.a_single, self.a_cont, self.a_facing, self.a_rot_cw,
                            self.a_rot_ccw, self.a_hand, self.a_select, self.a_zbox, self.a_first,
                            self.a_last, self.a_prev, self.a_next, self.a_goto, self.a_present,
                            self.a_find_next, self.a_find_prev,
                            self.a_highlight, self.a_underline, self.a_strike, self.a_note,
                            self.a_typewriter, self.a_pen, self.a_line, self.a_arrow,
                            self.a_rect_shape, self.a_ellipse, self.a_cloud, self.a_stamp,
                            self.a_save, self.a_save_as, self.a_flatten,
                            self.a_insert_before, self.a_insert_after, self.a_delete_page,
                            self.a_duplicate_page, self.a_rot_cw_page, self.a_rot_ccw_page,
                            self.a_extract, self.a_reverse_order, self.a_split,
                            self.a_compress, self.a_export_images]
        self.markup_tool_actions = {
            "highlight": self.a_highlight, "underline": self.a_underline,
            "strikeout": self.a_strike, "note": self.a_note,
            "typewriter": self.a_typewriter, "pen": self.a_pen,
            "line": self.a_line, "arrow": self.a_arrow,
            "rectangle": self.a_rect_shape, "ellipse": self.a_ellipse,
            "cloud": self.a_cloud, "stamp": self.a_stamp,
        }
        self.context_actions = [self.a_copy, self.a_selall, None, self.a_hand, self.a_select, self.a_zbox,
                                None, self.a_zin, self.a_zout, self.a_fitpage, self.a_fitwidth, None,
                                self.a_rot_cw, self.a_rot_ccw, None, self.a_print, self.a_props]

    def _make_menus(self):
        mb = self.menuBar()
        mb.setNativeMenuBar(False)  # keep the XP menu bar inside the window on every OS
        m = mb.addMenu("&File")
        m.addAction(self.a_open)
        self.recent_menu = m.addMenu("Open &Recent")
        m.addAction(self.a_reload)
        m.addAction(self.a_close)
        m.addSeparator()
        m.addAction(self.a_save)
        m.addAction(self.a_save_as)
        m.addAction(self.a_flatten)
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
                  self.a_delete_annot, None, self.a_find, self.a_find_next, self.a_find_prev):
            m.addSeparator() if a is None else m.addAction(a)
        m = mb.addMenu("&Markup")
        for a in (self.a_highlight, self.a_underline, self.a_strike, None,
                  self.a_note, self.a_typewriter, None,
                  self.a_pen, self.a_line, self.a_arrow, None,
                  self.a_rect_shape, self.a_ellipse, self.a_cloud, None,
                  self.a_stamp):
            m.addSeparator() if a is None else m.addAction(a)
        m = mb.addMenu("&Document")
        for a in (self.a_insert_before, self.a_insert_after,
                  self.a_duplicate_page, None,
                  self.a_rot_cw_page, self.a_rot_ccw_page, None,
                  self.a_delete_page, self.a_extract, None,
                  self.a_reverse_order):
            m.addSeparator() if a is None else m.addAction(a)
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
        for a in (None, self.a_sidebar, self.a_forms, self.a_full, self.a_present,
                  None, self.a_xpframe):
            m.addSeparator() if a is None else m.addAction(a)
        m = mb.addMenu("&Help")
        m.addAction(self.a_keys)
        m.addSeparator()
        m.addAction(self.a_about)

    def _make_toolbar(self):
        tb = QToolBar("Standard Buttons")
        tb.setMovable(False)
        tb.setIconSize(QSize(24, 24))
        tb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.addToolBar(tb)
        tb.addAction(self.a_back)
        tb.addAction(self.a_fwd)
        tb.addSeparator()
        tb.addAction(self.a_open)
        tb.addAction(self.a_print)
        tb.addSeparator()
        tb.addAction(self.a_prev)
        tb.addAction(self.a_next)
        self.page_edit = QLineEdit()
        self.page_edit.setFixedWidth(42)
        self.page_edit.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.page_edit.setValidator(QIntValidator(1, 999999))
        self.page_edit.returnPressed.connect(self._page_entered)
        self.page_edit.setToolTip("Page number - type a number and press Enter")
        self.page_total = QLabel(" / 0 ")
        tb.addWidget(self._spacer(4))
        tb.addWidget(self.page_edit)
        tb.addWidget(self.page_total)
        tb.addSeparator()
        tb.addAction(self.a_zout)
        self.zoom_box = QComboBox()
        self.zoom_box.setEditable(True)
        self.zoom_box.setFixedWidth(92)
        self.zoom_box.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.zoom_box.addItems(["Fit Width", "Fit Page", "Actual Size", "10%", "25%", "50%", "75%",
                                "100%", "125%", "150%", "200%", "300%", "400%", "800%", "1600%", "3200%", "6400%"])
        self.zoom_box.activated.connect(lambda i: self._zoom_text(self.zoom_box.itemText(i)))
        self.zoom_box.lineEdit().returnPressed.connect(lambda: self._zoom_text(self.zoom_box.currentText()))
        tb.addWidget(self.zoom_box)
        tb.addAction(self.a_zin)
        tb.addAction(self.a_fitwidth)
        tb.addAction(self.a_fitpage)
        tb.addSeparator()
        tb.addAction(self.a_select)
        tb.addAction(self.a_hand)
        tb.addAction(self.a_zbox)
        tb.addSeparator()
        tb.addAction(self.a_rot_ccw)
        tb.addAction(self.a_rot_cw)
        tb.addSeparator()
        tb.addAction(self.a_sidebar)
        tb.addAction(self.a_present)
        stretch1 = QWidget()
        stretch1.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        tb.addWidget(stretch1)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Find in document")
        self.search_edit.setFixedWidth(170)
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.returnPressed.connect(lambda: self.find(self.search_edit.text()))
        tb.addWidget(self.search_edit)
        go = QAction(icons.icon("search"), "Find", self)
        go.setToolTip("Find (Enter)")
        go.triggered.connect(lambda: self.find(self.search_edit.text()))
        tb.addAction(go)
        tb.addWidget(self._spacer(4))

        # ---- second row: markup and page operations ----
        self.addToolBarBreak()
        tb = QToolBar("Markup and Pages")
        tb.setMovable(False)
        tb.setIconSize(QSize(24, 24))
        tb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.addToolBar(tb)
        # Markup section
        tb.addAction(self.a_highlight)
        tb.addAction(self.a_underline)
        tb.addAction(self.a_strike)
        tb.addSeparator()
        tb.addAction(self.a_note)
        tb.addAction(self.a_typewriter)
        tb.addSeparator()
        tb.addAction(self.a_pen)
        tb.addAction(self.a_line)
        tb.addAction(self.a_arrow)
        tb.addAction(self.a_rect_shape)
        tb.addAction(self.a_ellipse)
        tb.addAction(self.a_cloud)
        tb.addSeparator()
        tb.addAction(self.a_stamp)
        # colour picker
        self.color_box = QComboBox()
        self.color_box.setFixedWidth(84)
        self.color_box.setToolTip("Markup colour")
        for name in ("red", "yellow", "green", "blue", "orange", "pink", "black"):
            pm = QPixmap(14, 14)
            pm.fill(QColor(int(COLORS[name][0]*255), int(COLORS[name][1]*255), int(COLORS[name][2]*255)))
            self.color_box.addItem(QIcon(pm), name.title(), name)
        self.color_box.setCurrentText("Red")
        self.color_box.currentIndexChanged.connect(self._color_changed)
        tb.addWidget(self.color_box)
        # stamp picker
        self.stamp_box = QComboBox()
        self.stamp_box.setFixedWidth(100)
        self.stamp_box.setToolTip("Stamp type")
        for name in STAMPS:
            self.stamp_box.addItem(name)
        self.stamp_box.currentIndexChanged.connect(self._stamp_changed)
        tb.addWidget(self.stamp_box)
        tb.addSeparator()
        tb.addAction(self.a_save)
        tb.addAction(self.a_undo)
        tb.addAction(self.a_redo)
        tb.addAction(self.a_delete_annot)
        tb.addSeparator()
        # Page operations section
        tb.addAction(self.a_insert_after)
        tb.addAction(self.a_duplicate_page)
        tb.addAction(self.a_rot_cw_page)
        tb.addAction(self.a_delete_page)
        tb.addAction(self.a_extract)
        tb.addSeparator()
        tb.addAction(self.a_combine)
        tb.addAction(self.a_split)
        tb.addAction(self.a_export_images)
        tb.addWidget(self._spacer(4))
        stretch2 = QWidget()
        stretch2.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        tb.addWidget(stretch2)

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

    def _on_tool(self, name):
        v = self.view()
        if v is None: return
        v.set_tool(name)
        v.setFocus()
        self._update_ui()

    def _color_changed(self, _):
        v = self.view()
        if v is None: return
        name = self.color_box.currentData() or "red"
        v.annot_color = name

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
            stem = os.path.splitext(ctx.name)[0]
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
        ctx = self._ctx()
        t = self.tab()
        if not (ctx and t): return
        dlg = dialogs.SplitDialog(ctx.count, parent=self.window())
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        out_dir = QFileDialog.getExistingDirectory(self.window(),
                                                    "Choose folder for split files")
        if not out_dir: return
        mode = dlg.mode()
        try:
            if mode == "chunk":
                outputs = page_ops.split_pdf(ctx.working_path, out_dir, dlg.chunk())
            elif mode == "single":
                outputs = page_ops.split_pdf(ctx.working_path, out_dir, 1)
            else:
                outputs = page_ops.split_by_ranges(ctx.working_path, out_dir, dlg.ranges())
        except Exception as e:
            QMessageBox.warning(self.window(), APP_NAME, "Could not split: %s" % e)
            return
        QMessageBox.information(self.window(), APP_NAME,
                                "Created %d file%s in\n%s" %
                                (len(outputs), "s" if len(outputs) != 1 else "",
                                 out_dir))

    def _compress_dialog(self):
        path, _ = QFileDialog.getOpenFileName(self.window(), "Choose PDF to compress",
                                                self._ctx().path if self._ctx() else "",
                                                "PDF files (*.pdf)")
        if not path: return
        default = os.path.splitext(path)[0] + "_compressed.pdf"
        out, _ = QFileDialog.getSaveFileName(self.window(), "Save compressed PDF",
                                              default, "PDF files (*.pdf)")
        if not out: return
        if not out.lower().endswith(".pdf"): out += ".pdf"
        try:
            orig_size = os.path.getsize(path)
            new_size = page_ops.compress_pdf(path, out)
            saved = orig_size - new_size
            pct = (saved / orig_size * 100.0) if orig_size else 0
            QMessageBox.information(self.window(), APP_NAME,
                                    "Compressed:\n\nBefore: %s\nAfter: %s\nSaved: %s (%.1f%%)" %
                                    (dialogs.pretty_bytes(orig_size),
                                     dialogs.pretty_bytes(new_size),
                                     dialogs.pretty_bytes(max(0, saved)), pct))
        except Exception as e:
            QMessageBox.warning(self.window(), APP_NAME, "Could not compress: %s" % e)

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

    def _toggle_forms(self):
        on = self.a_forms.isChecked()
        self.settings.set("show_forms", on)
        for i in range(self.tabs.count()):
            t = self.tabs.widget(i)
            if isinstance(t, DocTab):
                t.view.show_forms = on
                t.view.viewport().update()

    def _export_images_dialog(self):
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
                ctx, pages, out_dir, dpi=dlg.selected_dpi(), fmt=dlg.selected_format())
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
        tab = DocTab(ctx, self.pool)
        tab.set_sidebar(self.sidebar_on)
        self._wire(tab)
        st = state or self.settings.file_state(path)
        if not st:
            w, h = ctx.sizes[0]
            st = {"fit": "page" if w > h else "width", "page": 0}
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
        cur = lambda: self.tab() is tab
        v.pageChanged.connect(lambda _: cur() and self._update_ui())
        v.zoomChanged.connect(lambda _: cur() and self._update_ui())
        v.navChanged.connect(lambda: cur() and self._update_ui())
        v.toolChanged.connect(lambda _: cur() and self._update_ui())
        v.selectionChanged.connect(lambda _: cur() and self._update_ui())
        v.cursorInfo.connect(lambda info: cur() and self._cursor(info))
        v.annotationsChanged.connect(lambda: cur() and self._update_ui())
        v.toolChanged.connect(lambda name: cur() and self._sync_tool(name))

    def close_tab(self, index):
        if index < 0:
            return
        tab = self.tabs.widget(index)
        if tab.ctx.dirty:
            resp = QMessageBox.question(self.window(), APP_NAME,
                "There are unsaved annotations in %s.\nSave before closing?" % tab.ctx.name,
                QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard
                | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Save)
            if resp == QMessageBox.StandardButton.Cancel:
                return
            if resp == QMessageBox.StandardButton.Save:
                try:
                    tab.ctx.save()
                except Exception as e:
                    QMessageBox.warning(self.window(), APP_NAME, "Save failed: %s" % e)
                    return
        self.settings.set_file_state(tab.ctx.path, tab.view.state())
        self.tabs.removeTab(index)
        tab.shutdown()
        tab.deleteLater()
        if self.tabs.count() == 0:
            self.stack.setCurrentWidget(self.start)
            self._refresh_recent()
        self._update_ui()

    def reload_current(self):
        t = self.tab()
        if not t:
            return
        i, path, st = self.tabs.currentIndex(), t.ctx.path, t.view.state()
        self.close_tab(i)
        self.open_file(path, index=i, state=st)

    def _refresh_recent(self):
        rec = self.settings.recent()
        self.recent_menu.clear()
        for i, p in enumerate(rec):
            a = self.recent_menu.addAction("&%d  %s" % ((i + 1) % 10, p))
            a.triggered.connect(lambda _=False, p=p: self.open_file(p))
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
        {"single": self.a_single, "continuous": self.a_cont, "facing": self.a_facing}[v.mode].setChecked(True)
        {"hand": self.a_hand, "select": self.a_select, "zoombox": self.a_zbox}[v.tool].setChecked(True)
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
        if hasattr(top, "toggle_fullscreen"):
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
        t = self.tab()
        if not t:
            return
        ctx, v = t.ctx, t.view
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
            dw, dh = tw * f, th * f
            painter.drawImage(QRectF((aw - dw) / 2, (ah - dh) / 2, dw, dh), img)
            prog.setValue(k + 1)
            QApplication.processEvents()
        painter.end()
        prog.close()
        self.st_msg.setText("Sent %d page%s to the printer." % (len(pages), "" if len(pages) == 1 else "s"))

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
        sections = [
            ("File", [
                ("Ctrl+O", "Open"), ("Ctrl+W", "Close document"),
                ("F5", "Reload from disk"), ("Ctrl+S", "Save"),
                ("Ctrl+Shift+S", "Save As"), ("Ctrl+P", "Print"),
                ("Ctrl+D", "Document properties"),
            ]),
            ("Edit and find", [
                ("Ctrl+Z / Ctrl+Y", "Undo / redo"),
                ("Ctrl+C", "Copy selected text"), ("Ctrl+A", "Select all text"),
                ("Ctrl+F", "Find"), ("F3 / Shift+F3", "Next / previous match"),
                ("Delete", "Delete the selected markup"),
            ]),
            ("Markup tools", [
                ("Ctrl+H", "Highlight selected text"),
                ("Ctrl+U", "Underline selected text"),
                ("Ctrl+Shift+K", "Strikethrough selected text"),
                ("N", "Sticky note"), ("T", "Text box"), ("P", "Pen (freehand)"),
                ("C", "Revision cloud"),
                ("Enter / double-click", "Finish a cloud outline"),
            ]),
            ("Pages", [
                ("Ctrl+Shift+I", "Insert blank page before current"),
                ("Drag a thumbnail", "Move a page to a new position"),
                ("Right-click a thumbnail", "Insert, rotate, duplicate, extract, delete"),
                ("Delete (in Pages panel)", "Delete the selected pages"),
                ("Ctrl+click thumbnails", "Select several pages at once"),
            ]),
            ("Zoom and layout", [
                ("Ctrl + mouse wheel", "Zoom at the mouse"),
                ("Ctrl+= / Ctrl+-", "Zoom in / out"), ("Ctrl+0", "Fit page"),
                ("Ctrl+1", "Actual size"), ("Ctrl+2", "Fit width"),
                ("Ctrl+4 / 5 / 6", "Single / continuous / two-page"),
                ("Ctrl+Shift+= / -", "Rotate the view (does not change the file)"),
                ("V / H / Z", "Select / hand / marquee zoom"),
                ("Middle mouse drag", "Move the page with any tool"),
            ]),
            ("Navigation", [
                ("Left / Right, Home / End", "Previous / next, first / last page"),
                ("Ctrl+Shift+N", "Go to page"),
                ("Alt+Left / Alt+Right", "Back / forward"),
                ("F4", "Pages panel"), ("F11", "Full screen"),
                ("Ctrl+L", "Presentation mode (Esc to leave)"),
                ("Ctrl+Tab", "Next document"),
            ]),
        ]
        parts = []
        for title, rows in sections:
            parts.append("<p style='margin:10px 0 2px 0'><b>%s</b></p>" % title)
            parts.append("<table cellspacing=0 cellpadding=3>" + "".join(
                "<tr><td><b>%s</b></td><td>&nbsp;&nbsp;%s</td></tr>" % r
                for r in rows) + "</table>")
        html = "".join(parts)
        dlg = QDialog(self.window())
        dlg.setWindowTitle("Keyboard Shortcuts")
        dlg.resize(460, 620)
        lay = QVBoxLayout(dlg)
        tb = QTextBrowser()
        tb.setHtml(html)
        lay.addWidget(tb)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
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
