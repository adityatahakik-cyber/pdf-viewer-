import os
"""The page area: layout, zoom, tiled rendering, text selection, links, search hits."""
import math
import bisect
from collections import OrderedDict

from PySide6.QtCore import Qt, Signal, QRectF, QPointF, QRect, QPoint, QSize, QTimer, QUrl
from PySide6.QtGui import (QPainter, QColor, QPixmap, QImage, QPen, QDesktopServices,
                           QGuiApplication, QPainterPath, QPolygonF, QFont, QBrush)
from PySide6.QtWidgets import QAbstractScrollArea, QFrame, QRubberBand, QToolTip, QMenu

from .pool import PRIO_VISIBLE, PRIO_BACKGROUND
from . import annotations as annots
from .annotations import (TOOL_SELECT, TOOL_HAND, TOOL_ZOOMBOX, TOOL_HIGHLIGHT,
    TOOL_UNDERLINE, TOOL_STRIKEOUT, TOOL_NOTE, TOOL_TYPEWRITER, TOOL_PEN,
    TOOL_LINE, TOOL_ARROW, TOOL_RECT, TOOL_ELLIPSE, TOOL_CLOUD, TOOL_STAMP,
    TOOL_SIGNATURE, TOOL_DATE, TOOL_BALLOON, next_balloon_label, balloon_prefix_in_use,
    DEFAULT_BALLOON_SHAPE, DEFAULT_BALLOON_SIZE, DEFAULT_BALLOON_COLOR,
    TEXT_TOOLS, CLICK_TOOLS, DRAG_TOOLS, STROKE_TOOLS, COLORS, STAMPS,
    STAMP_COLORS, HIGHLIGHT_OPACITY, AddAnnotation, DeleteAnnotation, GeometryChange, make)

TILE = 512
PREVIEW_PX = 640
TILE_MEMORY = 384 * 1024 * 1024
ZOOM_STEPS = [0.0833, 0.125, 0.25, 0.3333, 0.5, 0.6667, 0.75, 1.0, 1.25, 1.5, 2.0, 3.0,
              4.0, 6.0, 8.0, 12.0, 16.0, 24.0, 32.0, 64.0]
ZMIN, ZMAX = 0.05, 64.0
SEL_FILL = QColor(49, 106, 197, 95)
HIT_FILL = QColor(255, 214, 0, 110)
HIT_CUR = QColor(255, 140, 0, 150)


def balloon_polygon(rect, shape):
    """The outline of a balloon, as points in the given rectangle.

    One definition used by the on-screen painter, the hover preview and the
    PDF export, so the three can never drift apart.
    """
    x0, y0, x1, y1 = rect
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    rx, ry = (x1 - x0) / 2.0, (y1 - y0) / 2.0
    if shape == "square":
        return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    if shape == "triangle":
        # Equilateral-looking, sitting on its base, with the label centred in
        # the lower half where there is room for it.
        return [(cx, y0), (x1, y1), (x0, y1)]
    return None          # circle: drawn as an ellipse, not a polygon


# How much of each shape's bounding box the label may actually use. A
# triangle holds far less text than a square of the same size, and a label
# that overflows its balloon is worse than a slightly small one.
BALLOON_INSET = {
    "circle":   (0.70, 0.62, 0.50),    # width frac, height frac, centre y
    "square":   (0.86, 0.80, 0.50),
    "triangle": (0.52, 0.42, 0.66),    # usable area sits low in the triangle
}


def balloon_text_rect(rect, shape):
    """The box a label may occupy inside the shape, not the bounding box."""
    x0, y0, x1, y1 = rect
    w, h = x1 - x0, y1 - y0
    fw, fh, cy = BALLOON_INSET.get(shape, BALLOON_INSET["circle"])
    bw, bh = w * fw, h * fh
    cx = x0 + w / 2.0
    cyy = y0 + h * cy
    return (cx - bw / 2.0, cyy - bh / 2.0, cx + bw / 2.0, cyy + bh / 2.0)


def balloon_width_for(label, size, shape):
    """How wide the balloon needs to be to hold this label.

    A one-character balloon stays round; longer labels widen it rather than
    shrinking the text to nothing.
    """
    n = max(1, len(str(label)))
    if n <= 1:
        return size
    fw = BALLOON_INSET.get(shape, BALLOON_INSET["circle"])[0]
    # roughly 0.62 em per character in a bold face
    needed = n * size * 0.46 / fw
    return max(size, min(size * 3.2, needed))


def to_disp(x, y, w, h, rot):
    if rot == 90:
        return h - y, x
    if rot == 180:
        return w - x, h - y
    if rot == 270:
        return y, w - x
    return x, y


def from_disp(dx, dy, w, h, rot):
    if rot == 90:
        return dy, h - dx
    if rot == 180:
        return w - dx, h - dy
    if rot == 270:
        return w - dy, dx
    return dx, dy


class PdfView(QAbstractScrollArea):
    pageChanged = Signal(int)
    zoomChanged = Signal(float)
    cursorInfo = Signal(object)
    selectionChanged = Signal(bool)
    toolChanged = Signal(str)
    navChanged = Signal()
    exitRequested = Signal()
    annotationsChanged = Signal()
    snapshotTaken = Signal(object)
    escapePressed = Signal()

    def __init__(self, ctx, pool, presentation=False, parent=None):
        super().__init__(parent)
        self.ctx, self.pool, self.presentation = ctx, pool, presentation
        self.cid = pool.register(self)
        self.zoom = 1.0
        self.fit_mode = "page"
        self.mode = "single" if presentation else "continuous"
        self.rot = 0
        self.balloon_shape = DEFAULT_BALLOON_SHAPE
        self.balloon_next = ""          # typed by the user; blank = automatic
        self.text_size = 11.0           # points, for new text boxes
        self.balloon_size = DEFAULT_BALLOON_SIZE
        self.balloon_color = DEFAULT_BALLOON_COLOR
        self.cur_page = 0
        self.tool = "select"
        self.margin = 0 if presentation else 12
        self.gap = 0 if presentation else 12
        self.bg = QColor("#000000" if presentation else "#808080")
        self.tiles = OrderedDict()
        self.tile_mem = 0
        self.previews = OrderedDict()
        self.sel_anchor = None
        self.sel_end = None
        self.hits = []
        self.hits_by_page = {}
        self.hit_index = -1
        self.history = [(0, 0.0)]
        self.hist_pos = 0
        self.rects, self.rows, self.row_bottoms = [], [], []
        self.content_w = self.content_h = 0
        self.pending_state = None
        self.context_actions = []
        self._sent = {}
        # markup tool state
        self.annot_color = "red"
        self.annot_width = annots.DEFAULT_LINE_WIDTH
        self.annot_stamp = "APPROVED"
        self.selected_annot = None
        self._active_stroke = None   # for pen
        self._active_shape = None    # current drag preview
        self._cloud_points = []
        self._drag = None
        self._rubber = None
        self._last_mouse = None
        # form fields
        self.show_forms = True
        self._widget_cache = {}
        # snapshot
        self._snap_flash = None
        # reading comfort
        self.reading_mode = "normal"      # normal | night | sepia
        self.cover_offset = False         # two-page view with page 1 alone
        self._bg_normal = QColor(self.bg)
        # signatures
        self.sig_path = None
        self.sig_width = 160.0            # points
        self.date_format = "%d-%m-%Y"
        self._sig_cache = {}
        self.setFrameShape(QFrame.Shape.NoFrame if presentation else QFrame.Shape.StyledPanel)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff if presentation
                                        else Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff if presentation
                                          else Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.viewport().setMouseTracking(True)
        self.viewport().setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._autoscroll = QTimer(self)
        self._autoscroll.setInterval(30)
        self._autoscroll.timeout.connect(self._do_autoscroll)
        self._relayout()
        self._apply_cursor()
        self.ctx.bus.pagesChanged.connect(self._on_pages_changed)

    def _on_pages_changed(self):
        """ctx was mutated (pages deleted / inserted / reordered / rotated)."""
        if self.cur_page >= self.ctx.count:
            self.cur_page = max(0, self.ctx.count - 1)
        self.tiles.clear()
        self.tile_mem = 0
        self.previews.clear()
        self.hits = []
        self.hits_by_page = {}
        self.hit_index = -1
        self._sent = {}
        self._widget_cache.clear()
        self._relayout()
        self._update_current()
        self.annotationsChanged.emit()

    # ======================================================================
    # geometry
    # ======================================================================
    def _ppp(self):
        return self.logicalDpiX() / 72.0

    def _scale(self):
        return self.zoom * self._ppp()

    def _disp_size(self, pno):
        w, h = self.ctx.sizes[pno]
        return (h, w) if self.rot % 180 else (w, h)

    def _rows_pages(self):
        n = self.ctx.count
        if n == 0:
            return []
        if self.mode == "single":
            return [[self.cur_page]]
        if self.mode == "facing":
            if self.cover_offset:
                return [[0]] + [list(range(i, min(i + 2, n))) for i in range(1, n, 2)]
            return [list(range(i, min(i + 2, n))) for i in range(0, n, 2)]
        return [[i] for i in range(n)]

    def _spread(self, pno):
        """The pages shown side by side with pno in two-page view."""
        n = self.ctx.count
        if self.cover_offset:
            if pno == 0:
                return [0]
            first = pno - ((pno - 1) % 2)
        else:
            first = pno - pno % 2
        return [q for q in (first, first + 1) if q < n]

    def _relayout(self):
        s = self._scale()
        rows = self._rows_pages()
        self.rects = [None] * self.ctx.count
        self.rows, self.row_bottoms = [], []
        dims = [[tuple(v * s for v in self._disp_size(p)) for p in row] for row in rows]
        widths = [sum(w for w, _ in d) + self.gap * (len(d) - 1) for d in dims]
        maxw = max(widths) if widths else 0
        y = self.margin
        for row, d, rw in zip(rows, dims, widths):
            rh = max(h for _, h in d)
            x = self.margin + (maxw - rw) / 2
            for p, (w, h) in zip(row, d):
                self.rects[p] = QRectF(round(x), round(y + (rh - h) / 2), w, h)
                x += w + self.gap
            self.rows.append((y, y + rh, row))
            self.row_bottoms.append(y + rh)
            y += rh + self.gap
        self.content_w = maxw + 2 * self.margin
        self.content_h = (y - self.gap + self.margin) if rows else 0
        self._update_scrollbars()
        self.viewport().update()

    def _update_scrollbars(self):
        vw, vh = self.viewport().width(), self.viewport().height()
        hb, vb = self.horizontalScrollBar(), self.verticalScrollBar()
        hb.setRange(0, max(0, int(self.content_w - vw + 0.5)))
        hb.setPageStep(max(1, vw))
        hb.setSingleStep(40)
        vb.setRange(0, max(0, int(self.content_h - vh + 0.5)))
        vb.setPageStep(max(1, vh))
        vb.setSingleStep(48)

    def _offset(self):
        vw, vh = self.viewport().width(), self.viewport().height()
        ox = (vw - self.content_w) / 2 if self.content_w <= vw else -self.horizontalScrollBar().value()
        oy = (vh - self.content_h) / 2 if self.content_h <= vh else -self.verticalScrollBar().value()
        return round(ox), round(oy)

    def _visible_pages(self, margin=0):
        if not self.rows:
            return []
        _, oy = self._offset()
        top, bottom = -oy - margin, -oy + self.viewport().height() + margin
        out = []
        i = bisect.bisect_left(self.row_bottoms, top)
        while i < len(self.rows) and self.rows[i][0] <= bottom:
            out.extend(self.rows[i][2])
            i += 1
        return out

    def _page_rect_vp(self, pno):
        r = self.rects[pno]
        if r is None:
            return None
        ox, oy = self._offset()
        return r.translated(ox, oy)

    def page_to_vp(self, pno, rect, pr=None):
        """Page-space rect tuple -> viewport QRectF."""
        pr = pr or self._page_rect_vp(pno)
        if pr is None:
            return None
        w, h = self.ctx.sizes[pno]
        dw, _ = self._disp_size(pno)
        k = pr.width() / dw
        x0, y0 = to_disp(rect[0], rect[1], w, h, self.rot)
        x1, y1 = to_disp(rect[2], rect[3], w, h, self.rot)
        return QRectF(pr.x() + min(x0, x1) * k, pr.y() + min(y0, y1) * k,
                      abs(x1 - x0) * k, abs(y1 - y0) * k)

    def vp_to_page(self, pos, nearest=False):
        """Viewport point -> (pno, x, y) in page space."""
        cand = self._visible_pages()
        best, bd = None, None
        for pno in cand:
            pr = self._page_rect_vp(pno)
            if pr.contains(pos):
                best = pno
                break
            if nearest:
                dx = max(pr.left() - pos.x(), 0, pos.x() - pr.right())
                dy = max(pr.top() - pos.y(), 0, pos.y() - pr.bottom())
                d = dx * dx + dy * dy
                if bd is None or d < bd:
                    best, bd = pno, d
        if best is None:
            return None
        pr = self._page_rect_vp(best)
        dw, _ = self._disp_size(best)
        k = pr.width() / dw
        dx = min(max(pos.x() - pr.x(), 0), pr.width()) / k
        dy = min(max(pos.y() - pr.y(), 0), pr.height()) / k
        w, h = self.ctx.sizes[best]
        x, y = from_disp(dx, dy, w, h, self.rot)
        return best, x, y

    # ======================================================================
    # zoom / navigation
    # ======================================================================
    def _anchor_at(self, vp):
        if not self.rows:
            return None
        ox, oy = self._offset()
        cx, cy = vp.x() - ox, vp.y() - oy
        i = min(bisect.bisect_left(self.row_bottoms, cy), len(self.rows) - 1)
        row = self.rows[i][2]
        pno = min(row, key=lambda p: abs(self.rects[p].center().x() - cx))
        r = self.rects[pno]
        return pno, (cx - r.x()) / r.width(), (cy - r.y()) / r.height()

    def _restore_anchor(self, a, vp):
        if a is None or self.rects[a[0]] is None:
            return
        r = self.rects[a[0]]
        self.horizontalScrollBar().setValue(round(r.x() + a[1] * r.width() - vp.x()))
        self.verticalScrollBar().setValue(round(r.y() + a[2] * r.height() - vp.y()))

    def _fit_zoom(self, kind):
        vw = self.viewport().width() - 2 * self.margin
        vh = self.viewport().height() - 2 * self.margin
        row = [self.cur_page]
        if self.mode == "facing":
            row = self._spread(self.cur_page)
            if len(row) == 1 and self.ctx.count >= 2:
                # A page on its own (the cover, or an odd last page) must not
                # set the zoom, or the full spreads next to it would not fit.
                full = self._spread(1 if self.cover_offset else 0)
                if len(full) == 2:
                    row = full
        wpt = sum(self._disp_size(p)[0] for p in row)
        hpt = max(self._disp_size(p)[1] for p in row)
        ppp = self._ppp()
        zw = (vw - self.gap * (len(row) - 1)) / max(1e-6, wpt * ppp)
        if kind == "width":
            return max(ZMIN, min(ZMAX, zw))
        return max(ZMIN, min(ZMAX, min(zw, vh / max(1e-6, hpt * ppp))))

    def set_zoom(self, z, anchor=None, target=None, fit=None):
        if not self.ctx.count:
            return
        z = max(ZMIN, min(ZMAX, z))
        vp = QPointF(self.viewport().width() / 2, self.viewport().height() / 2)
        anchor = anchor or vp
        a = self._anchor_at(anchor)
        self.fit_mode = fit
        self.zoom = z
        self._relayout()
        self._restore_anchor(a, target or anchor)
        self.zoomChanged.emit(self.zoom)
        self._update_current()

    def zoom_in(self, anchor=None):
        nxt = next((s for s in ZOOM_STEPS if s > self.zoom * 1.001), ZMAX)
        self.set_zoom(nxt, anchor)

    def zoom_out(self, anchor=None):
        prv = next((s for s in reversed(ZOOM_STEPS) if s < self.zoom * 0.999), ZMIN)
        self.set_zoom(prv, anchor)

    def fit(self, kind):
        if not self.ctx.count:
            return
        pno = self.cur_page
        self.set_zoom(self._fit_zoom(kind), fit=kind)
        if kind == "page":
            self.go_to_page(pno, record=False)

    def actual_size(self):
        self.set_zoom(1.0)

    def set_mode(self, mode):
        if mode == self.mode:
            return
        pno = self.cur_page
        self.mode = mode
        if self.fit_mode:
            self.zoom = self._fit_zoom(self.fit_mode)
        self._relayout()
        self.go_to_page(pno, record=False)
        self.zoomChanged.emit(self.zoom)

    def rotate(self, delta):
        pno, frac = self._position()
        self.rot = (self.rot + delta) % 360
        if self.fit_mode:
            self.zoom = self._fit_zoom(self.fit_mode)
        self._relayout()
        self.go_to_page(pno, frac, record=False)
        self.zoomChanged.emit(self.zoom)

    def _position(self):
        r = self.rects[self.cur_page] if self.rects else None
        if r is None:
            return self.cur_page, 0.0
        _, oy = self._offset()
        return self.cur_page, max(0.0, (-oy - r.y() + self.margin) / r.height())

    def go_to_page(self, pno, frac=0.0, record=True):
        if not self.ctx.count:
            return
        pno = max(0, min(self.ctx.count - 1, pno))
        if record:
            self.history[self.hist_pos] = self._position()
            del self.history[self.hist_pos + 1:]
            self.history.append((pno, frac))
            self.history = self.history[-100:]
            self.hist_pos = len(self.history) - 1
            self.navChanged.emit()
        if self.mode == "single":
            self.cur_page = pno
            if self.fit_mode:
                self.zoom = self._fit_zoom(self.fit_mode)
            self._relayout()
            self.zoomChanged.emit(self.zoom)
        r = self.rects[pno]
        self.verticalScrollBar().setValue(round(r.y() + frac * r.height() - self.margin))
        vw = self.viewport().width()
        if r.width() + 2 * self.margin <= vw:
            self.horizontalScrollBar().setValue(round(r.center().x() - vw / 2))
        if self.cur_page != pno:
            self.cur_page = pno
        self._center_row(pno)
        self.pageChanged.emit(pno)
        self.viewport().update()

    def _center_row(self, pno):
        """Centre this page's row sideways when a wider page elsewhere in the
        document (an A3 sheet among A4s, say) makes the view scroll."""
        vw = self.viewport().width()
        if self.content_w <= vw or not (0 <= pno < len(self.rects)):
            return
        pages = next((row for _, _, row in self.rows if pno in row), [pno])
        rs = [self.rects[q] for q in pages if self.rects[q] is not None]
        if not rs:
            return
        x0 = min(r.left() for r in rs)
        x1 = max(r.right() for r in rs)
        if x1 - x0 <= vw:
            self.horizontalScrollBar().setValue(int((x0 + x1) / 2 - vw / 2))

    def step_page(self, d):
        if self.mode == "facing":
            row = self._spread(self.cur_page)
            target = (row[-1] + 1) if d > 0 else (row[0] - 1)
            target = max(0, min(self.ctx.count - 1, target))
            self.go_to_page(self._spread(target)[0], record=False)
            return
        self.go_to_page(self.cur_page + d, record=False)

    def can_back(self):
        return self.hist_pos > 0

    def can_forward(self):
        return self.hist_pos < len(self.history) - 1

    def back(self):
        if self.can_back():
            self.history[self.hist_pos] = self._position()
            self.hist_pos -= 1
            self.go_to_page(*self.history[self.hist_pos], record=False)
            self.navChanged.emit()

    def forward(self):
        if self.can_forward():
            self.history[self.hist_pos] = self._position()
            self.hist_pos += 1
            self.go_to_page(*self.history[self.hist_pos], record=False)
            self.navChanged.emit()

    def _update_current(self):
        if not self.rows:
            return
        if self.mode == "single":
            p = self.cur_page
        else:
            _, oy = self._offset()
            vb = self.verticalScrollBar()
            if vb.maximum() > 0 and vb.value() >= vb.maximum():
                y = -oy + self.viewport().height() - 1
            else:
                y = -oy + self.viewport().height() * 0.35
            i = min(bisect.bisect_left(self.row_bottoms, y), len(self.rows) - 1)
            p = self.rows[i][2][0]
        if p != self.cur_page:
            self.cur_page = p
            self.pageChanged.emit(p)

    # ---- view state (remembered per file) --------------------------------
    def state(self):
        pno, frac = self._position()
        return {"page": pno, "frac": round(frac, 4), "zoom": self.zoom, "fit": self.fit_mode,
                "mode": self.mode, "rot": self.rot}

    def apply_state(self, st):
        if not self.ctx.count:
            return
        self.mode = st.get("mode", self.mode)
        self.rot = st.get("rot", 0) % 360
        self.cur_page = max(0, min(self.ctx.count - 1, st.get("page", 0)))
        self.fit_mode = st.get("fit")
        self.zoom = self._fit_zoom(self.fit_mode) if self.fit_mode else st.get("zoom", 1.0)
        self._relayout()
        self.go_to_page(self.cur_page, st.get("frac", 0.0), record=False)
        self.zoomChanged.emit(self.zoom)

    # ======================================================================
    # painting
    # ======================================================================
    def paintEvent(self, ev):
        vp = self.viewport()
        p = QPainter(vp)
        vw, vh = vp.width(), vp.height()
        p.fillRect(QRect(0, 0, vw, vh), self.bg)
        if not self.ctx.count:
            return
        dpr = vp.devicePixelRatioF()
        sd = round(self._scale() * dpr, 4)
        ox, oy = self._offset()
        screen = QRectF(0, 0, vw, vh)
        visible_jobs, preview_jobs, tile_jobs = [], [], []
        vis = self._visible_pages()
        for pno in vis:
            r = self.rects[pno]
            dw, dh = self._disp_size(pno)
            X0, Y0 = round((r.x() + ox) * dpr), round((r.y() + oy) * dpr)
            DW, DH = dw * sd, dh * sd
            pr = QRectF(X0 / dpr, Y0 / dpr, DW / dpr, DH / dpr)
            if not self.presentation:
                p.fillRect(pr.translated(3, 3), QColor(0, 0, 0, 70))
                p.fillRect(pr.adjusted(-1, -1, 1, 1), QColor("#3C3C3C"))
            p.fillRect(pr, Qt.GlobalColor.white)
            vis_r = pr.intersected(screen)
            if vis_r.isEmpty():
                continue
            nx, ny = max(1, math.ceil(DW / TILE - 1e-6)), max(1, math.ceil(DH / TILE - 1e-6))
            tx0 = max(0, int((vis_r.left() * dpr - X0) // TILE))
            tx1 = min(nx - 1, int(max(0.0, vis_r.right() * dpr - X0 - 1) // TILE))
            ty0 = max(0, int((vis_r.top() * dpr - Y0) // TILE))
            ty1 = min(ny - 1, int(max(0.0, vis_r.bottom() * dpr - Y0 - 1) // TILE))
            have, missing = [], []
            for ty in range(ty0, ty1 + 1):
                for tx in range(tx0, tx1 + 1):
                    key = ("t", pno, sd, self.rot, tx, ty)
                    pm = self.tiles.get(key)
                    if pm is None:
                        missing.append((tx, ty, key))
                    else:
                        self.tiles.move_to_end(key)
                        have.append((tx, ty, pm))
            if missing:
                pkey = ("p", pno, self.rot)
                pv = self.previews.get(pkey)
                if pv is not None:
                    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
                    p.drawPixmap(pr, pv, QRectF(pv.rect()))
                    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
                else:
                    preview_jobs.append(self._preview_job(pno))
                self._draw_stale(p, pno, sd, X0, Y0, dpr, vis_r)
            for tx, ty, pm in have:
                pm.setDevicePixelRatio(dpr)
                p.drawPixmap(QPointF((X0 + tx * TILE) / dpr, (Y0 + ty * TILE) / dpr), pm)
            cx, cy = vw / 2, vh / 2
            for tx, ty, key in missing:
                mx = (X0 + (tx + 0.5) * TILE) / dpr - cx
                my = (Y0 + (ty + 0.5) * TILE) / dpr - cy
                tile_jobs.append((mx * mx + my * my, key, self.ctx.job(
                    kind="tile", pno=pno, scale=sd, rot=self.rot, tx=tx, ty=ty, tile=TILE)))
            if self.reading_mode != "normal":
                self._apply_reading_filter(p, vis_r)
            self._paint_overlays(p, pno, pr)
        self._paint_placement_ghost(p)
        tile_jobs.sort(key=lambda t: t[0])
        visible_jobs = preview_jobs + [(k, j) for _, k, j in tile_jobs]
        bg = []
        if vis:
            for q in (vis[0] - 1, vis[-1] + 1, vis[-1] + 2):
                if 0 <= q < self.ctx.count and ("p", q, self.rot) not in self.previews:
                    bg.append(self._preview_job(q))
        self._send(PRIO_VISIBLE, visible_jobs)
        self._send(PRIO_BACKGROUND, bg)
        if self._rubber is None and self._drag and self._drag.get("kind") in ("zoombox", "snapshot"):
            pass

    def _apply_reading_filter(self, p, r):
        """Tint the rendered page for night or sepia reading.

        Done at paint time, so the file is untouched and markup keeps its
        real colours on top.
        """
        p.save()
        if self.reading_mode == "night":
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Difference)
            p.fillRect(r, QColor(255, 255, 255))
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Multiply)
            p.fillRect(r, QColor(222, 222, 222))
        elif self.reading_mode == "sepia":
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Multiply)
            p.fillRect(r, QColor(244, 229, 196))
        p.restore()

    def set_reading_mode(self, mode):
        self.reading_mode = mode if mode in ("night", "sepia") else "normal"
        if not self.presentation:
            self.bg = QColor("#1B1B1B") if self.reading_mode == "night" else QColor(self._bg_normal)
        self.viewport().update()

    def set_cover_offset(self, on):
        on = bool(on)
        if on == self.cover_offset:
            return
        self.cover_offset = on
        keep = self.cur_page
        self._relayout()
        self.go_to_page(keep, record=False)

    def _preview_job(self, pno):
        w, h = self.ctx.sizes[pno]
        scale = PREVIEW_PX / max(w, h)
        return ("p", pno, self.rot), self.ctx.job(kind="page", pno=pno, scale=scale, rot=self.rot)

    def _draw_stale(self, p, pno, sd, X0, Y0, dpr, vis_r):
        """While new tiles render, show tiles from the previous zoom level, scaled."""
        best, best_n = None, 0
        counts = {}
        for k in self.tiles:
            if k[1] == pno and k[3] == self.rot and k[2] != sd:
                counts[k[2]] = counts.get(k[2], 0) + 1
        for z, n in counts.items():
            if best is None or abs(math.log(z / sd)) < abs(math.log(best / sd)):
                best, best_n = z, n
        if best is None:
            return
        f = sd / best
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        for k, pm in list(self.tiles.items()):
            if k[1] != pno or k[2] != best or k[3] != self.rot:
                continue
            tr = QRectF((X0 + k[4] * TILE * f) / dpr, (Y0 + k[5] * TILE * f) / dpr,
                        pm.width() * f / dpr, pm.height() * f / dpr)
            if tr.intersects(vis_r):
                p.drawPixmap(tr, pm, QRectF(0, 0, pm.width(), pm.height()))
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)

    def _send(self, prio, jobs):
        keys = tuple(k for k, _ in jobs)
        if self._sent.get(prio) == keys:
            return
        self._sent[prio] = keys
        self.pool.request(self.cid, prio, jobs)

    def on_job_result(self, key, res, err):
        if not res:
            return
        img = QImage(res["data"], res["w"], res["h"], res["stride"], QImage.Format.Format_RGB888).copy()
        pm = QPixmap.fromImage(img)
        if key[0] == "t":
            self.tiles[key] = pm
            self.tile_mem += pm.width() * pm.height() * 4
            while self.tile_mem > TILE_MEMORY and len(self.tiles) > 1:
                _, old = self.tiles.popitem(last=False)
                self.tile_mem -= old.width() * old.height() * 4
        else:
            self.previews[key] = pm
            while len(self.previews) > 80:
                self.previews.popitem(last=False)
        self._sent.clear()
        self.viewport().update()

    def clear_cache(self):
        self.tiles.clear()
        self.previews.clear()
        self.tile_mem = 0
        self._sent.clear()

    def _paint_overlays(self, p, pno, pr):
        # brief highlight showing the region just copied
        if self._snap_flash and self._snap_flash[0] == pno:
            vr = self.page_to_vp(pno, self._snap_flash[1], pr)
            if vr is not None:
                p.save()
                p.setPen(QPen(QColor(40, 110, 230), 2))
                p.setBrush(QColor(120, 170, 255, 70))
                p.drawRect(vr)
                p.restore()
        # form-field tint (drawn under everything else)
        if self.show_forms:
            widgets = self.page_widgets(pno)
            if widgets:
                p.save()
                p.setPen(QPen(QColor(120, 150, 200, 180), 1))
                p.setBrush(QColor(195, 215, 245, 90))
                for w in widgets:
                    vr = self.page_to_vp(pno, w["rect"], pr)
                    if vr is not None:
                        p.drawRect(vr)
                p.restore()
        # existing annotations saved in the document context
        if self.ctx.annotations:
            for a in self.ctx.annotations:
                if a["page"] == pno:
                    self._paint_annotation(p, a, pno, pr)
        # active drag preview (shape being drawn)
        if self._active_shape and self._active_shape.get("page") == pno:
            self._paint_annotation(p, self._active_shape, pno, pr, preview=True)
        # active freehand stroke
        if self._active_stroke and self._active_stroke.get("page") == pno:
            self._paint_annotation(p, self._active_stroke, pno, pr, preview=True)
        # cloud polygon in progress
        if self.tool == TOOL_CLOUD and self._cloud_points and                 (not self._cloud_points or self._cloud_points[0][2] == pno):
            self._paint_cloud_progress(p, pno, pr)
        # selected annotation handles
        if self.selected_annot is not None and self.selected_annot.get("page") == pno:
            self._paint_selection(p, self.selected_annot, pno, pr)
        # search hits
        hits = self.hits_by_page.get(pno)
        if hits:
            p.setPen(Qt.PenStyle.NoPen)
            for idx, rect in hits:
                p.setBrush(HIT_CUR if idx == self.hit_index else HIT_FILL)
                p.drawRect(self.page_to_vp(pno, rect, pr))
        rects = self._selection_rects(pno)
        if rects:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(SEL_FILL)
            for rect in rects:
                p.drawRect(self.page_to_vp(pno, rect, pr))

    # ------------------------------------------------------------------
    # annotation painting
    # ------------------------------------------------------------------
    def _annot_color(self, a):
        rgb = a.get("color_rgb") or COLORS.get(a.get("color", "red"), (1, 0, 0))
        return QColor(int(rgb[0] * 255), int(rgb[1] * 255), int(rgb[2] * 255))

    def _paint_cloud_progress(self, p, pno, pr):
        pts = [(x, y) for (x, y, pg) in self._cloud_points if pg == pno]
        if not pts:
            return
        p.setPen(QPen(QColor("#1C58CF"), 1.5, Qt.PenStyle.DashLine))
        p.setBrush(Qt.BrushStyle.NoBrush)
        vps = [self.page_to_vp(pno, (x, y, x, y), pr).center() for (x, y) in pts]
        for i in range(len(vps) - 1):
            p.drawLine(vps[i], vps[i + 1])
        p.setBrush(QColor("#1C58CF"))
        p.setPen(Qt.PenStyle.NoPen)
        for v in vps:
            p.drawEllipse(v, 3, 3)

    def _paint_annotation(self, p, a, pno, pr, preview=False):
        k = a["kind"]
        col = self._annot_color(a)
        w = float(a.get("width", annots.DEFAULT_LINE_WIDTH))
        opacity = float(a.get("opacity", 1.0))
        p.save()
        p.setOpacity(opacity * (0.7 if preview else 1.0))

        if k == TOOL_HIGHLIGHT:
            fill = QColor(col); fill.setAlphaF(HIGHLIGHT_OPACITY)
            p.setPen(Qt.PenStyle.NoPen); p.setBrush(fill)
            for q in a.get("quads", []):
                p.drawRect(self.page_to_vp(pno, q, pr))
        elif k == TOOL_UNDERLINE:
            p.setPen(QPen(col, max(1.2, w), Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
            for q in a.get("quads", []):
                r = self.page_to_vp(pno, q, pr)
                p.drawLine(QPointF(r.left(), r.bottom() - 1), QPointF(r.right(), r.bottom() - 1))
        elif k == TOOL_STRIKEOUT:
            p.setPen(QPen(col, max(1.2, w), Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
            for q in a.get("quads", []):
                r = self.page_to_vp(pno, q, pr)
                y = r.center().y()
                p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
        elif k == TOOL_NOTE:
            x, y = a["point"]
            c = self.page_to_vp(pno, (x, y, x + 1, y + 1), pr).topLeft()
            self._draw_note_icon(p, c, col)
        elif k == TOOL_TYPEWRITER:
            r = self.page_to_vp(pno, a["rect"], pr)
            # The box itself, so you can see where you are dragging and where
            # the text will go. Drawn on screen only - it is a guide, not
            # markup, so it is never saved into the PDF or printed.
            if preview or not a.get("text"):
                guide = QPen(QColor(col), 1.0, Qt.PenStyle.DashLine)
            else:
                guide = QPen(QColor(150, 150, 150, 140), 1.0, Qt.PenStyle.DotLine)
            p.setPen(guide)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(r)
            p.setPen(col)
            f = QFont("Arial"); f.setPixelSize(max(9, int(a.get("fontsize", 11) * self._scale() / self._ppp())))
            p.setFont(f)
            p.drawText(r.adjusted(2, 1, -2, -1),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
                       | Qt.TextFlag.TextWordWrap, a.get("text", ""))
        elif k == TOOL_PEN:
            p.setPen(QPen(col, max(1.2, w * self._scale() / self._ppp()),
                          Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.setBrush(Qt.BrushStyle.NoBrush)
            for stroke in a.get("strokes", []):
                if len(stroke) < 2: continue
                path = QPainterPath()
                pts = [self.page_to_vp(pno, (x, y, x, y), pr).center() for (x, y) in stroke]
                path.moveTo(pts[0])
                for pt in pts[1:]:
                    path.lineTo(pt)
                p.drawPath(path)
        elif k == TOOL_LINE:
            p.setPen(QPen(col, max(1.2, w * self._scale() / self._ppp()),
                          Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            x1, y1 = a["p1"]; x2, y2 = a["p2"]
            a1 = self.page_to_vp(pno, (x1, y1, x1, y1), pr).center()
            a2 = self.page_to_vp(pno, (x2, y2, x2, y2), pr).center()
            p.drawLine(a1, a2)
        elif k == TOOL_ARROW:
            import math
            p.setPen(QPen(col, max(1.2, w * self._scale() / self._ppp()),
                          Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            x1, y1 = a["p1"]; x2, y2 = a["p2"]
            a1 = self.page_to_vp(pno, (x1, y1, x1, y1), pr).center()
            a2 = self.page_to_vp(pno, (x2, y2, x2, y2), pr).center()
            p.drawLine(a1, a2)
            # arrow head
            ang = math.atan2(a2.y() - a1.y(), a2.x() - a1.x())
            head = max(8, w * 4 * self._scale() / self._ppp())
            p.setBrush(col)
            pts = [a2,
                   QPointF(a2.x() - head * math.cos(ang - 0.5),
                           a2.y() - head * math.sin(ang - 0.5)),
                   QPointF(a2.x() - head * math.cos(ang + 0.5),
                           a2.y() - head * math.sin(ang + 0.5))]
            p.drawPolygon(QPolygonF(pts))
        elif k == TOOL_RECT:
            r = self.page_to_vp(pno, a["rect"], pr)
            p.setPen(QPen(col, max(1.2, w * self._scale() / self._ppp())))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(r)
        elif k == TOOL_ELLIPSE:
            r = self.page_to_vp(pno, a["rect"], pr)
            p.setPen(QPen(col, max(1.2, w * self._scale() / self._ppp())))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(r)
        elif k == TOOL_CLOUD:
            self._draw_cloud(p, a, pno, pr, col, w)
        elif k == TOOL_BALLOON:
            self._draw_balloon(p, a, pno, pr, col, w)
        elif k == TOOL_STAMP:
            self._draw_stamp(p, a, pno, pr)
        elif k == TOOL_SIGNATURE:
            pm = self._sig_pixmap(a.get("image"))
            if pm is not None:
                p.setOpacity(1.0)
                p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
                p.drawPixmap(self.page_to_vp(pno, a["rect"], pr), pm, QRectF(pm.rect()))

        p.restore()

    def pending_balloon_label(self):
        """The label the next flag note will carry.

        A label typed in the ribbon wins; otherwise it continues the run the
        user is already in, keeping any letter prefix (A1 -> A2).
        """
        typed = (getattr(self, "balloon_next", "") or "").strip()
        if typed:
            return typed
        prefix = balloon_prefix_in_use(self.ctx.annotations)
        return next_balloon_label(self.ctx.annotations, prefix)

    def _paint_placement_ghost(self, p):
        """Show what a placement tool will drop, following the cursor.

        Without this the user clicks blind and only then sees where the
        stamp, signature, date or flag note actually landed.
        """
        if self.tool not in self.PLACEMENT_TOOLS:
            return
        pos = getattr(self, "_last_mouse", None)
        if pos is None or not self.viewport().rect().contains(pos.toPoint()):
            return
        hit = self.vp_to_page(pos)
        if not hit:
            return
        pno, x, y = hit
        # The page's rect ON SCREEN, which already has the scroll offset and
        # zoom applied. self.rects[pno] is the unscrolled layout rect, and
        # using that drew the preview off-screen as soon as the page was
        # scrolled or zoomed.
        pr = self._page_rect_vp(pno)
        if pr is None:
            return
        p.save()
        p.setOpacity(0.55)
        try:
            if self.tool == TOOL_BALLOON:
                d = float(self.balloon_size)
                label = self.pending_balloon_label()
                bw = balloon_width_for(label, d, self.balloon_shape)
                ghost = {"kind": TOOL_BALLOON, "page": pno,
                         "rect": (x - bw / 2, y - d / 2, x + bw / 2, y + d / 2),
                         "text": label, "shape": self.balloon_shape,
                         "color": self.balloon_color,
                         "width": self.annot_width}
                self._draw_balloon(p, ghost, pno, pr,
                                   QColor(*[int(c * 255) for c in
                                            COLORS.get(self.balloon_color,
                                                       (0.9, 0.15, 0.15))]),
                                   self.annot_width)
            elif self.tool == TOOL_SIGNATURE:
                pm = self._sig_pixmap(self.sig_path)
                if pm is not None:
                    pw, ph = self.ctx.sizes[pno]
                    w = min(float(self.sig_width), pw * 0.9)
                    h = w * pm.height() / max(1, pm.width())
                    r = self.page_to_vp(pno, (x - w / 2, y - h / 2,
                                              x + w / 2, y + h / 2), pr)
                    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
                    p.drawPixmap(r, pm, QRectF(pm.rect()))
            elif self.tool == TOOL_DATE:
                from datetime import date
                text = date.today().strftime(self.date_format)
                self._draw_ghost_text(p, pno, pr, x, y, text, 11)
            elif self.tool == TOOL_STAMP:
                ghost = {"kind": TOOL_STAMP, "page": pno,
                         "rect": (x, y, x + 110, y + 30),
                         "stamp": self.annot_stamp,
                         "color_rgb": STAMP_COLORS.get(self.annot_stamp,
                                                       (0.5, 0.5, 0.5))}
                self._draw_stamp(p, ghost, pno, pr)
        except Exception as e:
            # A preview must never break painting the page itself - but it
            # must not fail silently either, or the feature just never
            # appears and nothing says why.
            print("placement preview failed:", type(e).__name__, e)
        p.restore()

    def _draw_ghost_text(self, p, pno, pr, x, y, text, pt):
        r = self.page_to_vp(pno, (x, y - 8, x + 110, y + 10), pr)
        f = p.font()
        f.setPointSizeF(max(5.0, pt * self._scale() / self._ppp()))
        p.setFont(f)
        p.setPen(QPen(QColor(0, 0, 0)))
        p.drawText(r, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)

    def _draw_balloon(self, p, a, pno, pr, col, w):
        r = self.page_to_vp(pno, a["rect"], pr)
        shape = a.get("shape", DEFAULT_BALLOON_SHAPE)
        pen_w = max(1.2, w * self._scale() / self._ppp())
        p.setPen(QPen(col, pen_w))
        # Opaque: a flag note must mask the linework under it, the way a
        # balloon on a paper drawing does.
        p.setBrush(QBrush(QColor(255, 255, 255)))
        pts = balloon_polygon((r.left(), r.top(), r.right(), r.bottom()), shape)
        if pts is None:
            p.drawEllipse(r)
        else:
            p.drawPolygon(QPolygonF([QPointF(px, py) for px, py in pts]))
        text = str(a.get("text", ""))
        if not text:
            return
        tx0, ty0, tx1, ty1 = balloon_text_rect(
            (r.left(), r.top(), r.right(), r.bottom()), shape)
        box = QRectF(tx0, ty0, tx1 - tx0, ty1 - ty0)
        f = p.font()
        # Fit the label inside the shape's usable area, however many
        # characters it has - never outside the outline.
        size = max(4.0, box.height() * 0.92)
        f.setPointSizeF(size)
        f.setBold(True)
        p.setFont(f)
        guard = 0
        while size > 3.0 and guard < 60 and (
                p.fontMetrics().horizontalAdvance(text) > box.width()
                or p.fontMetrics().height() > box.height() * 1.15):
            size -= 0.5
            guard += 1
            f.setPointSizeF(size)
            p.setFont(f)
        p.setPen(QPen(col))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)

    def _sig_pixmap(self, path):
        if not path:
            return None
        pm = self._sig_cache.get(path)
        if pm is None:
            pm = QPixmap(path)
            if pm.isNull():
                return None
            self._sig_cache[path] = pm
        return pm

    def _draw_note_icon(self, p, c, col):
        size = 18
        p.setPen(QPen(QColor("#AF8A1E"), 1))
        g = QColor(col); g.setAlphaF(0.95)
        p.setBrush(g)
        path = QPainterPath()
        path.addRoundedRect(QRectF(c.x(), c.y() - size, size, size), 2, 2)
        p.drawPath(path)
        p.setPen(QPen(QColor(0, 0, 0, 120), 0.8))
        for i in range(3):
            y = c.y() - size + 5 + i * 4
            p.drawLine(QPointF(c.x() + 3, y), QPointF(c.x() + size - 3, y))

    def _draw_cloud(self, p, a, pno, pr, col, w):
        pts = a.get("points", [])
        if len(pts) < 3:
            return
        vps = [self.page_to_vp(pno, (x, y, x, y), pr).center() for (x, y) in pts]
        p.setPen(QPen(col, max(1.2, w * self._scale() / self._ppp()),
                      Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        import math
        path = QPainterPath()
        n = len(vps)
        for i in range(n):
            s1 = vps[i]
            s2 = vps[(i + 1) % n]
            dx, dy = s2.x() - s1.x(), s2.y() - s1.y()
            dist = math.hypot(dx, dy)
            if dist < 1:
                continue
            bumps = max(1, int(dist / 18))
            step = 1.0 / bumps
            for j in range(bumps):
                t0 = j * step; t1 = (j + 1) * step
                p0 = QPointF(s1.x() + dx * t0, s1.y() + dy * t0)
                p1 = QPointF(s1.x() + dx * t1, s1.y() + dy * t1)
                mid = QPointF((p0.x() + p1.x()) / 2, (p0.y() + p1.y()) / 2)
                r = math.hypot(p1.x() - p0.x(), p1.y() - p0.y()) / 2
                # push outward (perpendicular)
                nx, ny = -dy / dist, dx / dist
                cx = mid.x() + nx * r * 0.9
                cy = mid.y() + ny * r * 0.9
                rect = QRectF(cx - r, cy - r, r * 2, r * 2)
                if i == 0 and j == 0:
                    path.moveTo(p0)
                path.arcTo(rect, math.degrees(math.atan2(cy - p0.y(), p0.x() - cx)), -200)
        p.drawPath(path)

    def _draw_stamp(self, p, a, pno, pr):
        r = self.page_to_vp(pno, a["rect"], pr)
        name = a.get("stamp", "DRAFT")
        rgb = STAMP_COLORS.get(name, (0.5, 0.5, 0.5))
        col = QColor(int(rgb[0] * 255), int(rgb[1] * 255), int(rgb[2] * 255))
        p.setPen(QPen(col, 2.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r.adjusted(2, 2, -2, -2), 3, 3)
        p.setPen(col)
        f = QFont("Arial Black"); f.setBold(True)
        f.setPixelSize(max(10, int(min(r.width(), r.height() * 2.5) / max(6, len(name)))))
        p.setFont(f)
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, name)

    # Which keys hold a piece of markup's position, by kind.
    GEOM_KEYS = ("rect", "point", "p1", "p2", "strokes", "quads")
    HANDLE = 7          # side of a resize handle, in screen pixels

    def _geom_of(self, a):
        """A copy of just the keys that say where the markup sits."""
        out = {}
        for k in self.GEOM_KEYS:
            if k in a:
                v = a[k]
                if k == "strokes":
                    out[k] = [list(st) for st in v]
                elif k == "quads":
                    out[k] = [tuple(q) for q in v]
                else:
                    out[k] = tuple(v) if isinstance(v, (list, tuple)) else v
        return out

    def _handles(self, a, pno, pr):
        """The resize handles for this markup, as {name: QRectF} on screen.

        Returns nothing for kinds that have no meaningful box to pull:
        a sticky note is a fixed-size icon, and highlights follow the text
        they mark.
        """
        k = a["kind"]
        if k in (TOOL_NOTE, TOOL_HIGHLIGHT, TOOL_UNDERLINE, TOOL_STRIKEOUT):
            return {}
        h = self.HANDLE
        out = {}
        if k in (TOOL_LINE, TOOL_ARROW):
            for name, key in (("p1", "p1"), ("p2", "p2")):
                x, y = a[key]
                c = self.page_to_vp(pno, (x, y, x, y), pr).center()
                out[name] = QRectF(c.x() - h / 2, c.y() - h / 2, h, h)
            return out
        r = self._annot_rect(a, pno, pr)
        if r is None:
            return {}
        xs = {"l": r.left(), "c": r.center().x(), "r": r.right()}
        ys = {"t": r.top(), "m": r.center().y(), "b": r.bottom()}
        for name in ("tl", "tc", "tr", "ml", "mr", "bl", "bc", "br"):
            x = xs[{"l": "l", "c": "c", "r": "r"}[name[1]]] if name[0] in "tb" else xs[{"l": "l", "r": "r"}[name[1]]]
            y = ys[{"t": "t", "m": "m", "b": "b"}[name[0]]]
            out[name] = QRectF(x - h / 2, y - h / 2, h, h)
        return out

    def _handle_at(self, pos):
        """The handle of the selected markup under this point, if any."""
        a = self.selected_annot
        if a is None:
            return None
        pno = a["page"]
        pr = self._page_rect_vp(pno)
        if pr is None:
            return None
        for name, rect in self._handles(a, pno, pr).items():
            if rect.adjusted(-2, -2, 2, 2).contains(pos):
                return name
        return None

    def _move_geom(self, a, dx, dy):
        """Shift the markup by dx, dy in page points."""
        if "rect" in a:
            x0, y0, x1, y1 = a["rect"]
            a["rect"] = (x0 + dx, y0 + dy, x1 + dx, y1 + dy)
        if "point" in a:
            x, y = a["point"]
            a["point"] = (x + dx, y + dy)
        for key in ("p1", "p2"):
            if key in a:
                x, y = a[key]
                a[key] = (x + dx, y + dy)
        if "strokes" in a:
            a["strokes"] = [[(x + dx, y + dy) for (x, y) in st]
                            for st in a["strokes"]]
        if "quads" in a:
            a["quads"] = [(q[0] + dx, q[1] + dy, q[2] + dx, q[3] + dy)
                          for q in a["quads"]]

    def _resize_geom(self, a, handle, base, dx, dy):
        """Pull one handle of the markup, from its geometry at drag start."""
        k = a["kind"]
        if k in (TOOL_LINE, TOOL_ARROW):
            x, y = base[handle]
            a[handle] = (x + dx, y + dy)
            return
        if "rect" in base:
            x0, y0, x1, y1 = base["rect"]
        elif base.get("strokes"):
            # Pen marks keep no box of their own, so pull the box around them.
            xs = [x for st in base["strokes"] for (x, _) in st]
            ys = [y for st in base["strokes"] for (_, y) in st]
            x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
        else:
            return
        if "l" in handle:
            x0 += dx
        if "r" in handle:
            x1 += dx
        if handle[0] == "t":
            y0 += dy
        if handle[0] == "b":
            y1 += dy
        # Keep it the right way round and never let it collapse to nothing.
        if x1 - x0 < 4:
            if "l" in handle:
                x0 = x1 - 4
            else:
                x1 = x0 + 4
        if y1 - y0 < 4:
            if handle[0] == "t":
                y0 = y1 - 4
            else:
                y1 = y0 + 4
        if "rect" in base:
            a["rect"] = (x0, y0, x1, y1)
        if k == TOOL_PEN and base.get("strokes"):
            # Scale the strokes with the box they sit in.
            xs = [x for st in base["strokes"] for (x, _) in st]
            ys = [y for st in base["strokes"] for (_, y) in st]
            bx0, by0, bx1, by1 = min(xs), min(ys), max(xs), max(ys)
            sx = (x1 - x0) / max(1e-6, bx1 - bx0)
            sy = (y1 - y0) / max(1e-6, by1 - by0)
            a["strokes"] = [[(x0 + (x - bx0) * sx, y0 + (y - by0) * sy)
                             for (x, y) in st] for st in base["strokes"]]

    def _paint_selection(self, p, a, pno, pr):
        r = self._annot_rect(a, pno, pr)
        if r is None:
            return
        p.setPen(QPen(QColor("#1C58CF"), 1, Qt.PenStyle.DashLine))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(r.adjusted(-3, -3, 3, 3))
        # Handles you can actually pull, so the outline is not just decoration.
        p.setPen(QPen(QColor("#1C58CF"), 1))
        p.setBrush(QBrush(QColor(255, 255, 255)))
        for rect in self._handles(a, pno, pr).values():
            p.drawRect(rect)

    def _annot_rect(self, a, pno, pr):
        k = a["kind"]
        if k in (TOOL_HIGHLIGHT, TOOL_UNDERLINE, TOOL_STRIKEOUT):
            quads = a.get("quads", [])
            if not quads: return None
            xs = [q[0] for q in quads] + [q[2] for q in quads]
            ys = [q[1] for q in quads] + [q[3] for q in quads]
            return self.page_to_vp(pno, (min(xs), min(ys), max(xs), max(ys)), pr)
        if k == TOOL_NOTE:
            x, y = a["point"]
            r = self.page_to_vp(pno, (x, y, x, y), pr)
            return QRectF(r.left(), r.top() - 18, 18, 18)
        if k in (TOOL_RECT, TOOL_ELLIPSE, TOOL_TYPEWRITER, TOOL_STAMP,
                 TOOL_SIGNATURE, TOOL_BALLOON):
            return self.page_to_vp(pno, a["rect"], pr)
        if k in (TOOL_LINE, TOOL_ARROW):
            x1, y1 = a["p1"]; x2, y2 = a["p2"]
            return self.page_to_vp(pno, (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)), pr)
        if k == TOOL_PEN:
            xs = [x for s in a.get("strokes", []) for (x, _) in s]
            ys = [y for s in a.get("strokes", []) for (_, y) in s]
            if not xs: return None
            return self.page_to_vp(pno, (min(xs), min(ys), max(xs), max(ys)), pr)
        if k == TOOL_CLOUD:
            xs = [x for (x, _) in a.get("points", [])]
            ys = [y for (_, y) in a.get("points", [])]
            if not xs: return None
            return self.page_to_vp(pno, (min(xs), min(ys), max(xs), max(ys)), pr)
        return None

    def _annot_hit_test(self, pos):
        """Find annotation under viewport point."""
        # most recent first
        for a in reversed(self.ctx.annotations):
            pno = a["page"]
            pr = self._page_rect_vp(pno)
            if pr is None:
                continue
            r = self._annot_rect(a, pno, pr)
            if r and r.adjusted(-3, -3, 3, 3).contains(pos):
                return a
        return None

    # ======================================================================
    # text selection
    # ======================================================================
    def _sel_range(self):
        if self.sel_anchor is None or self.sel_end is None:
            return None
        return tuple(sorted((self.sel_anchor, self.sel_end)))

    def has_selection(self):
        return self._sel_range() is not None

    def _sel_slice(self, pno):
        rng = self._sel_range()
        if rng is None:
            return None
        (p1, i1), (p2, i2) = rng
        if pno < p1 or pno > p2:
            return None
        words = self.ctx.words(pno)
        lo = i1 if pno == p1 else 0
        hi = min(i2 if pno == p2 else len(words) - 1, len(words) - 1)
        return words[lo:hi + 1]

    def _selection_rects(self, pno):
        words = self._sel_slice(pno)
        if not words:
            return []
        out, cur, line = [], None, None
        for w in words:
            ln = (w[5], w[6])
            if cur is not None and ln == line and abs(w[1] - cur[1]) < 2:
                cur = [min(cur[0], w[0]), min(cur[1], w[1]), max(cur[2], w[2]), max(cur[3], w[3])]
            else:
                if cur:
                    out.append(cur)
                cur, line = list(w[:4]), ln
        if cur:
            out.append(cur)
        return out

    def selected_text(self):
        rng = self._sel_range()
        if rng is None:
            return ""
        lines = []
        for pno in range(rng[0][0], rng[1][0] + 1):
            words = self._sel_slice(pno) or []
            cur, line = [], None
            for w in words:
                ln = (w[5], w[6])
                if line is not None and ln != line:
                    lines.append(" ".join(cur))
                    cur = []
                cur.append(w[4])
                line = ln
            if cur:
                lines.append(" ".join(cur))
        return "\n".join(lines)

    def copy(self):
        text = self.selected_text()
        if text:
            QGuiApplication.clipboard().setText(text)

    def select_all(self):
        if self.ctx.count:
            self.sel_anchor = (0, 0)
            self.sel_end = (self.ctx.count - 1, 10 ** 9)
            self.selectionChanged.emit(True)
            self.viewport().update()

    def clear_selection(self):
        if self.sel_anchor is not None:
            self.sel_anchor = self.sel_end = None
            self.selectionChanged.emit(False)
            self.viewport().update()

    def _nearest_word(self, pno, x, y, limit=None):
        words = self.ctx.words(pno)
        best, bd = None, None
        for i, w in enumerate(words):
            dx = 0 if w[0] <= x <= w[2] else min(abs(x - w[0]), abs(x - w[2]))
            dy = 0 if w[1] <= y <= w[3] else min(abs(y - w[1]), abs(y - w[3]))
            d = dx * dx + 9 * dy * dy
            if bd is None or d < bd:
                best, bd = i, d
                if d == 0:
                    break
        if best is None or (limit is not None and bd > limit * limit):
            return None
        return best

    # ======================================================================
    # search hits
    # ======================================================================
    def set_hits(self, hits):
        """hits: list of (pno, rect_tuple)."""
        self.hits = hits
        self.hits_by_page = {}
        for i, (pno, rect) in enumerate(hits):
            self.hits_by_page.setdefault(pno, []).append((i, rect))
        if self.hit_index >= len(hits):
            self.hit_index = -1
        self.viewport().update()

    def add_hits(self, new):
        base = len(self.hits)
        self.hits.extend(new)
        for i, (pno, rect) in enumerate(new, base):
            self.hits_by_page.setdefault(pno, []).append((i, rect))
        self.viewport().update()

    def goto_hit(self, i):
        if not self.hits:
            return
        i %= len(self.hits)
        self.hit_index = i
        pno, rect = self.hits[i]
        if self.mode == "single" and pno != self.cur_page:
            self.go_to_page(pno, record=False)
        vr = self.page_to_vp(pno, rect)
        if vr is not None:
            vw, vh = self.viewport().width(), self.viewport().height()
            if not QRectF(0, vh * 0.1, vw, vh * 0.8).contains(vr):
                vb, hb = self.verticalScrollBar(), self.horizontalScrollBar()
                vb.setValue(round(vb.value() + vr.center().y() - vh / 2))
                if not QRectF(0, 0, vw, vh).contains(vr):
                    hb.setValue(round(hb.value() + vr.center().x() - vw / 2))
        self.viewport().update()

    # ======================================================================
    # tools / mouse
    # ======================================================================
    def set_tool(self, tool):
        self.tool = tool
        self._apply_cursor()
        self.toolChanged.emit(tool)

    def _apply_cursor(self):
        cross_tools = {TOOL_ZOOMBOX, TOOL_NOTE, TOOL_TYPEWRITER, TOOL_PEN,
                       TOOL_LINE, TOOL_ARROW, TOOL_RECT, TOOL_ELLIPSE,
                       TOOL_CLOUD, TOOL_STAMP, TOOL_SIGNATURE, TOOL_DATE,
                       "snapshot"}
        if self.tool == TOOL_HAND:
            cur = Qt.CursorShape.OpenHandCursor
        elif self.tool in TEXT_TOOLS:
            cur = Qt.CursorShape.IBeamCursor
        elif self.tool in cross_tools:
            cur = Qt.CursorShape.CrossCursor
        else:
            cur = Qt.CursorShape.ArrowCursor
        self.viewport().setCursor(cur)

    def _link_at(self, hit):
        if hit is None:
            return None
        pno, x, y = hit
        for rect, ln in self.ctx.links(pno):
            if rect[0] <= x <= rect[2] and rect[1] <= y <= rect[3]:
                return ln
        return None

    # ======================================================================
    # snapshot
    # ======================================================================
    def take_snapshot(self, vp_rect, dpi=300, to_clipboard=True):
        """Re-render the chosen viewport region at high DPI and copy it.

        Rendering again at 300 dpi (rather than grabbing the screen pixels)
        means the snapshot is sharp enough to drop into a report, however far
        out the page is zoomed on screen.
        """
        from PySide6.QtWidgets import QApplication
        from .worker import fitz as _fitz
        tl = self.vp_to_page(QPointF(vp_rect.left(), vp_rect.top()), nearest=True)
        br = self.vp_to_page(QPointF(vp_rect.right(), vp_rect.bottom()), nearest=True)
        if tl is None or br is None:
            return None
        pno = tl[0]
        x0, x1 = sorted((tl[1], br[1]))
        y0, y1 = sorted((tl[2], br[2]))
        pw, ph = self.ctx.sizes[pno]
        x0, x1 = max(0.0, x0), min(pw, x1)
        y0, y1 = max(0.0, y0), min(ph, y1)
        if x1 - x0 < 1 or y1 - y0 < 1:
            return None
        try:
            self.ctx.sync_markup()       # so the picture includes unsaved markup
            page = self.ctx.doc.load_page(pno)
            zoom = dpi / 72.0
            pix = page.get_pixmap(matrix=_fitz.Matrix(zoom, zoom),
                                  clip=_fitz.Rect(x0, y0, x1, y1), alpha=False)
            img = QImage(pix.samples, pix.width, pix.height, pix.stride,
                         QImage.Format.Format_RGB888).copy()
        except Exception as e:
            print("snapshot failed:", e)
            return None
        if to_clipboard:
            QApplication.clipboard().setImage(img)
        self.snapshotTaken.emit(img)
        # flash the region so it is clear something happened
        self._snap_flash = (pno, (x0, y0, x1, y1))
        QTimer.singleShot(260, self._clear_snap_flash)
        self.viewport().update()
        return img

    def _clear_snap_flash(self):
        self._snap_flash = None
        self.viewport().update()

    # ======================================================================
    # form fields
    # ======================================================================
    def page_widgets(self, pno):
        """Cached list of form widgets on a page, in display coordinates."""
        hit = self._widget_cache.get(pno)
        if hit is not None:
            return hit
        from . import page_ops
        out = page_ops.list_widgets(self.ctx, pno)
        self._widget_cache[pno] = out
        while len(self._widget_cache) > 40:
            self._widget_cache.pop(next(iter(self._widget_cache)))
        return out

    def _widget_at(self, hit):
        if hit is None:
            return None
        pno, x, y = hit
        for w in self.page_widgets(pno):
            r = w["rect"]
            if r[0] <= x <= r[2] and r[1] <= y <= r[3]:
                return w
        return None

    def _edit_widget(self, pno, w):
        """Open a small editor for one form field."""
        from PySide6.QtWidgets import QInputDialog, QLineEdit
        from . import page_ops
        from .worker import fitz as _fitz
        name = w.get("field_name") or "field"
        ftype = w.get("field_type")
        cur = w.get("value")
        if w.get("read_only"):
            return
        new = None
        try:
            CHECK = _fitz.PDF_WIDGET_TYPE_CHECKBOX
            RADIO = getattr(_fitz, "PDF_WIDGET_TYPE_RADIOBUTTON", -99)
            COMBO = getattr(_fitz, "PDF_WIDGET_TYPE_COMBOBOX", -98)
            LISTB = getattr(_fitz, "PDF_WIDGET_TYPE_LISTBOX", -97)
        except Exception:
            CHECK = RADIO = COMBO = LISTB = -99
        if ftype == CHECK or ftype == RADIO:
            # PDF reports an unchecked box as the string "Off", which is
            # truthy in Python, so test the value properly.
            checked = cur not in (False, None, "", "Off", "off")
            new = (not checked) if ftype == CHECK else True
        elif ftype in (COMBO, LISTB):
            choices = w.get("choices") or []
            if choices:
                text, ok = QInputDialog.getItem(self, "Form Field", "%s:" % name,
                                                 [str(c) for c in choices],
                                                 0, True)
                if not ok:
                    return
                new = text
            else:
                text, ok = QInputDialog.getText(self, "Form Field", "%s:" % name,
                                                 QLineEdit.EchoMode.Normal,
                                                 str(cur or ""))
                if not ok:
                    return
                new = text
        else:
            text, ok = QInputDialog.getText(self, "Form Field", "%s:" % name,
                                             QLineEdit.EchoMode.Normal,
                                             str(cur or ""))
            if not ok:
                return
            new = text
        if page_ops.set_widget_value(self.ctx, pno, w["xref"], new):
            self._widget_cache.clear()
            # Worker processes render from the file on disk, so flush the
            # change out before asking for a fresh render of this page.
            keep_page, keep_zoom, keep_fit = self.cur_page, self.zoom, self.fit_mode
            self.ctx.apply_working()
            self.cur_page, self.zoom, self.fit_mode = keep_page, keep_zoom, keep_fit
            self._relayout()
            self.go_to_page(keep_page, record=False)
            self.ctx.bus.formValueChanged.emit(pno)

    def _follow_link(self, ln):
        if ln.get("uri"):
            QDesktopServices.openUrl(QUrl(ln["uri"]))
        elif ln.get("page", -1) is not None and ln.get("page", -1) >= 0:
            pno = ln["page"]
            frac = self.ctx.dest_fraction(pno, ln["to"]) if ln.get("to") is not None else 0.0
            self.go_to_page(pno, frac)
        elif ln.get("file"):
            QDesktopServices.openUrl(QUrl.fromLocalFile(ln["file"]))

    def mousePressEvent(self, e):
        pos = e.position()
        if self.presentation:
            if e.button() == Qt.MouseButton.LeftButton:
                self.step_page(1)
            elif e.button() == Qt.MouseButton.RightButton:
                self.step_page(-1)
            return
        self.setFocus()
        hb, vb = self.horizontalScrollBar(), self.verticalScrollBar()
        base = {"start": pos, "h": hb.value(), "v": vb.value(), "moved": False,
                "button": e.button()}
        if e.button() == Qt.MouseButton.MiddleButton or (
                e.button() == Qt.MouseButton.LeftButton and self.tool == "hand"):
            self._drag = dict(base, kind="pan")
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            return
        if e.button() != Qt.MouseButton.LeftButton:
            return
        # Markup tools
        if self.tool in CLICK_TOOLS or self.tool in DRAG_TOOLS or \
                self.tool in STROKE_TOOLS or self.tool in TEXT_TOOLS:
            self._markup_press(pos, base)
            return
        if self.tool in ("zoombox", "snapshot"):
            self._drag = dict(base, kind=self.tool)
            self._rubber = QRubberBand(QRubberBand.Shape.Rectangle, self.viewport())
            self._rubber.setGeometry(QRect(pos.toPoint(), QSize()))
            self._rubber.show()
            return
        # select-tool: if an annotation is under the cursor, select it
        if self.tool == TOOL_SELECT:
            # A handle of what is already selected takes the press first, so
            # you can resize without the click landing on something behind.
            handle = self._handle_at(pos)
            if handle is not None:
                a = self.selected_annot
                self._drag = dict(base, kind="annot_resize", annot=a,
                                  handle=handle, geom=self._geom_of(a),
                                  origin=self.vp_to_page(pos, nearest=True))
                return
            a = self._annot_hit_test(pos)
            if a is not None:
                self.selected_annot = a
                # Press and drag moves it; a press without movement is just
                # a selection, which is what release decides.
                self._drag = dict(base, kind="annot_move", annot=a,
                                  geom=self._geom_of(a),
                                  origin=self.vp_to_page(pos, nearest=True))
                self.annotationsChanged.emit()
                self.viewport().update()
                return
            else:
                if self.selected_annot is not None:
                    self.selected_annot = None
                    self.annotationsChanged.emit()
                    self.viewport().update()
        hit = self.vp_to_page(pos)
        # Form fields take the click before text selection
        if self.show_forms and hit:
            fw = self._widget_at(hit)
            if fw is not None:
                self._edit_widget(hit[0], fw)
                return
        link = self._link_at(hit)
        widx = self._nearest_word(hit[0], hit[1], hit[2], limit=60) if hit else None
        if widx is not None and not (link and not self._word_strict(hit, widx)):
            if e.modifiers() & Qt.KeyboardModifier.ShiftModifier and self.sel_anchor is not None:
                self.sel_end = (hit[0], widx)
            else:
                self.sel_anchor, self.sel_end = (hit[0], widx), None
            self._drag = dict(base, kind="select", link=link)
        else:
            self._drag = dict(base, kind="pan", link=link)
        self.viewport().update()

    def _word_strict(self, hit, idx):
        w = self.ctx.words(hit[0])[idx]
        return w[0] <= hit[1] <= w[2] and w[1] <= hit[2] <= w[3]

    PLACEMENT_TOOLS = (TOOL_BALLOON, TOOL_STAMP, TOOL_SIGNATURE, TOOL_DATE)

    def _drag_annot(self, d, pos):
        """Move or resize the selected markup as the mouse moves."""
        a = d.get("annot")
        origin = d.get("origin")
        if a is None or origin is None:
            return
        hit = self.vp_to_page(pos, nearest=True)
        if not hit:
            return
        # Work in page points, so the amount moved is the same whatever the
        # zoom, and keep it on the page the drag started on.
        dx = hit[1] - origin[1]
        dy = hit[2] - origin[2]
        if abs(dx) > 0.01 or abs(dy) > 0.01:
            d["moved"] = True
        geom = d["geom"]
        if d["kind"] == "annot_resize":
            for k, v in geom.items():
                a[k] = v
            self._resize_geom(a, d["handle"], geom, dx, dy)
        else:
            for k, v in geom.items():
                a[k] = v
            self._move_geom(a, dx, dy)
        self.viewport().update()

    def _finish_annot_drag(self, d):
        """Make the move or resize one undoable step."""
        a = d.get("annot")
        if a is None:
            return
        after = self._geom_of(a)
        before = d["geom"]
        if after == before:
            return
        # Put it back, then apply through the undo stack, so one Ctrl+Z
        # returns it to where it was.
        for k, v in before.items():
            a[k] = v
        self.ctx.undo.push(GeometryChange(a, before, after))
        self.ctx.dirty = True
        self.annotationsChanged.emit()
        self.viewport().update()

    def mouseMoveEvent(self, e):
        pos = e.position()
        self._last_mouse = pos
        # A placement tool shows a ghost of what will be dropped, so the user
        # can line it up before committing instead of clicking blind.
        if self.tool in self.PLACEMENT_TOOLS:
            self.viewport().update()
        hit = self.vp_to_page(pos)
        if hit:
            self.cursorInfo.emit((hit[0], hit[1] * 25.4 / 72, hit[2] * 25.4 / 72))
        else:
            self.cursorInfo.emit(None)
        if self._markup_move(pos):
            return
        d = self._drag
        if d is not None and d.get("kind") in ("annot_move", "annot_resize"):
            self._drag_annot(d, pos)
            return
        if d is None:
            if self.presentation:
                return
            link = self._link_at(hit)
            if link:
                self.viewport().setCursor(Qt.CursorShape.PointingHandCursor)
                tip = link.get("uri") or ("Go to page %d" % (link["page"] + 1) if link.get("page", -1) >= 0 else "")
                if tip:
                    QToolTip.showText(e.globalPosition().toPoint(), tip, self.viewport())
            elif self.tool == "select" and self._handle_at(pos) is not None:
                # Show which way this handle pulls.
                name = self._handle_at(pos)
                shape = {
                    "tl": Qt.CursorShape.SizeFDiagCursor,
                    "br": Qt.CursorShape.SizeFDiagCursor,
                    "tr": Qt.CursorShape.SizeBDiagCursor,
                    "bl": Qt.CursorShape.SizeBDiagCursor,
                    "tc": Qt.CursorShape.SizeVerCursor,
                    "bc": Qt.CursorShape.SizeVerCursor,
                    "ml": Qt.CursorShape.SizeHorCursor,
                    "mr": Qt.CursorShape.SizeHorCursor,
                }.get(name, Qt.CursorShape.SizeAllCursor)
                self.viewport().setCursor(shape)
            elif self.tool == "select" and self._annot_hit_test(pos) is not None:
                self.viewport().setCursor(Qt.CursorShape.SizeAllCursor)
            elif self.tool == "select" and hit:
                idx = self._nearest_word(hit[0], hit[1], hit[2], limit=0.01)
                self.viewport().setCursor(Qt.CursorShape.IBeamCursor if idx is not None
                                          else Qt.CursorShape.ArrowCursor)
            else:
                self._apply_cursor()
            return
        delta = pos - d["start"]
        if abs(delta.x()) + abs(delta.y()) > 3:
            d["moved"] = True
        if d["kind"] == "pan":
            if d["moved"]:
                self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            self.horizontalScrollBar().setValue(round(d["h"] - delta.x()))
            self.verticalScrollBar().setValue(round(d["v"] - delta.y()))
        elif d["kind"] in ("zoombox", "snapshot"):
            self._rubber.setGeometry(QRect(d["start"].toPoint(), pos.toPoint()).normalized())
        elif d["kind"] == "select" and d["moved"]:
            self._extend_selection(pos)
            vh = self.viewport().height()
            if pos.y() < 0 or pos.y() > vh:
                self._autoscroll.start()
            else:
                self._autoscroll.stop()

    def _extend_selection(self, pos):
        hit = self.vp_to_page(pos, nearest=True)
        if hit:
            idx = self._nearest_word(hit[0], hit[1], hit[2])
            if idx is not None:
                self.sel_end = (hit[0], idx)
                self.selectionChanged.emit(True)
                self.viewport().update()

    def _do_autoscroll(self):
        if not self._drag or self._last_mouse is None:
            self._autoscroll.stop()
            return
        y, vh = self._last_mouse.y(), self.viewport().height()
        dy = y if y < 0 else (y - vh if y > vh else 0)
        if dy == 0:
            self._autoscroll.stop()
            return
        vb = self.verticalScrollBar()
        vb.setValue(vb.value() + int(dy * 0.6) + (1 if dy > 0 else -1))
        self._extend_selection(self._last_mouse)

    def mouseReleaseEvent(self, e):
        if self._markup_release(e):
            return
        d, self._drag = self._drag, None
        self._autoscroll.stop()
        if self.presentation or d is None:
            return
        pos = e.position()
        if d["kind"] == "snapshot":
            rect = self._rubber.geometry()
            self._rubber.hide(); self._rubber.deleteLater(); self._rubber = None
            if rect.width() > 6 and rect.height() > 6:
                self.take_snapshot(rect)
            return
        if d["kind"] == "zoombox":
            rect = self._rubber.geometry()
            self._rubber.hide()
            self._rubber.deleteLater()
            self._rubber = None
            if rect.width() > 8 and rect.height() > 8:
                vw, vh = self.viewport().width(), self.viewport().height()
                f = min(vw / rect.width(), vh / rect.height())
                self.set_zoom(self.zoom * f, anchor=QPointF(rect.center()), target=QPointF(vw / 2, vh / 2))
            elif e.modifiers() & (Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.AltModifier):
                self.zoom_out(pos)
            else:
                self.zoom_in(pos)
            return
        self._apply_cursor()
        if d.get("kind") in ("annot_move", "annot_resize"):
            self._finish_annot_drag(d)
            return
        if not d["moved"]:
            if d.get("link"):
                self._follow_link(d["link"])
            if d["kind"] == "select" and not (e.modifiers() & Qt.KeyboardModifier.ShiftModifier):
                self.clear_selection()
            elif d["kind"] == "pan" and d["button"] == Qt.MouseButton.LeftButton:
                self.clear_selection()
        elif d["kind"] == "select":
            self.selectionChanged.emit(self.has_selection())

    def mouseDoubleClickEvent(self, e):
        if self.presentation:
            return super().mouseDoubleClickEvent(e)
        if self.tool == TOOL_CLOUD and self._cloud_points:
            self.finish_cloud()
            return
        # On select tool: hit-test an annotation and edit its text
        if self.tool == TOOL_SELECT:
            a = self._annot_hit_test(e.position())
            if a is not None:
                self.selected_annot = a
                if a["kind"] not in (TOOL_STAMP, TOOL_SIGNATURE):
                    self._prompt_text(a)
                self.viewport().update()
                return
            hit = self.vp_to_page(e.position())
            if hit:
                idx = self._nearest_word(hit[0], hit[1], hit[2], limit=10)
                if idx is not None:
                    self.sel_anchor = self.sel_end = (hit[0], idx)
                    self.selectionChanged.emit(True)
                    self.viewport().update()

    def leaveEvent(self, e):
        if self.tool in self.PLACEMENT_TOOLS:
            self._last_mouse = None
            self.viewport().update()
        self.cursorInfo.emit(None)
        super().leaveEvent(e)

    def wheelEvent(self, e):
        dy = e.angleDelta().y()
        if self.presentation:
            if dy:
                self.step_page(-1 if dy > 0 else 1)
            return
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            if dy:
                self.set_zoom(self.zoom * (1.12 ** (dy / 120.0)), anchor=e.position())
            return
        vb = self.verticalScrollBar()
        if self.mode == "single" and dy:
            if dy < 0 and vb.value() >= vb.maximum() and self.cur_page < self.ctx.count - 1:
                self.go_to_page(self.cur_page + 1, record=False)
                return
            if dy > 0 and vb.value() <= 0 and self.cur_page > 0:
                self.go_to_page(self.cur_page - 1, 1.0, record=False)
                vb.setValue(vb.maximum())
                return
        super().wheelEvent(e)

    def keyPressEvent(self, e):
        k = e.key()
        hb, vb = self.horizontalScrollBar(), self.verticalScrollBar()
        if self.presentation:
            if k in (Qt.Key.Key_Right, Qt.Key.Key_Down, Qt.Key.Key_Space, Qt.Key.Key_PageDown,
                     Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_N):
                self.step_page(1)
            elif k in (Qt.Key.Key_Left, Qt.Key.Key_Up, Qt.Key.Key_PageUp, Qt.Key.Key_Backspace, Qt.Key.Key_P):
                self.step_page(-1)
            elif k == Qt.Key.Key_Home:
                self.go_to_page(0, record=False)
            elif k == Qt.Key.Key_End:
                self.go_to_page(self.ctx.count - 1, record=False)
            elif k == Qt.Key.Key_Escape:
                self.exitRequested.emit()
            return
        if k == Qt.Key.Key_Escape:
            # One key that always gets you back to normal.
            if self._cloud_points:
                self._cloud_points = []
            elif self.selected_annot is not None:
                self.selected_annot = None
            elif self.tool != TOOL_SELECT:
                self.set_tool(TOOL_SELECT)
                self.escapePressed.emit()
            elif self.has_selection():
                self.clear_selection()
            self.viewport().update()
            return
        if e.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier):
            return super().keyPressEvent(e)
        if k == Qt.Key.Key_Home:
            self.go_to_page(0)
        elif k == Qt.Key.Key_End:
            self.go_to_page(self.ctx.count - 1)
        elif k in (Qt.Key.Key_Left, Qt.Key.Key_Right) and hb.maximum() == 0:
            self.step_page(-1 if k == Qt.Key.Key_Left else 1)
        elif k in (Qt.Key.Key_PageDown, Qt.Key.Key_Space) and (self.mode == "single" and vb.value() >= vb.maximum()):
            self.step_page(1)
        elif k == Qt.Key.Key_PageUp and self.mode == "single" and vb.value() <= 0:
            self.step_page(-1)
        elif k == Qt.Key.Key_Space:
            vb.setValue(vb.value() + vb.pageStep() - 40)
        elif k == Qt.Key.Key_Escape:
            self.clear_selection()
            if self.tool == TOOL_CLOUD and self._cloud_points:
                self.cancel_cloud()
            elif self.tool == "zoombox":
                self.set_tool("select")
            self.selected_annot = None
            self.viewport().update()
        elif k == Qt.Key.Key_Delete or k == Qt.Key.Key_Backspace:
            if self.selected_annot is not None:
                self.delete_selected_annot()
        elif k == Qt.Key.Key_Return or k == Qt.Key.Key_Enter:
            if self.tool == TOOL_CLOUD:
                self.finish_cloud()
        else:
            super().keyPressEvent(e)

    def contextMenuEvent(self, e):
        if self.presentation or not self.context_actions:
            return
        menu = QMenu(self)
        for a in self.context_actions:
            if a is None:
                menu.addSeparator()
            else:
                menu.addAction(a)
        menu.exec(e.globalPos())


    # ====================================================================
    # Markup tool handling
    # ====================================================================
    def _markup_press(self, pos, base):
        hit = self.vp_to_page(pos, nearest=False)
        if hit is None:
            return
        pno, x, y = hit
        if self.tool in TEXT_TOOLS:
            # drag to select text; applied on release
            widx = self._nearest_word(pno, x, y, limit=60)
            if widx is not None:
                self.sel_anchor = (pno, widx)
                self.sel_end = (pno, widx)
                self._drag = dict(base, kind="text_markup")
                self.viewport().update()
            return
        if self.tool == TOOL_NOTE:
            # A comment with nothing in it is no use, so ask for the text
            # first and only place the marker if something was typed.
            from PySide6.QtWidgets import QInputDialog
            text, ok = QInputDialog.getMultiLineText(
                self, "Add Comment", "Comment for page %d:" % (pno + 1), "")
            if ok and text.strip():
                self._add_annot(make(TOOL_NOTE, pno, point=(x, y),
                                     color=annots.DEFAULT_NOTE_COLOR,
                                     text=text.strip()))
            return
        if self.tool == TOOL_SIGNATURE:
            pm = self._sig_pixmap(self.sig_path)
            if pm is None:
                return
            pw, ph = self.ctx.sizes[pno]
            w = min(float(self.sig_width), pw * 0.9)
            h = w * pm.height() / max(1, pm.width())
            x0 = max(0.0, min(pw - w, x - w / 2))
            y0 = max(0.0, min(ph - h, y - h / 2))
            self._add_annot(make(TOOL_SIGNATURE, pno, rect=(x0, y0, x0 + w, y0 + h),
                                 image=self.sig_path))
            self.set_tool(TOOL_SELECT)
            return
        if self.tool == TOOL_DATE:
            from datetime import date
            text = date.today().strftime(self.date_format)
            fs = float(self.text_size)
            self._add_annot(make(TOOL_TYPEWRITER, pno,
                                 rect=(x, y - fs * 0.8, x + 11 * fs, y + fs * 0.9),
                                 text=text, color="black", fontsize=fs))
            self.set_tool(TOOL_SELECT)
            return
        if self.tool == TOOL_BALLOON:
            d = float(self.balloon_size)
            _widen = True
            label = self.pending_balloon_label()
            bw = balloon_width_for(label, d, self.balloon_shape) if _widen else d
            self._add_annot(make(TOOL_BALLOON, pno,
                                 rect=(x - bw / 2, y - d / 2, x + bw / 2, y + d / 2),
                                 text=label,
                                 shape=self.balloon_shape,
                                 color=self.balloon_color,
                                 width=self.annot_width))
            # The typed label is used once; the run then continues from it
            # automatically (type A1, get A2, A3...).
            self.balloon_next = ""
            # Stay on the tool: flag notes come in runs, and Esc exits.
            self.annotationsChanged.emit()
            self.viewport().update()
            return
        if self.tool == TOOL_STAMP:
            w, h = 110, 30
            self._add_annot(make(TOOL_STAMP, pno, rect=(x, y, x + w, y + h),
                                 stamp=self.annot_stamp,
                                 color_rgb=STAMP_COLORS.get(self.annot_stamp, (0.5,)*3)))
            return
        if self.tool == TOOL_PEN:
            self._active_stroke = make(TOOL_PEN, pno,
                                       strokes=[[(x, y)]],
                                       color=self.annot_color,
                                       width=self.annot_width)
            self._drag = dict(base, kind="pen")
            return
        if self.tool == TOOL_CLOUD:
            self._cloud_points.append((x, y, pno))
            self.viewport().update()
            return
        # drag tools: line, arrow, rect, ellipse, typewriter
        self._active_shape = {"kind": self.tool, "page": pno,
                              "p1": (x, y), "p2": (x, y),
                              "rect": (x, y, x, y),
                              "color": self.annot_color, "width": self.annot_width}
        self._drag = dict(base, kind="shape", start_page=(pno, x, y))

    def _markup_move(self, pos):
        d = self._drag
        if d is None:
            return False
        if d.get("kind") == "text_markup":
            self._extend_selection(pos)
            return True
        if d.get("kind") == "pen" and self._active_stroke is not None:
            hit = self.vp_to_page(pos, nearest=True)
            if hit:
                pno, x, y = hit
                if pno == self._active_stroke["page"]:
                    self._active_stroke["strokes"][-1].append((x, y))
                    self.viewport().update()
            return True
        if d.get("kind") == "shape" and self._active_shape is not None:
            hit = self.vp_to_page(pos, nearest=True)
            if hit:
                pno0, x0, y0 = d["start_page"]
                _, x1, y1 = hit
                self._active_shape["p2"] = (x1, y1)
                self._active_shape["rect"] = (min(x0, x1), min(y0, y1),
                                              max(x0, x1), max(y0, y1))
                self.viewport().update()
            return True
        return False

    def _markup_release(self, e):
        d = self._drag
        if d is None:
            return False
        k = d.get("kind")
        if k == "text_markup":
            self._drag = None
            self._autoscroll.stop()
            # apply the text annotation on current selection
            quads = self._selection_quads()
            text_val = self.selected_text().strip()
            if quads:
                a = make(self.tool, min(q[4] for q in quads), quads=[q[:4] for q in quads],
                         color=annots.DEFAULT_HIGHLIGHT_COLOR if self.tool == TOOL_HIGHLIGHT
                         else self.annot_color, text=text_val[:200])
                self._add_annot(a)
            self.clear_selection()
            return True
        if k == "pen":
            self._drag = None
            if self._active_stroke and len(self._active_stroke["strokes"][-1]) > 1:
                self._add_annot(self._active_stroke)
            self._active_stroke = None
            self.viewport().update()
            return True
        if k == "shape":
            self._drag = None
            a = self._active_shape
            self._active_shape = None
            if a is None:
                return True
            x0, y0, x1, y1 = a["rect"]
            if abs(x1 - x0) < 2 and abs(y1 - y0) < 2:
                # near-zero drag; cancel
                self.viewport().update()
                return True
            kind = a["kind"]
            if kind == TOOL_TYPEWRITER:
                item = make(TOOL_TYPEWRITER, a["page"], rect=a["rect"],
                            color=self.annot_color, text="",
                            fontsize=float(self.text_size))
                self._add_annot(item)
                # ask the user for text now
                self._prompt_text(item)
                if not str(item.get("text", "")).strip():
                    # Nothing typed: do not leave an empty box behind, which
                    # would be invisible once the guide border is gone.
                    cmd = DeleteAnnotation(self.ctx.annotations, item)
                    self.ctx.undo.push(cmd)
                    self.annotationsChanged.emit()
                    self.viewport().update()
                    return True
                # ---- 3. back to Select, so the box just made can be moved
                # and resized straight away. Staying on the text tool meant
                # the next drag made ANOTHER box on top of it.
                self.selected_annot = item
                self.set_tool(TOOL_SELECT)
            elif kind in (TOOL_LINE, TOOL_ARROW):
                item = make(kind, a["page"], p1=a["p1"], p2=a["p2"],
                            color=self.annot_color, width=self.annot_width)
                self._add_annot(item)
            else:  # rect, ellipse
                item = make(kind, a["page"], rect=a["rect"],
                            color=self.annot_color, width=self.annot_width)
                self._add_annot(item)
            return True
        return False

    def _selection_quads(self):
        rng = self._sel_range()
        if rng is None:
            return []
        out = []
        for pno in range(rng[0][0], rng[1][0] + 1):
            words = self._sel_slice(pno) or []
            if not words:
                continue
            cur = None; line = None
            for w in words:
                ln = (w[5], w[6])
                if cur is not None and ln == line and abs(w[1] - cur[1]) < 2:
                    cur = [min(cur[0], w[0]), min(cur[1], w[1]), max(cur[2], w[2]), max(cur[3], w[3]), pno]
                else:
                    if cur: out.append(tuple(cur))
                    cur, line = [w[0], w[1], w[2], w[3], pno], ln
            if cur: out.append(tuple(cur))
        return out

    def finish_cloud(self):
        """Called by Enter / double-click / toolbar to close the cloud polygon."""
        if not self._cloud_points or len(self._cloud_points) < 3:
            self._cloud_points = []
            self.viewport().update()
            return
        pno = self._cloud_points[0][2]
        pts = [(x, y) for (x, y, pg) in self._cloud_points if pg == pno]
        self._cloud_points = []
        if len(pts) >= 3:
            self._add_annot(make(TOOL_CLOUD, pno, points=pts,
                                 color=self.annot_color, width=self.annot_width))
        self.viewport().update()

    def cancel_cloud(self):
        self._cloud_points = []
        self.viewport().update()

    def _add_annot(self, item):
        cmd = AddAnnotation(self.ctx.annotations, item)
        self.ctx.undo.push(cmd)
        self.ctx.dirty = True
        self.annotationsChanged.emit()
        self.viewport().update()

    def _prompt_text(self, item):
        # inline dialog for free-text and sticky note
        from PySide6.QtWidgets import QInputDialog
        kind = item.get("kind")
        if kind == TOOL_BALLOON:
            title = "Flag note"
        else:
            title = "Text" if kind == TOOL_TYPEWRITER else "Comment"
        if kind == TOOL_BALLOON:
            # One short label, not a paragraph: a single line box, and the
            # existing value selected so typing replaces it.
            text, ok = QInputDialog.getText(self, title, "Label:",
                                            text=item.get("text", ""))
            text = text.strip()
        else:
            text, ok = QInputDialog.getMultiLineText(self, title, "%s:" % title,
                                                     item.get("text", ""))
        if ok:
            item["text"] = text
            self.ctx.dirty = True
            self.annotationsChanged.emit()
            self.viewport().update()

    def prompt_text_for_selected(self):
        if self.selected_annot is not None:
            self._prompt_text(self.selected_annot)

    def undo_annot(self):
        if self.ctx.undo.can_undo():
            self.ctx.undo.do_undo()
            self.ctx.dirty = True
            self.annotationsChanged.emit()
            self.viewport().update()

    def redo_annot(self):
        if self.ctx.undo.can_redo():
            self.ctx.undo.do_redo()
            self.ctx.dirty = True
            self.annotationsChanged.emit()
            self.viewport().update()

    def delete_selected_annot(self):
        if self.selected_annot is None:
            return
        cmd = DeleteAnnotation(self.ctx.annotations, self.selected_annot)
        self.ctx.undo.push(cmd)
        self.ctx.dirty = True
        self.selected_annot = None
        self.annotationsChanged.emit()
        self.viewport().update()

    def select_annot(self, item):
        self.selected_annot = item
        if item is not None and item.get("page") != self.cur_page:
            self.go_to_page(item["page"], record=False)
        self.viewport().update()

    # ======================================================================
    def scrollContentsBy(self, dx, dy):
        self.viewport().update()
        self._update_current()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.pending_state is not None and self.viewport().width() > 50:
            st, self.pending_state = self.pending_state, None
            self.apply_state(st)
            return
        if self.fit_mode and self.ctx.count:
            a = self._anchor_at(QPointF(self.viewport().width() / 2, 0))
            self.zoom = self._fit_zoom(self.fit_mode)
            self._relayout()
            self._restore_anchor(a, QPointF(self.viewport().width() / 2, 0))
            self.zoomChanged.emit(self.zoom)
        else:
            self._update_scrollbars()
        self._update_current()

    def shutdown(self):
        self.pool.unregister(self.cid)
        self.clear_cache()
