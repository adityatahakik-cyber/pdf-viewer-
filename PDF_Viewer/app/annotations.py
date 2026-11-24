"""Markup model, PDF import/export, undo stack.

Annotations live in memory in the main process as plain dicts. The page view
paints them on top of the rendered tiles so zoom and tile caching stay fast.
When the user saves, we write them into the PDF using PyMuPDF's native
annotation types, so Adobe and every other reader sees them.
"""
import time
import uuid
from datetime import datetime

from .worker import fitz

# ---- tool kinds -------------------------------------------------------------
TOOL_SELECT = "select"
TOOL_HAND = "hand"
TOOL_ZOOMBOX = "zoombox"
TOOL_HIGHLIGHT = "highlight"
TOOL_UNDERLINE = "underline"
TOOL_STRIKEOUT = "strikeout"
TOOL_NOTE = "note"
TOOL_TYPEWRITER = "typewriter"
TOOL_PEN = "pen"
TOOL_LINE = "line"
TOOL_ARROW = "arrow"
TOOL_RECT = "rectangle"
TOOL_ELLIPSE = "ellipse"
TOOL_CLOUD = "cloud"
TOOL_STAMP = "stamp"

TEXT_TOOLS = {TOOL_HIGHLIGHT, TOOL_UNDERLINE, TOOL_STRIKEOUT}
CLICK_TOOLS = {TOOL_NOTE, TOOL_STAMP}
DRAG_TOOLS = {TOOL_TYPEWRITER, TOOL_LINE, TOOL_ARROW, TOOL_RECT, TOOL_ELLIPSE,
              TOOL_CLOUD}
STROKE_TOOLS = {TOOL_PEN}

# ---- palette ----------------------------------------------------------------
COLORS = {
    "yellow": (1.00, 0.85, 0.10),
    "green":  (0.30, 0.80, 0.30),
    "pink":   (1.00, 0.45, 0.70),
    "blue":   (0.30, 0.60, 1.00),
    "orange": (1.00, 0.55, 0.15),
    "red":    (0.90, 0.15, 0.15),
    "black":  (0.00, 0.00, 0.00),
}
DEFAULT_HIGHLIGHT_COLOR = "yellow"
DEFAULT_INK_COLOR = "red"
DEFAULT_SHAPE_COLOR = "red"
DEFAULT_NOTE_COLOR = "yellow"
DEFAULT_LINE_WIDTH = 1.8
DEFAULT_OPACITY = 1.0
HIGHLIGHT_OPACITY = 0.38

STAMPS = ["APPROVED", "REJECTED", "DRAFT", "FOR REVIEW"]
STAMP_COLORS = {
    "APPROVED":  (0.00, 0.55, 0.20),
    "REJECTED":  (0.85, 0.10, 0.10),
    "DRAFT":     (0.35, 0.35, 0.35),
    "FOR REVIEW":(0.95, 0.55, 0.05),
}


def new_id():
    return uuid.uuid4().hex[:12]


def make(kind, page, **fields):
    a = {
        "id": new_id(), "kind": kind, "page": page,
        "color": DEFAULT_SHAPE_COLOR, "width": DEFAULT_LINE_WIDTH,
        "opacity": DEFAULT_OPACITY, "text": "", "author": "User",
        "created": datetime.now().isoformat(timespec="seconds"),
    }
    a.update(fields)
    return a


def label(a):
    """A short one-line label for the comments list."""
    k = a["kind"]
    names = {TOOL_HIGHLIGHT: "Highlight", TOOL_UNDERLINE: "Underline",
             TOOL_STRIKEOUT: "Strikethrough", TOOL_NOTE: "Sticky note",
             TOOL_TYPEWRITER: "Text", TOOL_PEN: "Pen",
             TOOL_LINE: "Line", TOOL_ARROW: "Arrow",
             TOOL_RECT: "Rectangle", TOOL_ELLIPSE: "Ellipse",
             TOOL_CLOUD: "Cloud", TOOL_STAMP: "Stamp"}
    base = names.get(k, k.title())
    extra = a.get("text", "").strip()
    if k == TOOL_STAMP:
        extra = a.get("stamp", "")
    if extra:
        if len(extra) > 60:
            extra = extra[:57] + "..."
        base += ": " + extra.replace("\n", " ")
    return base


# ============================================================================
# PDF import / export
# ============================================================================
def _rect(t):
    return fitz.Rect(*t)


def _point(t):
    return fitz.Point(*t)


def export_to_pdf(doc, annotations):
    """Write the annotations into the PyMuPDF document, grouped by page.

    Existing annotations added by this app are replaced; untouched annotations
    (ones created elsewhere) are left alone.
    """
    # First, wipe any annotation we previously wrote that is still identified
    # by our marker in its content.
    MARKER = "PDF_Viewer"
    for pno in range(doc.page_count):
        page = doc.load_page(pno)
        for annot in list(page.annots() or []):
            info = annot.info or {}
            if info.get("content", "").startswith("%s:" % MARKER) or \
               info.get("subject") == MARKER:
                page.delete_annot(annot)
    # Now write
    by_page = {}
    for a in annotations:
        by_page.setdefault(a["page"], []).append(a)
    for pno, items in by_page.items():
        if pno < 0 or pno >= doc.page_count:
            continue
        page = doc.load_page(pno)
        for a in items:
            try:
                _write_one(page, a, MARKER)
            except Exception as e:
                print("skip annot:", a.get("kind"), e)


def _write_one(page, a, marker):
    kind = a["kind"]
    col = tuple(a.get("color_rgb") or COLORS.get(a.get("color", "red"), (1, 0, 0)))
    width = float(a.get("width", DEFAULT_LINE_WIDTH))
    opacity = float(a.get("opacity", 1.0))
    text = a.get("text", "")
    author = a.get("author", "User")
    tagline = "%s:%s" % (marker, kind)

    def finish(ann, extra=None):
        info = ann.info
        info["title"] = author
        info["content"] = (extra + " | " if extra else "") + tagline
        info["subject"] = marker
        ann.set_info(info)
        ann.set_opacity(opacity)
        ann.update()

    if kind in (TOOL_HIGHLIGHT, TOOL_UNDERLINE, TOOL_STRIKEOUT):
        quads = [_rect(q) for q in a.get("quads", [])]
        if not quads:
            return
        fn = {TOOL_HIGHLIGHT: page.add_highlight_annot,
              TOOL_UNDERLINE: page.add_underline_annot,
              TOOL_STRIKEOUT: page.add_strikeout_annot}[kind]
        ann = fn(quads)
        ann.set_colors(stroke=col)
        finish(ann, text)
    elif kind == TOOL_NOTE:
        ann = page.add_text_annot(_point(a["point"]), text or "")
        ann.set_colors(stroke=col)
        finish(ann)
    elif kind == TOOL_TYPEWRITER:
        rect = _rect(a["rect"])
        ann = page.add_freetext_annot(rect, text or "", fontsize=float(a.get("fontsize", 11)),
                                      text_color=col, border_color=None, fill_color=None)
        finish(ann)
    elif kind == TOOL_PEN:
        strokes = [[_point(p) for p in s] for s in a["strokes"]]
        ann = page.add_ink_annot(strokes)
        ann.set_colors(stroke=col)
        ann.set_border(width=width)
        finish(ann, text)
    elif kind in (TOOL_LINE, TOOL_ARROW):
        p1 = _point(a["p1"]); p2 = _point(a["p2"])
        ann = page.add_line_annot(p1, p2)
        ann.set_colors(stroke=col)
        ann.set_border(width=width)
        if kind == TOOL_ARROW:
            ann.set_line_ends(fitz.PDF_ANNOT_LE_NONE, fitz.PDF_ANNOT_LE_OPEN_ARROW)
        finish(ann)
    elif kind in (TOOL_RECT, TOOL_ELLIPSE):
        rect = _rect(a["rect"])
        fn = page.add_rect_annot if kind == TOOL_RECT else page.add_circle_annot
        ann = fn(rect)
        ann.set_colors(stroke=col)
        ann.set_border(width=width)
        finish(ann, text)
    elif kind == TOOL_CLOUD:
        pts = [_point(p) for p in a["points"]]
        if len(pts) < 3:
            return
        ann = page.add_polygon_annot(pts)
        ann.set_colors(stroke=col)
        # cloud border effect: dict with 'style'='C', 'intensity' int
        ann.set_border(width=width)
        try:
            ann.set_border(border={"style": "C", "width": width, "clouds": 2})
        except Exception:
            pass
        finish(ann, text)
    elif kind == TOOL_STAMP:
        rect = _rect(a["rect"])
        name = a.get("stamp", "DRAFT")
        stamp_map = {
            "APPROVED": getattr(fitz, "STAMP_Approved", 0),
            "REJECTED": getattr(fitz, "STAMP_NotApproved", 1),
            "DRAFT": getattr(fitz, "STAMP_Draft", 7),
            "FOR REVIEW": getattr(fitz, "STAMP_ForComment", 5),
        }
        try:
            ann = page.add_stamp_annot(rect, stamp=stamp_map.get(name, 7))
            finish(ann, name)
        except Exception:
            col2 = STAMP_COLORS.get(name, (0.5, 0.5, 0.5))
            ann = page.add_freetext_annot(rect, name, fontsize=18, text_color=col2)
            finish(ann, name)


# ============================================================================
# Command / undo
# ============================================================================
class UndoStack:
    def __init__(self, max_depth=200):
        self.undo = []
        self.redo = []
        self.max_depth = max_depth

    def push(self, cmd):
        cmd.do()
        self.undo.append(cmd)
        self.redo.clear()
        if len(self.undo) > self.max_depth:
            self.undo.pop(0)

    def can_undo(self):
        return bool(self.undo)

    def can_redo(self):
        return bool(self.redo)

    def do_undo(self):
        if not self.undo:
            return None
        cmd = self.undo.pop()
        cmd.undo()
        self.redo.append(cmd)
        return cmd

    def do_redo(self):
        if not self.redo:
            return None
        cmd = self.redo.pop()
        cmd.do()
        self.undo.append(cmd)
        return cmd


class AddAnnotation:
    def __init__(self, annots, item):
        self.annots = annots
        self.item = item

    def do(self):
        self.annots.append(self.item)

    def undo(self):
        try:
            self.annots.remove(self.item)
        except ValueError:
            pass


class DeleteAnnotation:
    def __init__(self, annots, item):
        self.annots = annots
        self.item = item
        self.index = None

    def do(self):
        try:
            self.index = self.annots.index(self.item)
            self.annots.remove(self.item)
        except ValueError:
            pass

    def undo(self):
        if self.index is not None:
            self.annots.insert(self.index, self.item)


class EditText:
    def __init__(self, item, new_text):
        self.item = item
        self.new = new_text
        self.old = item.get("text", "")

    def do(self):
        self.item["text"] = self.new

    def undo(self):
        self.item["text"] = self.old
