"""Toolbar icons painted in code, in the Windows XP style (no image files)."""
from functools import lru_cache

from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import (QIcon, QPixmap, QPainter, QColor, QPen, QBrush, QPainterPath,
                           QLinearGradient, QRadialGradient, QPolygonF, QFont)


def C(h):
    return QColor(h)


def lin(x1, y1, x2, y2, *stops):
    g = QLinearGradient(x1, y1, x2, y2)
    for pos, col in stops:
        g.setColorAt(pos, C(col))
    return QBrush(g)


def rad(cx, cy, r, *stops, fx=None, fy=None):
    g = QRadialGradient(cx, cy, r, cx if fx is None else fx, cy if fy is None else fy)
    for pos, col in stops:
        g.setColorAt(pos, C(col))
    return QBrush(g)


def poly(*pts):
    return QPolygonF([QPointF(x, y) for x, y in pts])


def pen(col, w=1.0, cap=Qt.PenCapStyle.RoundCap):
    p = QPen(C(col), w)
    p.setCapStyle(cap)
    p.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return p


# ---- shared shapes (24 x 24 design grid) --------------------------------------
def page(p, x, y, w, h, fold=4):
    path = QPainterPath()
    path.moveTo(x, y)
    path.lineTo(x + w - fold, y)
    path.lineTo(x + w, y + fold)
    path.lineTo(x + w, y + h)
    path.lineTo(x, y + h)
    path.closeSubpath()
    p.setPen(pen("#7A7A7A", 1))
    p.setBrush(lin(x, y, x + w, y + h, (0, "#FFFFFF"), (1, "#E4E4E4")))
    p.drawPath(path)
    p.setBrush(C("#D4D4D4"))
    p.drawPolygon(poly((x + w - fold, y), (x + w - fold, y + fold), (x + w, y + fold)))


def text_lines(p, x, y, w, n, step=2.5):
    p.setPen(pen("#9AA6B8", 1, Qt.PenCapStyle.FlatCap))
    for i in range(n):
        ww = w if i % 3 != 2 else w * 0.6
        p.drawLine(QPointF(x, y + i * step), QPointF(x + ww, y + i * step))


def orb(p, x, y, d, light, mid, dark, border):
    p.setPen(pen(border, 1))
    p.setBrush(rad(x + d * 0.38, y + d * 0.3, d * 0.75, (0, light), (0.55, mid), (1, dark)))
    p.drawEllipse(QRectF(x, y, d, d))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(255, 255, 255, 95))
    p.drawEllipse(QRectF(x + d * 0.2, y + d * 0.08, d * 0.6, d * 0.35))


def arrow_in_orb(p, angle):
    p.save()
    p.translate(12, 12)
    p.rotate(angle)
    p.setPen(pen("#FFFFFF", 0.6))
    p.setBrush(C("#FFFFFF"))
    p.drawPolygon(poly((-6, 0), (0, -6), (0, -2.4), (6, -2.4), (6, 2.4), (0, 2.4), (0, 6)))
    p.restore()


def magnifier(p, cx=10, cy=10, r=6.5):
    p.setPen(pen("#3B3B3B", 4))
    p.drawLine(QPointF(cx + r * 0.7, cy + r * 0.7), QPointF(21.5, 21.5))
    p.setPen(pen("#7E5A2E", 2.2))
    p.drawLine(QPointF(cx + r * 0.95, cy + r * 0.95), QPointF(21, 21))
    p.setPen(pen("#8394AC", 1.8))
    p.setBrush(rad(cx - 2, cy - 2, r * 1.6, (0, "#FFFFFF"), (0.6, "#D9E8FA"), (1, "#9EC1EE")))
    p.drawEllipse(QPointF(cx, cy), r, r)


# ---- icon painters --------------------------------------------------------------
def d_open(p):
    back = QPainterPath()
    back.moveTo(2, 5.5); back.lineTo(8.5, 5.5); back.lineTo(10.5, 7.5); back.lineTo(20.5, 7.5)
    back.lineTo(20.5, 19.5); back.lineTo(2, 19.5); back.closeSubpath()
    p.setPen(pen("#A87A23", 1))
    p.setBrush(lin(0, 5, 0, 20, (0, "#F7DE96"), (1, "#D9A441")))
    p.drawPath(back)
    p.setBrush(lin(0, 10, 0, 20, (0, "#FFF4C4"), (0.5, "#FBD66B"), (1, "#EDB23C")))
    p.drawPolygon(poly((2, 19.5), (5.5, 10.5), (23, 10.5), (19.5, 19.5)))


def d_print(p):
    p.setPen(pen("#808080", 1))
    p.setBrush(C("#FFFFFF"))
    p.drawRect(QRectF(6.5, 2.5, 11, 8))
    text_lines(p, 8, 5, 7, 2)
    p.setPen(pen("#5E5E5E", 1))
    p.setBrush(lin(0, 9, 0, 18, (0, "#F4F4F4"), (0.5, "#CFCFCF"), (1, "#9C9C9C")))
    p.drawRoundedRect(QRectF(1.5, 9.5, 21, 9), 2, 2)
    p.setPen(pen("#3A3A3A", 1.4, Qt.PenCapStyle.FlatCap))
    p.drawLine(QPointF(5, 15), QPointF(19, 15))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(C("#38C238"))
    p.drawEllipse(QPointF(18.5, 12), 1.1, 1.1)
    p.setPen(pen("#808080", 1))
    p.setBrush(C("#FFFFFF"))
    p.drawRect(QRectF(5.5, 15.5, 13, 6))
    text_lines(p, 7, 17.5, 9, 2, 2)


def green_orb(angle):
    def d(p):
        orb(p, 1.5, 1.5, 21, "#C9F5A8", "#4FC132", "#23861A", "#1F6E16")
        arrow_in_orb(p, angle)
    return d


def blue_orb(angle):
    def d(p):
        orb(p, 1.5, 1.5, 21, "#C3DAFF", "#3C7FEA", "#1847B8", "#173E96")
        arrow_in_orb(p, angle)
    return d


def d_zoom(sign):
    def d(p):
        magnifier(p)
        p.setPen(pen("#1F4FB8", 2.2, Qt.PenCapStyle.FlatCap))
        p.drawLine(QPointF(6.5, 10), QPointF(13.5, 10))
        if sign == "+":
            p.drawLine(QPointF(10, 6.5), QPointF(10, 13.5))
    return d


def d_search(p):
    magnifier(p)


def d_zoombox(p):
    pn = pen("#1F4FB8", 1.2, Qt.PenCapStyle.FlatCap)
    pn.setStyle(Qt.PenStyle.DashLine)
    p.setPen(pn)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRect(QRectF(1.5, 1.5, 15, 12))
    magnifier(p, 13, 13, 5)


def blue_arrow(p, x1, y1, x2, y2, head=3.2):
    import math
    p.setPen(pen("#1C58CF", 2))
    p.drawLine(QPointF(x1, y1), QPointF(x2, y2))
    ang = math.atan2(y2 - y1, x2 - x1)
    p.setPen(pen("#1C58CF", 1))
    p.setBrush(C("#1C58CF"))
    a1, a2 = ang + 2.5, ang - 2.5
    p.drawPolygon(poly((x2 + math.cos(ang) * 1.2, y2 + math.sin(ang) * 1.2),
                       (x2 + math.cos(a1) * head, y2 + math.sin(a1) * head),
                       (x2 + math.cos(a2) * head, y2 + math.sin(a2) * head)))


def d_fit_width(p):
    page(p, 6, 2.5, 12, 19)
    text_lines(p, 8, 7, 8, 5)
    blue_arrow(p, 12, 16, 21.5, 16)
    blue_arrow(p, 12, 16, 2.5, 16)


def d_fit_page(p):
    page(p, 6, 4, 12, 16)
    text_lines(p, 8, 8, 8, 4)
    for x1, y1, x2, y2 in ((6.5, 6, 2.5, 2), (17.5, 6, 21.5, 2), (6.5, 18, 2.5, 22), (17.5, 18, 21.5, 22)):
        blue_arrow(p, x1, y1, x2, y2, 2.6)


def d_actual(p):
    page(p, 4, 2.5, 16, 19)
    p.setPen(C("#1C58CF"))
    f = QFont("Tahoma")
    f.setPixelSize(8)
    f.setBold(True)
    p.setFont(f)
    p.drawText(QRectF(4, 8, 16, 10), Qt.AlignmentFlag.AlignCenter, "1:1")


def d_hand(p):
    """An open hand in the flat emoji style, matching Noto's raised hand.

    One silhouette in flat amber with short interior lines marking the
    fingers, rather than four separately outlined shapes - that is what
    makes an emoji hand read as a hand at 22px instead of as a bundle of
    rounded sticks.
    """
    fill = C("#FFCA28")
    edge = pen("#B55E19", 0.85, Qt.PenCapStyle.RoundCap)
    inner = pen("#E09A1E", 0.8, Qt.PenCapStyle.RoundCap)

    body = QPainterPath()
    # four fingers across the top, as one scalloped silhouette
    body.moveTo(5.0, 14.8)
    body.cubicTo(5.0, 9.0, 5.3, 4.0, 7.3, 4.0)       # index, tallest at left
    body.cubicTo(9.3, 4.0, 9.1, 8.6, 9.1, 11.4)
    body.lineTo(9.3, 2.4)
    body.cubicTo(9.3, 0.9, 12.2, 0.9, 12.2, 2.4)     # middle finger
    body.lineTo(12.3, 11.2)
    body.lineTo(12.5, 3.2)
    body.cubicTo(12.5, 1.7, 15.3, 1.7, 15.3, 3.2)    # ring finger
    body.lineTo(15.4, 11.6)
    body.lineTo(15.7, 5.8)
    body.cubicTo(15.7, 4.4, 18.2, 4.4, 18.2, 5.8)    # little finger
    body.lineTo(18.3, 13.2)
    # thumb sweeping down to the right, as on the emoji
    body.cubicTo(19.5, 11.9, 21.5, 12.5, 21.3, 14.2)
    body.cubicTo(21.1, 15.9, 18.5, 17.3, 17.3, 18.6)
    # palm and wrist
    body.cubicTo(15.7, 20.4, 14.1, 21.6, 11.6, 21.6)
    body.cubicTo(7.4, 21.6, 5.0, 18.8, 5.0, 14.8)
    body.closeSubpath()
    p.setPen(edge)
    p.setBrush(fill)
    p.drawPath(body)

    # the interior lines that separate the fingers
    p.setPen(inner)
    p.setBrush(Qt.BrushStyle.NoBrush)
    for x0, y0, y1 in ((9.2, 6.2, 12.2),
                       (12.4, 4.6, 12.2),
                       (15.5, 7.0, 12.4)):
        seg = QPainterPath()
        seg.moveTo(x0, y0)
        seg.lineTo(x0, y1)
        p.drawPath(seg)

    # the crease at the base of the thumb
    crease = QPainterPath()
    crease.moveTo(16.8, 18.2)
    crease.cubicTo(14.6, 17.0, 12.4, 15.0, 11.8, 12.6)
    p.drawPath(crease)


def d_balloon(p):
    """A numbered flag note: a leader line up to a circled number."""
    p.setPen(pen("#C62828", 1.4, Qt.PenCapStyle.RoundCap))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawLine(QPointF(4.5, 20.5), QPointF(10.5, 13.5))
    p.setPen(pen("#C62828", 1.5))
    p.setBrush(C("#FFFFFF"))
    p.drawEllipse(QRectF(9.0, 3.0, 12.4, 12.4))
    p.setPen(pen("#C62828", 1.0))
    f = p.font()
    f.setPointSizeF(7.6)
    f.setBold(True)
    p.setFont(f)
    p.drawText(QRectF(9.0, 3.0, 12.4, 12.4), Qt.AlignmentFlag.AlignCenter, "1")


def d_select(p):
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(C("#316AC5"))
    p.drawRect(QRectF(2, 9, 12, 4))
    text_lines(p, 2, 5, 16, 1)
    text_lines(p, 2, 16, 16, 2, 3)
    p.setPen(pen("#000000", 1.2, Qt.PenCapStyle.FlatCap))
    p.drawLine(QPointF(18, 4), QPointF(18, 20))
    p.drawLine(QPointF(15.5, 3.5), QPointF(20.5, 3.5))
    p.drawLine(QPointF(15.5, 20.5), QPointF(20.5, 20.5))


def d_rotate(cw):
    def d(p):
        page(p, 8, 7, 8, 10, 2.5)
        p.save()
        if not cw:
            p.translate(24, 0)
            p.scale(-1, 1)
        path = QPainterPath()
        path.arcMoveTo(QRectF(2.5, 2.5, 19, 19), 150)
        path.arcTo(QRectF(2.5, 2.5, 19, 19), 150, -240)
        p.setPen(pen("#1C58CF", 2.2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        end = path.currentPosition()
        p.setPen(pen("#1C58CF", 1))
        p.setBrush(C("#1C58CF"))
        p.drawPolygon(poly((end.x() - 4.5, end.y() - 0.5), (end.x() + 2.5, end.y() - 1.5), (end.x() - 1, end.y() + 4.5)))
        p.restore()
    return d


def d_sidebar(p):
    p.setPen(pen("#2C5AA8", 1))
    p.setBrush(C("#FFFFFF"))
    p.drawRect(QRectF(2.5, 3.5, 19, 17))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(lin(0, 3, 0, 7, (0, "#3D8AF7"), (1, "#0F4FD6")))
    p.drawRect(QRectF(3, 4, 18, 3))
    p.setBrush(lin(3, 0, 9, 0, (0, "#7BA2E7"), (1, "#6375D6")))
    p.drawRect(QRectF(3, 7, 6.5, 13))
    text_lines(p, 11.5, 10, 8, 4)


def d_fullscreen(p):
    p.setPen(pen("#4A4A4A", 1))
    p.setBrush(lin(0, 2, 0, 18, (0, "#E8E8E8"), (1, "#A8A8A8")))
    p.drawRoundedRect(QRectF(1.5, 2.5, 21, 15), 1.5, 1.5)
    p.setBrush(lin(0, 4, 0, 16, (0, "#5FA2FF"), (1, "#0B46C8")))
    p.drawRect(QRectF(3.5, 4.5, 17, 11))
    p.setPen(pen("#6A6A6A", 1))
    p.setBrush(C("#BDBDBD"))
    p.drawPolygon(poly((9, 17.5), (15, 17.5), (16.5, 21.5), (7.5, 21.5)))
    p.setPen(pen("#FFFFFF", 1.4))
    for x, y, dx, dy in ((5.5, 6.5, 1, 1), (18.5, 6.5, -1, 1), (5.5, 13.5, 1, -1), (18.5, 13.5, -1, -1)):
        p.drawLine(QPointF(x, y), QPointF(x + 2.8 * dx, y))
        p.drawLine(QPointF(x, y), QPointF(x, y + 2.2 * dy))


def d_present(p):
    p.setPen(pen("#555555", 1.2))
    p.drawLine(QPointF(12, 17), QPointF(12, 22))
    p.drawLine(QPointF(12, 17), QPointF(7, 22))
    p.drawLine(QPointF(12, 17), QPointF(17, 22))
    p.setPen(pen("#6A6A6A", 1))
    p.setBrush(C("#FFFFFF"))
    p.drawRect(QRectF(2.5, 3.5, 19, 13))
    p.setPen(pen("#808080", 2, Qt.PenCapStyle.FlatCap))
    p.drawLine(QPointF(1.5, 3), QPointF(22.5, 3))
    p.setPen(Qt.PenStyle.NoPen)
    for i, (h, col) in enumerate(((5, "#3C7FEA"), (8, "#4FC132"), (3.5, "#E8A33B"))):
        p.setBrush(C(col))
        p.drawRect(QRectF(6 + i * 4.5, 14.5 - h, 3, h))


def d_single(p):
    page(p, 6, 3, 12, 18)
    text_lines(p, 8, 8, 8, 5)


def d_continuous(p):
    page(p, 6, 0.5, 12, 11, 3)
    page(p, 6, 12.5, 12, 11, 3)


def d_facing(p):
    page(p, 1.5, 4, 10, 15, 3)
    page(p, 12.5, 4, 10, 15, 3)


def d_info(p):
    orb(p, 1.5, 1.5, 21, "#C3DAFF", "#3C7FEA", "#1847B8", "#173E96")
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(C("#FFFFFF"))
    p.drawEllipse(QPointF(12, 7.3), 1.7, 1.7)
    p.drawRoundedRect(QRectF(10.4, 10, 3.2, 8.5), 1, 1)


def d_reload(p):
    for start in (60, 240):
        path = QPainterPath()
        path.arcMoveTo(QRectF(3, 3, 18, 18), start)
        path.arcTo(QRectF(3, 3, 18, 18), start, 140)
        p.setPen(pen("#23861A", 2.6))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        e = path.currentPosition()
        p.save()
        p.translate(e)
        p.rotate(-(start + 140) + 180)
        p.setPen(pen("#23861A", 1))
        p.setBrush(C("#2FA022"))
        p.drawPolygon(poly((-3.5, 0), (3.5, 0), (0, -4)))
        p.restore()


def d_copy(p):
    page(p, 3, 2, 11, 14, 3)
    page(p, 9, 8, 11, 14, 3)
    text_lines(p, 11, 13, 6, 3)


def d_close(p):
    p.setPen(pen("#B52A1C", 3.2))
    p.drawLine(QPointF(6, 6), QPointF(18, 18))
    p.drawLine(QPointF(18, 6), QPointF(6, 18))


def d_app(p):
    path = QPainterPath()
    path.moveTo(4, 1.5); path.lineTo(15, 1.5); path.lineTo(20.5, 7); path.lineTo(20.5, 22.5)
    path.lineTo(4, 22.5); path.closeSubpath()
    p.setPen(pen("#6E6E6E", 0.8))
    p.setBrush(lin(4, 1, 20, 22, (0, "#FFFFFF"), (1, "#E3E3E3")))
    p.drawPath(path)
    p.setBrush(C("#CFCFCF"))
    p.drawPolygon(poly((15, 1.5), (15, 7), (20.5, 7)))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(lin(0, 12, 0, 20, (0, "#F0453A"), (1, "#B3140C")))
    p.drawRoundedRect(QRectF(1.5, 12.5, 17, 8), 1.5, 1.5)
    p.setPen(C("#FFFFFF"))
    f = QFont("Tahoma")
    f.setPixelSize(7)
    f.setBold(True)
    p.setFont(f)
    p.drawText(QRectF(1.5, 12.5, 17, 8), Qt.AlignmentFlag.AlignCenter, "PDF")
    p.setPen(pen("#9AA6B8", 0.9, Qt.PenCapStyle.FlatCap))
    for y in (5, 7.5, 10):
        p.drawLine(QPointF(7, y), QPointF(13 if y == 5 else 17.5, y))


PAINTERS = {
    "open": d_open, "print": d_print,
    "back": green_orb(0), "forward": green_orb(180),
    "prev_page": blue_orb(90), "next_page": blue_orb(-90),
    "zoom_in": d_zoom("+"), "zoom_out": d_zoom("-"), "search": d_search, "zoom_box": d_zoombox,
    "fit_width": d_fit_width, "fit_page": d_fit_page, "actual": d_actual,
    "hand": d_hand, "select": d_select,
    "rotate_cw": d_rotate(True), "rotate_ccw": d_rotate(False),
    "sidebar": d_sidebar, "fullscreen": d_fullscreen, "present": d_present,
    "single": d_single, "continuous": d_continuous, "facing": d_facing,
    "info": d_info, "reload": d_reload, "copy": d_copy, "close": d_close, "app": d_app,
}


def pixmap(name, px):
    pm = QPixmap(px, px)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    p.scale(px / 24.0, px / 24.0)
    PAINTERS[name](p)
    p.end()
    return pm


@lru_cache(maxsize=None)
def icon(name):
    ic = QIcon()
    for px in (16, 24, 32, 48, 64, 128, 256) if name == "app" else (16, 24, 32, 48):
        ic.addPixmap(pixmap(name, px))
    return ic


# ========================================================================
# Markup-tool icons (Phase 2)
# ========================================================================
def _marker_tip(p, col):
    """Common marker body for highlight/underline/strike icons."""
    path = QPainterPath()
    path.moveTo(5, 17); path.lineTo(2, 20); path.lineTo(2, 22); path.lineTo(4, 22)
    path.lineTo(7, 19); path.closeSubpath()
    p.setPen(pen("#333333", 0.8))
    p.setBrush(C("#F7E6B5"))
    p.drawPath(path)
    p.setPen(pen("#333333", 0.6))
    p.setBrush(lin(10, 2, 20, 15, (0, "#CFCFCF"), (1, "#8B8B8B")))
    path2 = QPainterPath()
    path2.moveTo(7, 19); path2.lineTo(18, 7); path2.lineTo(22, 10); path2.lineTo(11, 22)
    path2.closeSubpath()
    p.drawPath(path2)
    p.setBrush(C(col))
    p.drawPolygon(poly((5, 17), (2, 20), (4, 22), (7, 19)))


def d_highlight(p):
    _marker_tip(p, "#F7D738")
    p.setPen(pen("#333333", 0.8))
    p.setBrush(C("#FBE55A"))
    p.drawRect(QRectF(3, 23.3, 18, 0.7))


def d_underline(p):
    f = QFont("Tahoma"); f.setPixelSize(13); f.setBold(True)
    p.setFont(f); p.setPen(C("#1C1C1C"))
    p.drawText(QRectF(3, 2, 18, 15), Qt.AlignmentFlag.AlignCenter, "U")
    p.setPen(pen("#1C58CF", 2.2, Qt.PenCapStyle.FlatCap))
    p.drawLine(QPointF(5, 20), QPointF(19, 20))


def d_strike(p):
    f = QFont("Tahoma"); f.setPixelSize(13); f.setBold(True)
    p.setFont(f); p.setPen(C("#1C1C1C"))
    p.drawText(QRectF(3, 4, 18, 15), Qt.AlignmentFlag.AlignCenter, "S")
    p.setPen(pen("#B52A1C", 2.2, Qt.PenCapStyle.FlatCap))
    p.drawLine(QPointF(4, 12.5), QPointF(20, 12.5))


def d_note(p):
    p.setPen(pen("#AF8A1E", 1))
    p.setBrush(lin(0, 2, 0, 20, (0, "#FFF08A"), (1, "#F5C73A")))
    p.drawRoundedRect(QRectF(3, 3, 17, 15), 1.5, 1.5)
    p.setPen(pen("#9A7918", 0.9, Qt.PenCapStyle.FlatCap))
    for y in (7, 10, 13):
        p.drawLine(QPointF(6, y), QPointF(17, y))
    # dog-ear fold
    p.setPen(pen("#AF8A1E", 1))
    p.setBrush(C("#F5C73A"))
    p.drawPolygon(poly((14, 18), (20, 18), (20, 24), (14, 24), (14, 20)))


def d_typewriter(p):
    f = QFont("Courier"); f.setPixelSize(14); f.setBold(True)
    p.setFont(f); p.setPen(C("#1C1C1C"))
    p.drawText(QRectF(3, 4, 18, 14), Qt.AlignmentFlag.AlignCenter, "T")
    p.setPen(pen("#1C1C1C", 1.3, Qt.PenCapStyle.FlatCap))
    p.drawLine(QPointF(7, 20), QPointF(17, 20))
    p.drawLine(QPointF(7, 20), QPointF(7, 22))
    p.drawLine(QPointF(17, 20), QPointF(17, 22))


def d_pen(p):
    p.setPen(pen("#333333", 0.8))
    p.setBrush(lin(2, 2, 20, 20, (0, "#E8E8E8"), (1, "#8C8C8C")))
    path = QPainterPath()
    path.moveTo(16, 3); path.lineTo(22, 9); path.lineTo(9, 22); path.lineTo(3, 22)
    path.lineTo(3, 16); path.closeSubpath()
    p.drawPath(path)
    p.setBrush(C("#C82A2A"))
    p.drawPolygon(poly((3, 22), (3, 18), (7, 22)))
    p.setPen(pen("#333333", 0.8))
    p.setBrush(C("#4A7FD8"))
    p.drawPolygon(poly((14, 5), (19, 10), (15, 14), (10, 9)))


def d_line(p):
    p.setPen(pen("#1C1C1C", 2.2, Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(4, 20), QPointF(20, 4))


def d_arrow(p):
    import math
    p.setPen(pen("#1C58CF", 2.2, Qt.PenCapStyle.FlatCap))
    p.drawLine(QPointF(4, 20), QPointF(18, 6))
    p.setBrush(C("#1C58CF"))
    ang = math.atan2(-14, 14)
    for a in (ang + 2.5, ang - 2.5):
        p.drawLine(QPointF(18, 6), QPointF(18 + math.cos(a) * 5, 6 + math.sin(a) * 5))


def d_rect_shape(p):
    p.setPen(pen("#1C1C1C", 1.8))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRect(QRectF(3.5, 5.5, 17, 13))


def d_ellipse(p):
    p.setPen(pen("#1C1C1C", 1.8))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QRectF(3, 5, 18, 14))


def d_cloud(p):
    p.setPen(pen("#B52A1C", 1.6))
    p.setBrush(Qt.BrushStyle.NoBrush)
    path = QPainterPath()
    path.moveTo(4, 14)
    path.cubicTo(1, 12, 3, 7, 7, 8)
    path.cubicTo(7, 4, 13, 3, 14, 7)
    path.cubicTo(17, 4, 22, 6, 21, 10)
    path.cubicTo(24, 12, 22, 17, 18, 16)
    path.cubicTo(17, 20, 10, 20, 9, 17)
    path.cubicTo(5, 19, 2, 17, 4, 14)
    path.closeSubpath()
    p.drawPath(path)


def d_stamp(p):
    p.setPen(pen("#1C1C1C", 0.8))
    p.setBrush(lin(0, 10, 0, 22, (0, "#E8E8E8"), (1, "#9C9C9C")))
    p.drawRoundedRect(QRectF(5.5, 9.5, 13, 9), 1, 1)
    p.setPen(pen("#1C1C1C", 1.5))
    p.drawLine(QPointF(12, 9.5), QPointF(12, 5))
    p.drawLine(QPointF(10.5, 5), QPointF(13.5, 5))
    # stamp impression
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(C("#C82A2A"))
    p.drawRoundedRect(QRectF(3, 19, 18, 3.5), 1, 1)


def _curved_arrow(p, mirror=False):
    """A flat arc with a head on the end it points to.

    Undo points back to the left, redo forward to the right, and the two are
    mirror images so the pair reads at a glance.
    """
    p.save()
    if mirror:
        p.translate(24, 0)
        p.scale(-1, 1)
    p.setPen(pen("#1C58CF", 2.3, Qt.PenCapStyle.RoundCap))
    p.setBrush(Qt.BrushStyle.NoBrush)
    path = QPainterPath()
    # from the right-hand side, over the top, round to the left
    path.moveTo(20.5, 17.5)
    path.cubicTo(20.5, 9.0, 15.0, 6.2, 9.2, 6.2)
    p.drawPath(path)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(C("#1C58CF"))
    p.drawPolygon(poly((4.0, 6.2), (10.6, 2.4), (10.6, 10.0)))
    p.restore()


def d_undo(p):
    _curved_arrow(p, mirror=False)


def d_redo(p):
    _curved_arrow(p, mirror=True)


def d_save(p):
    p.setPen(pen("#1C1C1C", 1))
    p.setBrush(lin(2, 2, 22, 22, (0, "#6AA3F0"), (1, "#1C58CF")))
    p.drawRoundedRect(QRectF(2.5, 2.5, 19, 19), 1.5, 1.5)
    # label area
    p.setBrush(C("#FFFFFF"))
    p.drawRect(QRectF(5, 11, 14, 9))
    p.setPen(pen("#9AA6B8", 0.8))
    for y in (13.5, 15.5, 17.5):
        p.drawLine(QPointF(7, y), QPointF(17, y))
    # metallic shutter
    p.setPen(pen("#1C1C1C", 1))
    p.setBrush(C("#E8E8E8"))
    p.drawRect(QRectF(7, 2.5, 10, 5.5))
    p.setBrush(C("#1C1C1C"))
    p.drawRect(QRectF(13, 3.5, 2, 4))


def d_comments(p):
    p.setPen(pen("#1C58CF", 1))
    p.setBrush(lin(0, 2, 0, 20, (0, "#FFFFFF"), (1, "#D9E4F8")))
    path = QPainterPath()
    path.addRoundedRect(QRectF(2, 3, 20, 14), 3, 3)
    p.drawPath(path)
    # tail
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(C("#D9E4F8"))
    p.drawPolygon(poly((7, 16), (10, 21), (12, 16)))
    p.setPen(pen("#1C58CF", 1))
    p.drawPolyline(QPolygonF([QPointF(7, 16.2), QPointF(10, 21), QPointF(12, 16.2)]))
    p.setPen(pen("#1C58CF", 0.8))
    for y in (7, 10, 13):
        p.drawLine(QPointF(5, y), QPointF(18, y))


def d_delete_annot(p):
    p.setPen(pen("#B52A1C", 1.5))
    p.setBrush(lin(0, 2, 0, 22, (0, "#F0F0F0"), (1, "#C5C5C5")))
    p.drawRoundedRect(QRectF(5, 5, 14, 17), 1.5, 1.5)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(C("#B52A1C"))
    p.drawRect(QRectF(3.5, 3, 17, 2))
    p.drawRect(QRectF(9, 1.5, 6, 2.5))
    p.setPen(pen("#FFFFFF", 1.3, Qt.PenCapStyle.FlatCap))
    for x in (9, 12, 15):
        p.drawLine(QPointF(x, 9), QPointF(x, 18))


def d_flatten(p):
    p.setPen(pen("#1C1C1C", 1))
    p.setBrush(C("#FFFFFF"))
    p.drawRect(QRectF(3, 3, 18, 14))
    p.setPen(pen("#F7D738", 0))
    p.setBrush(C("#F7D738"))
    p.drawRect(QRectF(6, 6, 12, 2))
    p.setBrush(C("#C82A2A"))
    p.drawRect(QRectF(6, 10, 7, 1.5))
    p.setPen(pen("#1C1C1C", 1.5, Qt.PenCapStyle.FlatCap))
    p.drawLine(QPointF(4, 20), QPointF(20, 20))
    p.setBrush(C("#1C1C1C"))
    p.drawPolygon(poly((10, 20), (14, 20), (12, 23)))


# Register new icons
PAINTERS.update({
    "highlight": d_highlight, "underline": d_underline, "strikeout": d_strike,
    "note": d_note, "typewriter": d_typewriter, "pen": d_pen,
    "line": d_line, "arrow": d_arrow, "rect_shape": d_rect_shape,
    "ellipse": d_ellipse, "cloud": d_cloud, "stamp": d_stamp,
    "undo": d_undo, "redo": d_redo, "save": d_save,
    "comments_tab": d_comments, "delete_annot": d_delete_annot,
    "flatten": d_flatten,
})


# ========================================================================
# Page operation icons (Phase 3)
# ========================================================================
def _mini_page(p, x, y, w, h, fill="#FFFFFF", border="#5A5A5A", fold=3):
    """Draw a small page outline at (x,y) with size (w,h)."""
    p.setPen(pen(border, 0.9))
    p.setBrush(C(fill))
    path = QPainterPath()
    path.moveTo(x, y)
    path.lineTo(x + w - fold, y)
    path.lineTo(x + w, y + fold)
    path.lineTo(x + w, y + h)
    path.lineTo(x, y + h)
    path.closeSubpath()
    p.drawPath(path)
    p.setBrush(C("#ECE9D8"))
    p.drawPolygon(poly((x + w - fold, y), (x + w, y + fold), (x + w - fold, y + fold)))


def _plus(p, cx, cy, size, col="#1C7A1C"):
    p.setPen(pen(col, 2.2, Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(cx - size, cy), QPointF(cx + size, cy))
    p.drawLine(QPointF(cx, cy - size), QPointF(cx, cy + size))


def _cross(p, cx, cy, size, col="#B52A1C"):
    p.setPen(pen(col, 2.2, Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(cx - size, cy - size), QPointF(cx + size, cy + size))
    p.drawLine(QPointF(cx + size, cy - size), QPointF(cx - size, cy + size))


def d_insert_before(p):
    _mini_page(p, 9, 3, 12, 18)
    _plus(p, 5, 12, 3.3)


def d_insert_after(p):
    _mini_page(p, 3, 3, 12, 18)
    _plus(p, 19, 12, 3.3)


def d_delete_page(p):
    _mini_page(p, 5, 3, 14, 18)
    _cross(p, 12, 12, 4.2, "#B52A1C")


def d_duplicate_page(p):
    _mini_page(p, 3, 6, 12, 15, fill="#F6F6F0")
    _mini_page(p, 9, 3, 12, 15)


def _rot_arrow(p, cw, cx=12, cy=12, r=6.5, col="#1C58CF"):
    p.setPen(pen(col, 1.8, Qt.PenCapStyle.FlatCap))
    p.setBrush(Qt.BrushStyle.NoBrush)
    # 3/4 circle with gap at top
    if cw:
        p.drawArc(QRectF(cx - r, cy - r, 2 * r, 2 * r), 110 * 16, 320 * 16)
        # arrowhead at top-right
        tip = QPointF(cx + r * 0.94, cy - r * 0.34)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(C(col))
        p.drawPolygon(poly((tip.x(), tip.y()),
                            (tip.x() - 3.3, tip.y() - 1.0),
                            (tip.x() - 1.3, tip.y() + 3.3)))
    else:
        p.drawArc(QRectF(cx - r, cy - r, 2 * r, 2 * r), 110 * 16, -320 * 16)
        tip = QPointF(cx - r * 0.94, cy - r * 0.34)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(C(col))
        p.drawPolygon(poly((tip.x(), tip.y()),
                            (tip.x() + 3.3, tip.y() - 1.0),
                            (tip.x() + 1.3, tip.y() + 3.3)))


def d_rotate_cw_page(p):
    _mini_page(p, 5, 4, 14, 16, fill="#F8F8F0")
    p.translate(12, 12)
    p.scale(0.70, 0.70)
    p.translate(-12, -12)
    _rot_arrow(p, True)


def d_rotate_ccw_page(p):
    _mini_page(p, 5, 4, 14, 16, fill="#F8F8F0")
    p.translate(12, 12)
    p.scale(0.70, 0.70)
    p.translate(-12, -12)
    _rot_arrow(p, False)


def d_extract(p):
    # stack of three pages, one sliding out to the right
    _mini_page(p, 2, 6, 11, 14, fill="#F2F2E8")
    _mini_page(p, 5, 4, 11, 14, fill="#F8F8F0")
    _mini_page(p, 13, 7, 9, 12, fill="#FFFFFF")
    # arrow from stack to extracted page
    p.setPen(pen("#1C58CF", 1.6, Qt.PenCapStyle.FlatCap))
    p.drawLine(QPointF(10, 13), QPointF(14, 13))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(C("#1C58CF"))
    p.drawPolygon(poly((14, 10.5), (16.5, 13), (14, 15.5)))


def d_combine(p):
    # two pages merging into one
    _mini_page(p, 1, 2, 10, 12, fill="#F8F8F0")
    _mini_page(p, 1, 11, 10, 11, fill="#F8F8F0")
    p.setPen(pen("#1C58CF", 1.6, Qt.PenCapStyle.FlatCap))
    p.drawLine(QPointF(11, 12), QPointF(15, 12))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(C("#1C58CF"))
    p.drawPolygon(poly((15, 9.5), (17.5, 12), (15, 14.5)))
    _mini_page(p, 14, 6, 9, 13)


def d_split(p):
    _mini_page(p, 1, 6, 10, 13)
    p.setPen(pen("#1C58CF", 1.6, Qt.PenCapStyle.FlatCap))
    p.drawLine(QPointF(11, 12), QPointF(14, 8))
    p.drawLine(QPointF(11, 12), QPointF(14, 16))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(C("#1C58CF"))
    p.drawPolygon(poly((14, 6), (16.5, 9), (12.5, 9.5)))
    p.drawPolygon(poly((14, 18), (16.5, 15), (12.5, 14.5)))
    _mini_page(p, 15, 2, 8, 9)
    _mini_page(p, 15, 13, 8, 9)


def d_compress(p):
    _mini_page(p, 5, 3, 14, 18)
    # arrows pointing inward
    p.setPen(pen("#2F8A2F", 1.5, Qt.PenCapStyle.FlatCap))
    # top down arrow
    p.drawLine(QPointF(12, 6.5), QPointF(12, 11))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(C("#2F8A2F"))
    p.drawPolygon(poly((12, 12.5), (10, 10), (14, 10)))
    # bottom up arrow
    p.setPen(pen("#2F8A2F", 1.5, Qt.PenCapStyle.FlatCap))
    p.drawLine(QPointF(12, 17.5), QPointF(12, 13.5))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(C("#2F8A2F"))
    p.drawPolygon(poly((12, 12), (10, 14.5), (14, 14.5)))


def d_images_to_pdf(p):
    # image tile left, arrow, PDF page right
    p.setPen(pen("#1C1C1C", 0.9))
    p.setBrush(C("#D4EAFD"))
    p.drawRect(QRectF(2, 5, 9, 12))
    # mountain + sun
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(C("#F7D738"))
    p.drawEllipse(QRectF(3, 6.5, 2.5, 2.5))
    p.setBrush(C("#5A9A5A"))
    p.drawPolygon(poly((2.5, 16), (5, 11), (8, 15), (11, 11.5), (11, 16)))
    # arrow
    p.setPen(pen("#1C58CF", 1.5))
    p.drawLine(QPointF(12, 11), QPointF(15.5, 11))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(C("#1C58CF"))
    p.drawPolygon(poly((15.5, 8.5), (18, 11), (15.5, 13.5)))
    # PDF page
    _mini_page(p, 14.5, 4, 8, 14)
    p.setPen(pen("#B52A1C", 0))
    p.setBrush(C("#B52A1C"))
    font = p.font()
    font.setPixelSize(4)
    font.setBold(True)
    p.setFont(font)
    p.drawText(QRectF(14.5, 12, 8, 6), int(Qt.AlignmentFlag.AlignCenter), "PDF")


def d_export_image(p):
    _mini_page(p, 2, 3, 10, 14)
    # arrow
    p.setPen(pen("#1C58CF", 1.5))
    p.drawLine(QPointF(12, 11), QPointF(14.5, 11))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(C("#1C58CF"))
    p.drawPolygon(poly((14.5, 8.5), (16.5, 11), (14.5, 13.5)))
    # image tile
    p.setPen(pen("#1C1C1C", 0.9))
    p.setBrush(C("#D4EAFD"))
    p.drawRect(QRectF(15, 5, 7, 10))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(C("#F7D738"))
    p.drawEllipse(QRectF(15.5, 6, 2, 2))
    p.setBrush(C("#5A9A5A"))
    p.drawPolygon(poly((15, 14), (17.5, 10.5), (19.5, 13), (22, 10), (22, 14)))


def d_form(p):
    _mini_page(p, 3, 3, 18, 18)
    p.setPen(pen("#1C1C1C", 0.9))
    for y in (7, 11.5, 16):
        p.setBrush(C("#FFFFFF"))
        p.drawRect(QRectF(6, y, 12, 2))


PAINTERS.update({
    "insert_before": d_insert_before, "insert_after": d_insert_after,
    "delete_page": d_delete_page, "duplicate_page": d_duplicate_page,
    "rotate_cw_page": d_rotate_cw_page, "rotate_ccw_page": d_rotate_ccw_page,
    "extract": d_extract, "combine": d_combine, "split": d_split,
    "compress": d_compress, "images_to_pdf": d_images_to_pdf,
    "export_image": d_export_image, "form": d_form,
})


# ========================================================================
# Phase 4 icons
# ========================================================================
def d_compare(p):
    # two overlapping sheets, one red-edged one blue-edged
    p.setPen(pen("#C8281E", 1.2))
    p.setBrush(C("#FFFFFF"))
    p.drawRect(QRectF(2.5, 4.5, 11, 15))
    p.setPen(pen("#1446D2", 1.2))
    p.setBrush(C("#FFFFFF"))
    p.drawRect(QRectF(10.5, 4.5, 11, 15))
    # overlap region shaded
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(C("#C9C9C9"))
    p.drawRect(QRectF(10.5, 4.5, 3, 15))
    p.setPen(pen("#C8281E", 1.2))
    p.drawLine(QPointF(5, 9), QPointF(9, 9))
    p.drawLine(QPointF(5, 12), QPointF(9, 12))
    p.setPen(pen("#1446D2", 1.2))
    p.drawLine(QPointF(15, 11), QPointF(19, 11))
    p.drawLine(QPointF(15, 14), QPointF(19, 14))


def d_snapshot(p):
    # dashed marquee with a small camera corner
    p.setBrush(Qt.BrushStyle.NoBrush)
    dash = pen("#1C3F6E", 1.3)
    dash.setStyle(Qt.PenStyle.DashLine)
    p.setPen(dash)
    p.drawRect(QRectF(2.5, 4.5, 15, 12))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(C("#4A80C8"))
    p.drawRect(QRectF(12, 12, 9, 7))
    p.setBrush(C("#FFFFFF"))
    p.drawEllipse(QRectF(15, 14, 3.2, 3.2))
    p.setBrush(C("#2A5894"))
    p.drawRect(QRectF(14.5, 10.6, 3, 1.6))


def d_ocr(p):
    _mini_page(p, 3, 2, 15, 19)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(C("#2F6FBF"))
    font = p.font()
    font.setPixelSize(8)
    font.setBold(True)
    p.setFont(font)
    p.setPen(pen("#2F6FBF", 0))
    p.drawText(QRectF(3, 5, 15, 9), int(Qt.AlignmentFlag.AlignCenter), "A")
    p.setPen(pen("#5A5A5A", 0.9))
    for y in (15.5, 18):
        p.drawLine(QPointF(6, y), QPointF(15, y))
    magnifier(p, cx=17, cy=17, r=4.2)


def d_batch(p):
    _mini_page(p, 2, 3, 9, 12, fill="#F6F6F0")
    _mini_page(p, 6, 6, 9, 12, fill="#FAFAF4")
    _mini_page(p, 10, 9, 9, 12)
    p.setPen(pen("#2F8A2F", 1.6, Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(16, 17), QPointF(18.5, 19.5))
    p.drawLine(QPointF(18.5, 19.5), QPointF(22.5, 14))


PAINTERS.update({
    "compare": d_compare, "snapshot": d_snapshot,
    "ocr": d_ocr, "batch": d_batch,
})


# ========================================================================
# Signatures, reading comfort, workflow, preferences
# ========================================================================
def d_signature(p):
    p.setPen(pen("#12348E", 1.6, Qt.PenCapStyle.RoundCap))
    p.setBrush(Qt.BrushStyle.NoBrush)
    path = QPainterPath()
    path.moveTo(3, 15)
    path.cubicTo(6, 4, 9, 4, 8, 12)
    path.cubicTo(7.5, 18, 12, 8, 13, 12)
    path.cubicTo(13.6, 15, 16, 10, 17, 13)
    path.cubicTo(18, 15, 20, 13, 21.5, 12)
    p.drawPath(path)
    p.setPen(pen("#6E6E6E", 1.0))
    p.drawLine(QPointF(3, 19.5), QPointF(21, 19.5))


def d_datestamp(p):
    p.setPen(pen("#4A4A4A", 1.0))
    p.setBrush(C("#FFFFFF"))
    p.drawRoundedRect(QRectF(3.5, 5.5, 17, 15), 1.5, 1.5)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(C("#C8281E"))
    p.drawRect(QRectF(4, 6, 16, 4.2))
    p.setBrush(C("#4A4A4A"))
    for x in (7.5, 15.5):
        p.drawRect(QRectF(x, 3.2, 1.6, 4))
    p.setBrush(C("#2A5894"))
    for row in range(2):
        for col in range(4):
            p.drawRect(QRectF(6 + col * 3.4, 12.4 + row * 3.6, 2, 2))


def d_prefs(p):
    import math as _m
    p.setPen(pen("#3F4A5A", 1.0))
    p.setBrush(C("#9AA7BA"))
    path = QPainterPath()
    n = 8
    for i in range(n * 2):
        ang = _m.pi * i / n
        r = 9.2 if i % 2 == 0 else 6.6
        for da in (-0.13, 0.13):
            x = 12 + r * _m.cos(ang + da)
            y = 12 + r * _m.sin(ang + da)
            if i == 0 and da < 0:
                path.moveTo(x, y)
            else:
                path.lineTo(x, y)
    path.closeSubpath()
    p.drawPath(path)
    p.setBrush(C("#F4F4F0"))
    p.drawEllipse(QRectF(8.8, 8.8, 6.4, 6.4))


def d_night(p):
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(C("#20283A"))
    p.drawRoundedRect(QRectF(3, 3, 18, 18), 3, 3)
    moon = QPainterPath()
    moon.addEllipse(QRectF(7, 6, 11, 11))
    cut = QPainterPath()
    cut.addEllipse(QRectF(10.6, 4.6, 10, 10))
    p.setBrush(C("#F2E7A6"))
    p.drawPath(moon.subtracted(cut))


def d_sepia(p):
    _mini_page(p, 5, 3, 14, 18, fill="#F1DFB6", border="#8A6A32")
    p.setPen(pen("#8A6A32", 0.9))
    for y in (9, 12, 15):
        p.drawLine(QPointF(8, y), QPointF(16, y))


def d_page_plain(p):
    _mini_page(p, 5, 3, 14, 18)
    p.setPen(pen("#5A5A5A", 0.9))
    for y in (9, 12, 15):
        p.drawLine(QPointF(8, y), QPointF(16, y))


def d_cover(p):
    _mini_page(p, 8, 3, 9, 8, fill="#DCE8FA", border="#2A5894", fold=0)
    _mini_page(p, 3, 13, 8.5, 8, fold=0)
    _mini_page(p, 12.5, 13, 8.5, 8, fold=0)


def d_bookmark_add(p):
    p.setPen(pen("#8E1C14", 1.0))
    p.setBrush(C("#D8402F"))
    p.drawPolygon(poly((5, 3), (15, 3), (15, 20), (10, 15.5), (5, 20)))
    _plus(p, 19, 7, 3.0)


def d_folder(p):
    p.setPen(pen("#9A7A1E", 1.0))
    p.setBrush(C("#F4D36A"))
    p.drawPolygon(poly((3, 7), (9, 7), (11, 9), (21, 9), (21, 19), (3, 19)))
    p.setBrush(C("#FBE596"))
    p.drawPolygon(poly((3, 19), (5.5, 11.5), (22.5, 11.5), (21, 19)))


def d_pin(p):
    p.setPen(pen("#7A1410", 1.0))
    p.setBrush(C("#D8402F"))
    p.drawEllipse(QRectF(8.5, 3, 8, 8))
    p.setBrush(C("#B9B9B9"))
    p.setPen(pen("#5A5A5A", 1.0))
    p.drawPolygon(poly((11.2, 11), (13.8, 11), (12.5, 21)))


def d_save_copy(p):
    for dx, dy, fill in ((0, 0, "#9DB4D8"), (5, 4, "#4A80C8")):
        p.setPen(pen("#1C3F6E", 1.0))
        p.setBrush(C(fill))
        p.drawRoundedRect(QRectF(3 + dx, 3 + dy, 13, 13), 1.2, 1.2)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(C("#FFFFFF"))
        p.drawRect(QRectF(5.5 + dx, 4.5 + dy, 8, 4))
        p.drawRect(QRectF(6.5 + dx, 11 + dy, 6, 4))


PAINTERS.update({
    "signature": d_signature, "datestamp": d_datestamp, "prefs": d_prefs,
    "balloon": d_balloon,
    "night": d_night, "sepia": d_sepia, "page_plain": d_page_plain,
    "cover": d_cover, "bookmark_add": d_bookmark_add, "folder": d_folder,
    "pin": d_pin, "save_copy": d_save_copy,
})
