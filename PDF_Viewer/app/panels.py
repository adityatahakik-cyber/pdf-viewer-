"""Side panels: page thumbnails, bookmarks, search results; and the document tab."""
from PySide6.QtCore import Qt, QSize, QPoint, QTimer, QRectF, Signal
from PySide6.QtGui import QPixmap, QPainter, QColor, QIcon, QImage, QAction, QKeySequence
from PySide6.QtWidgets import (QListWidget, QListWidgetItem, QListView, QTreeWidget, QTreeWidgetItem,
                               QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QCheckBox, QProgressBar, QTabWidget, QSplitter, QFrame, QAbstractItemView,
                               QMenu, QToolButton, QMessageBox, QFileDialog)

from .pool import PRIO_SEARCH, PRIO_BACKGROUND
from . import annotations as annots
from .pdfview import PdfView
from . import icons
from . import page_ops

THUMB_W, THUMB_H = 150, 194
THUMB_SIZES = {"small": (104, 134), "medium": (150, 194), "large": (200, 258)}


def set_thumb_size(name):
    """Change the thumbnail size used by every Pages panel."""
    global THUMB_W, THUMB_H
    THUMB_W, THUMB_H = THUMB_SIZES.get(name, THUMB_SIZES["medium"])


def _icon(pm):
    """Same picture when selected (Qt would otherwise tint it blue)."""
    ic = QIcon()
    ic.addPixmap(pm, QIcon.Mode.Normal)
    ic.addPixmap(pm, QIcon.Mode.Selected)
    return ic


class ThumbList(QListWidget):
    def __init__(self, ctx, pool, view):
        super().__init__()
        self.setObjectName("ThumbList")
        self.ctx, self.pool, self.view = ctx, pool, view
        self.cid = pool.register(self)
        self.done = set()
        self._loading = False       # suppress pageChanged navigation during rebuild
        self._reordering = False    # true while handling an internal move
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setFlow(QListView.Flow.TopToBottom)
        self.setWrapping(False)
        self.setMovement(QListView.Movement.Snap)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setUniformItemSizes(True)
        self.setIconSize(QSize(THUMB_W, THUMB_H))
        self.setGridSize(QSize(THUMB_W + 24, THUMB_H + 26))
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.verticalScrollBar().setSingleStep(24)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._context_menu)
        self._placeholders = {}
        self._build_items()
        self.itemClicked.connect(self._on_item_clicked)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._request)
        self.verticalScrollBar().valueChanged.connect(lambda _: self._timer.start())
        view.pageChanged.connect(self.set_current)
        ctx.bus.pagesChanged.connect(self.refresh_after_edit)

    def apply_size(self):
        """Pick up a new thumbnail size from Preferences."""
        self.setIconSize(QSize(THUMB_W, THUMB_H))
        self.setGridSize(QSize(THUMB_W + 24, THUMB_H + 26))
        self._placeholders.clear()
        self._build_items()
        self.set_current(min(self.view.cur_page, self.ctx.count - 1))
        self._timer.start()

    def _on_item_clicked(self, it):
        if not self._reordering and not self._loading:
            self.view.go_to_page(self.row(it))

    def _build_items(self):
        """Populate items from ctx (used at startup and after page edits)."""
        self._loading = True
        self.clear()
        self.done.clear()
        for i in range(self.ctx.count):
            it = QListWidgetItem(self._placeholder(i), str(i + 1))
            it.setTextAlignment(Qt.AlignmentFlag.AlignHCenter)
            it.setSizeHint(QSize(THUMB_W + 20, THUMB_H + 22))
            self.addItem(it)
        self._loading = False

    def _fit(self, pno):
        w, h = self.ctx.sizes[pno]
        k = min(THUMB_W / w, THUMB_H / h)
        return max(8, int(w * k)), max(8, int(h * k)), k

    def _placeholder(self, pno):
        w, h, _ = self._fit(pno)
        key = (w, h)
        if key not in self._placeholders:
            pm = QPixmap(w, h)
            pm.fill(QColor("#FFFFFF"))
            p = QPainter(pm)
            p.setPen(QColor("#9C9C9C"))
            p.drawRect(0, 0, w - 1, h - 1)
            p.end()
            self._placeholders[key] = _icon(pm)
        return self._placeholders[key]

    def set_current(self, pno):
        if 0 <= pno < self.count():
            self.setCurrentRow(pno)
            self.scrollToItem(self.item(pno), QAbstractItemView.ScrollHint.EnsureVisible)

    def showEvent(self, e):
        super().showEvent(e)
        self._timer.start()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._timer.start()

    def _request(self):
        if not self.isVisible() or not self.ctx.count:
            return
        vp = self.viewport()
        first = self.indexAt(QPoint(vp.width() // 2, 4)).row()
        last = self.indexAt(QPoint(vp.width() // 2, vp.height() - 4)).row()
        first = 0 if first < 0 else first
        last = min(self.ctx.count - 1, first + 10) if last < 0 else last
        dpr = self.devicePixelRatioF()
        jobs = []
        for i in list(range(first, last + 1)) + list(range(last + 1, min(self.ctx.count, last + 5))):
            if i in self.done:
                continue
            _, _, k = self._fit(i)
            jobs.append((("th", i), self.ctx.job(kind="page", pno=i, scale=k * dpr, rot=0)))
        self.pool.request(self.cid, PRIO_BACKGROUND, jobs)

    def on_job_result(self, key, res, err):
        if not res:
            return
        i = key[1]
        img = QImage(res["data"], res["w"], res["h"], res["stride"], QImage.Format.Format_RGB888).copy()
        pm = QPixmap.fromImage(img)
        p = QPainter(pm)
        p.setPen(QColor("#7A7A7A"))
        p.drawRect(0, 0, pm.width() - 1, pm.height() - 1)
        p.end()
        pm.setDevicePixelRatio(self.devicePixelRatioF())
        self.done.add(i)
        it = self.item(i)
        if it is not None:
            it.setIcon(_icon(pm))

    def shutdown(self):
        self.pool.unregister(self.cid)

    # ---- drag-reorder ------------------------------------------------------
    def dropEvent(self, e):
        before = [self.row(self.item(i)) for i in range(self.count())]
        # Capture original page indices (from item text, which is 1-based)
        old_pages = [int(self.item(i).text()) - 1 for i in range(self.count())]
        super().dropEvent(e)
        # Compute new order from text labels (unchanged by Qt's reorder)
        new_pages = [int(self.item(i).text()) - 1 for i in range(self.count())]
        if new_pages == old_pages:
            return
        self._reordering = True
        try:
            page_ops.reorder_pages(self.ctx, new_pages)
        finally:
            self._reordering = False
        # pagesChanged fires -> refresh_after_edit rebuilds thumbnails

    # ---- context menu ------------------------------------------------------
    def _context_menu(self, pos):
        it = self.itemAt(pos)
        if it is None:
            return
        pno = self.row(it)
        sel = sorted(set(self.row(i) for i in self.selectedItems() if i))
        if pno not in sel:
            sel = [pno]
            self.setCurrentRow(pno)
        m = QMenu(self)
        m.addAction("Go to Page", lambda: self.view.go_to_page(pno))
        m.addSeparator()
        m.addAction(icons.icon("insert_before"),
                    "Insert Blank Page Before",
                    lambda: self._insert_blank(min(sel) - 1))
        m.addAction(icons.icon("insert_after"),
                    "Insert Blank Page After",
                    lambda: self._insert_blank(max(sel)))
        m.addAction(icons.icon("duplicate_page"),
                    "Duplicate Page",
                    lambda: self._duplicate(pno))
        m.addSeparator()
        m.addAction(icons.icon("rotate_cw_page"),
                    "Rotate Clockwise",
                    lambda: self._rotate(sel, 90))
        m.addAction(icons.icon("rotate_ccw_page"),
                    "Rotate Counter-Clockwise",
                    lambda: self._rotate(sel, -90))
        m.addSeparator()
        m.addAction(icons.icon("extract"),
                    "Extract Page%s to PDF..." % ("s" if len(sel) > 1 else ""),
                    lambda: self._extract(sel))
        del_act = m.addAction(icons.icon("delete_page"),
                              "Delete Page%s" % ("s" if len(sel) > 1 else ""))
        del_act.triggered.connect(lambda: self._delete(sel))
        del_act.setShortcut(QKeySequence(Qt.Key.Key_Delete))
        m.exec(self.viewport().mapToGlobal(pos))

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Delete:
            sel = sorted(set(self.row(i) for i in self.selectedItems() if i))
            if sel:
                self._delete(sel)
                return
        super().keyPressEvent(e)

    # ---- operation actions -------------------------------------------------
    def _insert_blank(self, after):
        page_ops.insert_blank(self.ctx, after)

    def _duplicate(self, pno):
        page_ops.duplicate_page(self.ctx, pno)

    def _rotate(self, pages, delta):
        page_ops.rotate_pages(self.ctx, pages, delta)

    def _delete(self, pages):
        if not pages:
            return
        if len(pages) >= self.ctx.count:
            QMessageBox.warning(self, "Delete Pages",
                                "You can't delete every page.")
            return
        ret = QMessageBox.question(self, "Delete Pages",
                                   "Delete %d page%s from the document?\n\n"
                                   "You can undo this with Ctrl+Z, or close "
                                   "without saving to discard the change."
                                   % (len(pages), "s" if len(pages) > 1 else ""),
                                   QMessageBox.StandardButton.Yes
                                   | QMessageBox.StandardButton.No)
        if ret != QMessageBox.StandardButton.Yes:
            return
        page_ops.delete_pages(self.ctx, pages)

    def _extract(self, pages):
        if not pages:
            return
        default = "%s_pages.pdf" % (self.ctx.name.rsplit(".", 1)[0])
        path, _ = QFileDialog.getSaveFileName(self, "Extract Pages",
                                              default, "PDF files (*.pdf)")
        if not path:
            return
        self.ctx.sync_markup()
        n = page_ops.extract_pages_to(self.ctx, pages, path)
        if n:
            QMessageBox.information(self, "Extract Pages",
                                    "Extracted %d page%s to\n%s" %
                                    (n, "s" if n > 1 else "", path))

    # ---- post-change refresh ----------------------------------------------
    def refresh_after_edit(self):
        """Rebuild items from the mutated document."""
        self._build_items()
        self.set_current(min(self.view.cur_page, self.ctx.count - 1))
        self._timer.start()


class OutlineTree(QTreeWidget):
    def __init__(self, ctx, view):
        super().__init__()
        self.ctx, self.view = ctx, view
        self.setHeaderHidden(True)
        self.setIndentation(14)
        try:
            toc = ctx.doc.get_toc(simple=False)
        except Exception:
            toc = []
        stack = [(0, self.invisibleRootItem())]
        for entry in toc:
            lvl, title, page = entry[0], entry[1], entry[2]
            dest = entry[3] if len(entry) > 3 and isinstance(entry[3], dict) else {}
            while stack and stack[-1][0] >= lvl:
                stack.pop()
            parent = stack[-1][1] if stack else self.invisibleRootItem()
            it = QTreeWidgetItem(parent, [title.strip() or "(untitled)"])
            it.setToolTip(0, "%s  (page %d)" % (title, page) if page > 0 else title)
            it.setData(0, Qt.ItemDataRole.UserRole, (page - 1, dest.get("to")))
            stack.append((lvl, it))
        self.expandToDepth(0)
        self.itemClicked.connect(self._go)
        self.itemActivated.connect(self._go)
        self.empty = not toc

    def _go(self, it, col=0):
        pno, to = it.data(0, Qt.ItemDataRole.UserRole)
        if pno is None or pno < 0:
            return
        frac = self.ctx.dest_fraction(pno, to) if to is not None else 0.0
        self.view.go_to_page(pno, frac)


class CommentsPanel(QFrame):
    def __init__(self, ctx, view):
        super().__init__()
        self.ctx, self.view = ctx, view
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 6, 4, 6)
        lay.setSpacing(0)
        head = QLabel("Comments (0)")
        head.setStyleSheet("color:#215DC6; font-weight:bold; padding:4px;")
        self.head = head
        lay.addWidget(head)
        self.list = QListWidget()
        self.list.setObjectName("CommentsList")
        self.list.itemClicked.connect(self._pick)
        self.list.itemDoubleClicked.connect(self._edit)
        lay.addWidget(self.list, 1)
        view.annotationsChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        self.list.clear()
        anns = self.ctx.annotations
        self.head.setText("Comments (%d)" % len(anns))
        for a in anns:
            it = QListWidgetItem("p. %d  %s" % (a["page"] + 1, annots.label(a)))
            it.setData(Qt.ItemDataRole.UserRole, a)
            self.list.addItem(it)

    def _pick(self, item):
        a = item.data(Qt.ItemDataRole.UserRole)
        if a is None: return
        self.view.select_annot(a)

    def _edit(self, item):
        a = item.data(Qt.ItemDataRole.UserRole)
        if a is None: return
        self.view.select_annot(a)
        if a["kind"] not in (annots.TOOL_STAMP, annots.TOOL_SIGNATURE):
            self.view.prompt_text_for_selected()


class UserBookmarks(QWidget):
    """The reader's own bookmarks, separate from the ones inside the PDF.

    They are kept in the settings file, not written into the document, so
    bookmarking a page never marks the file as changed.
    """

    def __init__(self, ctx, view):
        super().__init__()
        self.ctx, self.view = ctx, view
        self.items = []
        if ctx.settings is not None:
            self.items = [b for b in ctx.settings.bookmarks(ctx.path)
                          if isinstance(b, dict) and "page" in b]
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        head = QHBoxLayout()
        cap = QLabel("My bookmarks")
        cap.setStyleSheet("color:#0046D5; font-weight:bold; padding:2px;")
        head.addWidget(cap, 1)
        add = QToolButton()
        add.setText("Add")
        add.setToolTip("Bookmark the page you are on")
        add.clicked.connect(lambda: self.add_current())
        head.addWidget(add)
        lay.addLayout(head)
        self.list = QListWidget()
        self.list.setObjectName("SearchResults")
        self.list.itemClicked.connect(self._go)
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._menu)
        lay.addWidget(self.list)
        self.hint = QLabel("None yet. Press Add to bookmark the page you are on.")
        self.hint.setWordWrap(True)
        self.hint.setStyleSheet("color:#5A5A5A; padding:2px 4px;")
        lay.addWidget(self.hint)
        self._refill()

    def count(self):
        return len(self.items)

    def _refill(self):
        self.items.sort(key=lambda b: (b.get("page", 0), b.get("title", "")))
        self.list.clear()
        for b in self.items:
            it = QListWidgetItem("%s   (p. %d)" % (b.get("title", "Bookmark"),
                                                   b.get("page", 0) + 1))
            self.list.addItem(it)
        n = len(self.items)
        self.list.setVisible(n > 0)
        self.list.setFixedHeight(min(170, 21 * n + 6))
        self.hint.setVisible(n == 0)

    def _store(self):
        if self.ctx.settings is not None:
            self.ctx.settings.set_bookmarks(self.ctx.path, self.items)
            self.ctx.settings.save()

    def add_current(self, title=None):
        pno = self.view.cur_page
        if title is None:
            from PySide6.QtWidgets import QInputDialog
            title, ok = QInputDialog.getText(self, "Add Bookmark", "Name:",
                                             text="Page %d" % (pno + 1))
            if not ok:
                return False
        title = (title or "").strip() or "Page %d" % (pno + 1)
        self.items.append({"title": title, "page": pno})
        self._refill()
        self._store()
        return True

    def _go(self, it):
        row = self.list.row(it)
        if 0 <= row < len(self.items):
            self.view.go_to_page(min(self.items[row]["page"], self.ctx.count - 1))

    def _menu(self, pos):
        it = self.list.itemAt(pos)
        if it is None:
            return
        row = self.list.row(it)
        m = QMenu(self)
        m.addAction("Rename...", lambda: self.rename(row))
        m.addAction("Delete", lambda: self.remove(row))
        m.exec(self.list.viewport().mapToGlobal(pos))

    def rename(self, row, title=None):
        if not (0 <= row < len(self.items)):
            return
        if title is None:
            from PySide6.QtWidgets import QInputDialog
            title, ok = QInputDialog.getText(self, "Rename Bookmark", "Name:",
                                             text=self.items[row].get("title", ""))
            if not ok:
                return
        if title.strip():
            self.items[row]["title"] = title.strip()
            self._refill()
            self._store()

    def remove(self, row):
        if 0 <= row < len(self.items):
            del self.items[row]
            self._refill()
            self._store()


class Sidebar(QFrame):
    def __init__(self, ctx, pool, view):
        super().__init__()
        self.setObjectName("TaskPane")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 4, 6)
        self.tabs = QTabWidget()
        self.thumbs = ThumbList(ctx, pool, view)
        self.outline = OutlineTree(ctx, view)
        self.comments = CommentsPanel(ctx, view)
        self.tabs.addTab(self.thumbs, "Pages")
        self.marks = UserBookmarks(ctx, view)
        box = QWidget()
        bl = QVBoxLayout(box)
        bl.setContentsMargins(4, 4, 4, 4)
        bl.setSpacing(4)
        bl.addWidget(self.marks)
        cap = QLabel("In this document")
        cap.setStyleSheet("color:#0046D5; font-weight:bold; padding:2px;")
        bl.addWidget(cap)
        if self.outline.empty:
            msg = QLabel("This document has no bookmarks of its own.")
            msg.setWordWrap(True)
            msg.setStyleSheet("color:#5A5A5A; padding:2px 4px;")
            bl.addWidget(msg)
            bl.addStretch(1)
        else:
            bl.addWidget(self.outline, 1)
        self.tabs.addTab(box, "Bookmarks")
        self.tabs.addTab(self.comments, "Comments")
        start = ctx.settings.get("sidebar_start", "auto") if ctx.settings is not None else "auto"
        if start == "auto" and (not self.outline.empty or self.marks.count()):
            self.tabs.setCurrentIndex(1)
        lay.addWidget(self.tabs)

    def show_bookmarks(self):
        self.tabs.setCurrentIndex(1)


class SearchPanel(QFrame):
    closed = Signal()

    def __init__(self, ctx, pool, view):
        super().__init__()
        self.setObjectName("TaskPane")
        self.ctx, self.pool, self.view = ctx, pool, view
        self.cid = pool.register(self)
        self.sid = 0
        self.flat = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 6, 6, 6)
        lay.setSpacing(0)
        head = QHBoxLayout()
        title = QLabel("Search")
        title.setObjectName("TaskHeader")
        head.addWidget(title, 1)
        shut = QToolButton()
        shut.setObjectName("TaskClose")
        shut.setText("\u2715")
        shut.setToolTip("Close the search panel")
        shut.setCursor(Qt.CursorShape.ArrowCursor)
        shut.setFixedSize(19, 19)
        shut.clicked.connect(self.closed.emit)
        head.addWidget(shut, 0, Qt.AlignmentFlag.AlignVCenter)
        lay.addLayout(head)
        body = QFrame()
        body.setObjectName("TaskBody")
        bl = QVBoxLayout(body)
        bl.setContentsMargins(8, 8, 8, 8)
        bl.setSpacing(6)
        bl.addWidget(QLabel("Find this text:"))
        row = QHBoxLayout()
        self.edit = QLineEdit()
        self.edit.returnPressed.connect(self.start)
        self.btn = QPushButton("Search")
        self.btn.clicked.connect(self.start)
        row.addWidget(self.edit, 1)
        row.addWidget(self.btn)
        bl.addLayout(row)
        self.case = QCheckBox("Match case")
        self.whole = QCheckBox("Whole words only")
        bl.addWidget(self.case)
        bl.addWidget(self.whole)
        self.status = QLabel("")
        bl.addWidget(self.status)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.hide()
        bl.addWidget(self.progress)
        nav = QHBoxLayout()
        self.prev_btn = QPushButton("Previous")
        self.next_btn = QPushButton("Next")
        self.prev_btn.clicked.connect(lambda: self.step(-1))
        self.next_btn.clicked.connect(lambda: self.step(1))
        nav.addWidget(self.prev_btn)
        nav.addWidget(self.next_btn)
        bl.addLayout(nav)
        lay.addWidget(body)
        lay.addSpacing(6)
        self.results = QListWidget()
        self.results.setObjectName("SearchResults")
        self.results.setUniformItemSizes(True)
        self.results.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.results.currentRowChanged.connect(self._pick)
        self.results.setMouseTracking(True)
        self.results.itemEntered.connect(lambda it: it.setToolTip(it.text()))
        lay.addWidget(self.results, 1)

    def start(self, term=None):
        if isinstance(term, str):
            self.edit.setText(term)
        term = self.edit.text().strip()
        if not term:
            return
        self.sid += 1
        self.flat, self.ready, self.next_chunk = [], {}, 0
        self.results.clear()
        self.view.hit_index = -1
        self.view.set_hits([])
        n = self.ctx.count
        size = 10 if n < 200 else 25
        chunks = [list(range(i, min(n, i + size))) for i in range(0, n, size)]
        self.nchunks = len(chunks)
        self.progress.setRange(0, max(1, self.nchunks))
        self.progress.setValue(0)
        self.progress.show()
        self.status.setText("Searching...")
        jobs = [(("s", self.sid, ci), self.ctx.job(kind="search", pages=pages, term=term,
                                                  case=self.case.isChecked(), whole=self.whole.isChecked()))
                for ci, pages in enumerate(chunks)]
        self.pool.request(self.cid, PRIO_SEARCH, jobs)
        self.term = term

    def on_job_result(self, key, res, err):
        if key[1] != self.sid:
            return
        self.ready[key[2]] = res["results"] if res else []
        new, labels = [], []
        while self.next_chunk in self.ready:
            for pno, hits in self.ready.pop(self.next_chunk):
                for rect, snippet in hits:
                    new.append((pno, rect))
                    labels.append("p. %d   %s" % (pno + 1, snippet or self.term))
            self.next_chunk += 1
        self.progress.setValue(self.next_chunk)
        if new:
            self.flat.extend(new)
            self.results.setUpdatesEnabled(False)
            self.results.addItems(labels)
            self.results.setUpdatesEnabled(True)
            self.view.add_hits(new)
            if self.view.hit_index < 0:
                self.results.setCurrentRow(0)
        n = len(self.flat)
        if self.next_chunk >= self.nchunks:
            self.progress.hide()
            self.status.setText("%d match%s found." % (n, "" if n == 1 else "es") if n
                                else "No matches for \u201c%s\u201d." % self.term)
        else:
            self.status.setText("Searching... %d found" % n)

    def _pick(self, row):
        if 0 <= row < len(self.flat):
            self.view.goto_hit(row)

    def step(self, d):
        if not self.flat:
            if self.edit.text().strip():
                self.start()
            return
        row = (self.results.currentRow() + d) % len(self.flat)
        self.results.setCurrentRow(row)

    def shutdown(self):
        self.pool.unregister(self.cid)


class DocTab(QWidget):
    def __init__(self, ctx, pool):
        super().__init__()
        self.ctx, self.pool = ctx, pool
        pool.register_doc(ctx.doc_id, ctx.doc)
        self.view = PdfView(ctx, pool)
        self.sidebar = Sidebar(ctx, pool, self.view)
        self.search = SearchPanel(ctx, pool, self.view)
        self.search.closed.connect(self.hide_search)
        self.split = QSplitter(Qt.Orientation.Horizontal)
        self.split.setChildrenCollapsible(False)
        self.split.addWidget(self.sidebar)
        self.split.addWidget(self.view)
        self.split.addWidget(self.search)
        self.split.setStretchFactor(1, 1)
        self.split.setSizes([THUMB_W + 106, 900, 250])
        self.search.hide()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.split)

    def set_sidebar(self, on):
        self.sidebar.setVisible(on)

    def show_search(self, term=None):
        self.search.show()
        if term:
            if term == getattr(self.search, "term", None) and self.search.flat:
                self.search.step(1)
            else:
                self.search.start(term)
        else:
            self.search.edit.setFocus()
            self.search.edit.selectAll()

    def hide_search(self):
        self.search.hide()

    def toggle_search(self, term=None):
        """Show the search panel, or hide it if it is already open.

        Returns True when the panel ends up visible.
        """
        if self.search.isVisible() and not term:
            self.hide_search()
            self.view.setFocus()
            return False
        self.show_search(term)
        return True
        self.view.set_hits([])
        self.view.setFocus()

    def shutdown(self):
        self.view.shutdown()
        self.sidebar.thumbs.shutdown()
        self.search.shutdown()
        self.pool.close_doc(self.ctx.doc_id)
        self.ctx.close()
