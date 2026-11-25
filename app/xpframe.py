"""Windows XP Luna window frame: blue title bar, rounded top corners,
caption buttons. Drawn by the app so it looks like XP on any Windows version."""
import sys
from PySide6.QtCore import Qt, QRectF, QPointF, QRect, Signal, QEvent
from PySide6.QtGui import (QPainter, QColor, QLinearGradient, QPen, QPainterPath, QRegion,
                           QBrush, QGuiApplication)
from PySide6.QtWidgets import QWidget, QHBoxLayout, QVBoxLayout, QAbstractButton

from .theme import title_font

ACTIVE_TITLE = [(0.0, "#0A5FE6"), (0.04, "#5EA6FA"), (0.1, "#3A86F3"), (0.25, "#0F64EA"),
                (0.6, "#0057E7"), (0.88, "#0151DF"), (1.0, "#0040C8")]
INACTIVE_TITLE = [(0.0, "#7A96DF"), (0.08, "#B6C7F0"), (0.3, "#93AAE8"), (1.0, "#7B94DC")]
BORDER = 4


class CaptionButton(QAbstractButton):
    def __init__(self, kind, parent):
        super().__init__(parent)
        self.kind = kind
        self.setFixedSize(21, 21)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.maximized = False

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        active = self.window().isActiveWindow()
        hover, down = self.underMouse(), self.isDown()
        if self.kind == "close":
            stops = [(0, "#F2A68E"), (0.3, "#E2653F"), (1, "#C1361A")]
            if hover:
                stops = [(0, "#FBC2AE"), (0.3, "#EE7A55"), (1, "#D24726")]
            if down:
                stops = [(0, "#B63A1C"), (1, "#D9603F")]
        else:
            stops = [(0, "#A6C6FF"), (0.3, "#4C88F5"), (1, "#1E55D9")]
            if hover:
                stops = [(0, "#C8DCFF"), (0.3, "#6A9CFA"), (1, "#2A62E2")]
            if down:
                stops = [(0, "#1D49B8"), (1, "#4E83EE")]
        if not active:
            stops = [(0, "#C9D6F4"), (1, "#97ACE6")] if self.kind != "close" else [(0, "#E9B7A6"), (1, "#C98A77")]
        g = QLinearGradient(0, 0, 21, 21)
        for pos, col in stops:
            g.setColorAt(pos, QColor(col))
        r = QRectF(0.5, 0.5, 20, 20)
        p.setPen(QPen(QColor("#FFFFFF"), 1))
        p.setBrush(QBrush(g))
        p.drawRoundedRect(r, 3, 3)
        p.setPen(QPen(QColor("#FFFFFF"), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.SquareCap))
        p.setBrush(Qt.BrushStyle.NoBrush)
        if self.kind == "min":
            p.fillRect(QRectF(5, 13, 7, 3), QColor("#FFFFFF"))
        elif self.kind == "max":
            if self.maximized:
                p.setPen(QPen(QColor("#FFFFFF"), 1))
                p.drawRect(QRectF(8.5, 4.5, 8, 7))
                p.fillRect(QRectF(8.5, 4.5, 8, 2), QColor("#FFFFFF"))
                p.setBrush(QBrush(g))
                p.drawRect(QRectF(4.5, 8.5, 8, 8))
                p.fillRect(QRectF(4.5, 8.5, 8, 2), QColor("#FFFFFF"))
            else:
                p.setPen(QPen(QColor("#FFFFFF"), 1))
                p.drawRect(QRectF(4.5, 4.5, 12, 12))
                p.fillRect(QRectF(4.5, 4.5, 12, 3), QColor("#FFFFFF"))
        else:
            p.setPen(QPen(QColor("#FFFFFF"), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(6, 6), QPointF(15, 15))
            p.drawLine(QPointF(15, 6), QPointF(6, 15))


class TitleBar(QWidget):
    def __init__(self, shell):
        super().__init__(shell)
        self.shell = shell
        self.setFixedHeight(30)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 0, 5, 1)
        lay.setSpacing(2)
        lay.addStretch(1)
        self.btn_min = CaptionButton("min", self)
        self.btn_max = CaptionButton("max", self)
        self.btn_close = CaptionButton("close", self)
        for b in (self.btn_min, self.btn_max):
            lay.addWidget(b)
        lay.addSpacing(2)
        lay.addWidget(self.btn_close)
        self.btn_min.clicked.connect(shell.showMinimized)
        self.btn_max.clicked.connect(shell.toggle_maximized)
        self.btn_close.clicked.connect(shell.close)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        active = self.shell.isActiveWindow()
        w, h = self.width(), self.height()
        g = QLinearGradient(0, 0, 0, h)
        for pos, col in (ACTIVE_TITLE if active else INACTIVE_TITLE):
            g.setColorAt(pos, QColor(col))
        p.fillRect(self.rect(), QBrush(g))
        # soft vertical edge highlights like Luna
        edge = QLinearGradient(0, 0, w, 0)
        edge.setColorAt(0, QColor(255, 255, 255, 40))
        edge.setColorAt(0.02, QColor(255, 255, 255, 0))
        edge.setColorAt(0.98, QColor(0, 0, 0, 0))
        edge.setColorAt(1, QColor(0, 0, 60, 50))
        p.fillRect(self.rect(), QBrush(edge))
        icon = self.shell.windowIcon()
        x = 7
        if not icon.isNull():
            icon.paint(p, QRect(x, (h - 16) // 2, 16, 16))
            x += 21
        p.setFont(title_font(10, True))
        right = self.btn_min.geometry().left() - 6
        tr = QRect(x, 0, max(0, right - x), h - 1)
        text = p.fontMetrics().elidedText(self.shell.windowTitle(), Qt.TextElideMode.ElideRight, tr.width())
        if active:
            p.setPen(QColor("#0A1E7A"))
            p.drawText(tr.translated(1, 1), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)
        p.setPen(QColor("#FFFFFF") if active else QColor("#D8E4F8"))
        p.drawText(tr, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)

    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return
        if e.position().y() < BORDER and not self.shell.maximized:
            self.shell.windowHandle().startSystemResize(Qt.Edge.TopEdge)
            return
        if self.shell.maximized:
            gp = e.globalPosition().toPoint()
            frac = e.position().x() / max(1, self.width())
            self.shell.toggle_maximized()
            g = self.shell.geometry()
            self.shell.move(gp.x() - int(g.width() * frac), gp.y() - int(e.position().y()))
        self.shell.windowHandle().startSystemMove()

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.shell.toggle_maximized()

    def contextMenuEvent(self, e):
        pass


class XPShell(QWidget):
    """Top-level frameless window hosting the QMainWindow."""

    def __init__(self, main_window):
        super().__init__(None, Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowSystemMenuHint | Qt.WindowType.WindowMinMaxButtonsHint)
        self.main = main_window
        self.maximized = False
        self.fullscreen = False
        self._normal_geo = None
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.layout_ = QVBoxLayout(self)
        self.layout_.setContentsMargins(BORDER, 0, BORDER, BORDER)
        self.layout_.setSpacing(0)
        self.titlebar = TitleBar(self)
        self.layout_.addWidget(self.titlebar)
        main_window.setWindowFlags(Qt.WindowType.Widget)
        main_window.setParent(self)
        self.layout_.addWidget(main_window, 1)
        self.setWindowTitle(main_window.windowTitle())
        self.setWindowIcon(main_window.windowIcon())
        main_window.windowTitleChanged.connect(self.setWindowTitle)
        self.windowTitleChanged.connect(lambda _: self.titlebar.update())

    # ---- state ---------------------------------------------------------------
    def toggle_maximized(self):
        if self.fullscreen:
            return
        if self.maximized:
            self.maximized = False
            self.layout_.setContentsMargins(BORDER, 0, BORDER, BORDER)
            if self._normal_geo is not None:
                self.setGeometry(self._normal_geo)
        else:
            self._normal_geo = self.geometry()
            self.maximized = True
            self.layout_.setContentsMargins(0, 0, 0, 0)
            screen = self.screen() or QGuiApplication.primaryScreen()
            self.setGeometry(screen.availableGeometry())
        self.titlebar.btn_max.maximized = self.maximized
        self.titlebar.btn_max.update()
        self._update_mask()

    def set_maximized_state(self, on):
        if on != self.maximized:
            self.toggle_maximized()

    def toggle_fullscreen(self):
        if self.fullscreen:
            self.fullscreen = False
            self.titlebar.show()
            self.showNormal()
            if self._fs_geo is not None:
                self.setGeometry(self._fs_geo)
            m = 0 if self.maximized else BORDER
            self.layout_.setContentsMargins(m, 0, m, m)
        else:
            self._fs_geo = self.geometry()
            self.fullscreen = True
            self.titlebar.hide()
            self.layout_.setContentsMargins(0, 0, 0, 0)
            self.showFullScreen()
        self._update_mask()
        return self.fullscreen

    # ---- painting / shape ----------------------------------------------------
    def paintEvent(self, e):
        p = QPainter(self)
        active = self.isActiveWindow()
        p.fillRect(self.rect(), QColor("#0838C8" if active else "#7A92DB"))
        w, h = self.width(), self.height()
        inner = QColor("#1A63EC" if active else "#9CB0E6")
        p.setPen(QPen(inner, 1))
        p.drawLine(BORDER - 1, 30, BORDER - 1, h - BORDER)
        p.drawLine(w - BORDER, 30, w - BORDER, h - BORDER)
        p.drawLine(BORDER - 1, h - BORDER, w - BORDER, h - BORDER)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._update_mask()

    def _update_mask(self):
        if self.maximized or self.fullscreen:
            self.clearMask()
            return
        w, h, r = self.width(), self.height(), 7
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, w, h), r, r)
        path.addRect(QRectF(0, r, w, h - r))
        path.setFillRule(Qt.FillRule.WindingFill)
        self.setMask(QRegion(path.simplified().toFillPolygon().toPolygon()))

    def changeEvent(self, e):
        if e.type() == QEvent.Type.ActivationChange:
            self.update()
            self.titlebar.update()
            for b in (self.titlebar.btn_min, self.titlebar.btn_max, self.titlebar.btn_close):
                b.update()
        super().changeEvent(e)

    # ---- resizing from the blue border ---------------------------------------
    def _edges(self, pos):
        if self.maximized or self.fullscreen:
            return Qt.Edge(0)
        x, y, w, h, m = pos.x(), pos.y(), self.width(), self.height(), BORDER + 4
        edges = Qt.Edge(0)
        if x < m:
            edges |= Qt.Edge.LeftEdge
        if x > w - m:
            edges |= Qt.Edge.RightEdge
        if y > h - m:
            edges |= Qt.Edge.BottomEdge
        if y < BORDER:
            edges |= Qt.Edge.TopEdge
        return edges

    def mouseMoveEvent(self, e):
        edges = self._edges(e.position().toPoint())
        L, R, T, B = Qt.Edge.LeftEdge, Qt.Edge.RightEdge, Qt.Edge.TopEdge, Qt.Edge.BottomEdge
        if edges in (L | T, R | B):
            self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        elif edges in (R | T, L | B):
            self.setCursor(Qt.CursorShape.SizeBDiagCursor)
        elif edges in (L, R):
            self.setCursor(Qt.CursorShape.SizeHorCursor)
        elif edges in (T, B):
            self.setCursor(Qt.CursorShape.SizeVerCursor)
        else:
            self.unsetCursor()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            edges = self._edges(e.position().toPoint())
            if edges != Qt.Edge(0):
                self.windowHandle().startSystemResize(edges)

    def closeEvent(self, e):
        if self.main.shutdown():
            e.accept()
        else:
            e.ignore()
