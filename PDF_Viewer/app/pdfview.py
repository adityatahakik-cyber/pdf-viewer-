"""The page area: layout, zoom, tiled rendering, text selection, links, search hits."""
import math
import bisect
from collections import OrderedDict

from PySide6.QtCore import Qt, Signal, QRectF, QPointF, QRect, QPoint, QSize, QTimer, QUrl
from PySide6.QtGui import QPainter, QColor, QPixmap, QImage, QPen, QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QAbstractScrollArea, QFrame, QRubberBand, QToolTip, QMenu

from .pool import PRIO_VISIBLE, PRIO_BACKGROUND

TILE = 512
PREVIEW_PX = 640
TILE_MEMORY = 384 * 1024 * 1024
ZOOM_STEPS = [0.0833, 0.125, 0.25, 0.3333, 0.5, 0.6667, 0.75, 1.0, 1.25, 1.5, 2.0, 3.0,
              4.0, 6.0, 8.0, 12.0, 16.0, 24.0, 32.0, 64.0]
ZMIN, ZMAX = 0.05, 64.0
SEL_FILL = QColor(49, 106, 197, 95)
HIT_FILL = QColor(255, 214, 0, 110)
HIT_CUR = QColor(255, 140, 0, 150)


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

    def __init__(self, ctx, pool, presentation=False, parent=None):
        super().__init__(parent)
        self.ctx, self.pool, self.presentation = ctx, pool, presentation
        self.cid = pool.register(self)
        self.zoom = 1.0
        self.fit_mode = "page" if presentation else "width"
        self.mode = "single" if presentation else "continuous"
        self.rot = 0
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
        self._drag = None
        self._rubber = None
        self._last_mouse = None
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
            return [list(range(i, min(i + 2, n))) for i in range(0, n, 2)]
        return [[i] for i in range(n)]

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
            first = self.cur_page - self.cur_page % 2
            row = [p for p in (first, first + 1) if p < self.ctx.count]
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
        self.pageChanged.emit(pno)
        self.viewport().update()

    def step_page(self, d):
        step = 2 if self.mode == "facing" else 1
        base = self.cur_page - self.cur_page % 2 if self.mode == "facing" else self.cur_page
        self.go_to_page(base + d * step, record=False)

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
            self._paint_overlays(p, pno, pr)
        tile_jobs.sort(key=lambda t: t[0])
        visible_jobs = preview_jobs + [(k, j) for _, k, j in tile_jobs]
        bg = []
        if vis:
            for q in (vis[0] - 1, vis[-1] + 1, vis[-1] + 2):
                if 0 <= q < self.ctx.count and ("p", q, self.rot) not in self.previews:
                    bg.append(self._preview_job(q))
        self._send(PRIO_VISIBLE, visible_jobs)
        self._send(PRIO_BACKGROUND, bg)
        if self._rubber is None and self._drag and self._drag.get("kind") == "zoombox":
            pass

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
        cur = {"hand": Qt.CursorShape.OpenHandCursor, "zoombox": Qt.CursorShape.CrossCursor}.get(
            self.tool, Qt.CursorShape.ArrowCursor)
        self.viewport().setCursor(cur)

    def _link_at(self, hit):
        if hit is None:
            return None
        pno, x, y = hit
        for rect, ln in self.ctx.links(pno):
            if rect[0] <= x <= rect[2] and rect[1] <= y <= rect[3]:
                return ln
        return None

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
        if self.tool == "zoombox":
            self._drag = dict(base, kind="zoombox")
            self._rubber = QRubberBand(QRubberBand.Shape.Rectangle, self.viewport())
            self._rubber.setGeometry(QRect(pos.toPoint(), QSize()))
            self._rubber.show()
            return
        hit = self.vp_to_page(pos)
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

    def mouseMoveEvent(self, e):
        pos = e.position()
        self._last_mouse = pos
        hit = self.vp_to_page(pos)
        if hit:
            self.cursorInfo.emit((hit[0], hit[1] * 25.4 / 72, hit[2] * 25.4 / 72))
        else:
            self.cursorInfo.emit(None)
        d = self._drag
        if d is None:
            if self.presentation:
                return
            link = self._link_at(hit)
            if link:
                self.viewport().setCursor(Qt.CursorShape.PointingHandCursor)
                tip = link.get("uri") or ("Go to page %d" % (link["page"] + 1) if link.get("page", -1) >= 0 else "")
                if tip:
                    QToolTip.showText(e.globalPosition().toPoint(), tip, self.viewport())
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
        elif d["kind"] == "zoombox":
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
        d, self._drag = self._drag, None
        self._autoscroll.stop()
        if self.presentation or d is None:
            return
        pos = e.position()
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
        if self.presentation or self.tool != "select":
            return super().mouseDoubleClickEvent(e)
        hit = self.vp_to_page(e.position())
        if hit:
            idx = self._nearest_word(hit[0], hit[1], hit[2], limit=10)
            if idx is not None:
                self.sel_anchor = self.sel_end = (hit[0], idx)
                self.selectionChanged.emit(True)
                self.viewport().update()

    def leaveEvent(self, e):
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
            if self.tool == "zoombox":
                self.set_tool("select")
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
