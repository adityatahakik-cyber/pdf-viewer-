"""Markup model, PDF import/export, undo stack.

Annotations live in memory in the main process as plain dicts. The page view
paints them on top of the rendered tiles so zoom and tile caching stay fast.
When the user saves, we write them into the PDF using PyMuPDF's native
annotation types, so Adobe and every other reader sees them.
"""
import base64
import json
import time
import uuid
from datetime import datetime

from .worker import fitz, is_own_annot

DATA_KEY = "PDFViewerData"     # private key holding the exact markup record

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
TOOL_SIGNATURE = "signature"
TOOL_DATE = "datestamp"
TOOL_BALLOON = "balloon"

# Flag-note balloons: a label inside a shape, used to key notes to dimensions.
BALLOON_SHAPES = ("circle", "square", "triangle")
DEFAULT_BALLOON_SHAPE = "circle"
DEFAULT_BALLOON_SIZE = 22.0          # points across, the drawn shape
DEFAULT_BALLOON_COLOR = "red"

TEXT_TOOLS = {TOOL_HIGHLIGHT, TOOL_UNDERLINE, TOOL_STRIKEOUT}
CLICK_TOOLS = {TOOL_NOTE, TOOL_STAMP, TOOL_SIGNATURE, TOOL_DATE, TOOL_BALLOON}
DRAG_TOOLS = {TOOL_TYPEWRITER, TOOL_LINE, TOOL_ARROW, TOOL_RECT, TOOL_ELLIPSE,
              TOOL_CLOUD}
STROKE_TOOLS = {TOOL_PEN}

def _split_label(text):
    """Split a label into its prefix and trailing number: A12 -> ('A', 12)."""
    text = str(text).strip()
    i = len(text)
    while i > 0 and text[i - 1].isdigit():
        i -= 1
    if i == len(text):
        return (text, None)        # no trailing number at all
    return (text[:i], int(text[i:]))


def next_balloon_label(annots, prefix=""):
    """The label to use for the next balloon.

    Counts within the prefix the user is working in, so a run of A1, A2, A3
    continues at A4 while plain 1, 2, 3 continues at 4. Labels with no
    number at the end (a bare "NOTE") are left out of the counting.
    """
    prefix = str(prefix or "")
    highest = 0
    for a in annots or []:
        if a.get("kind") != TOOL_BALLOON:
            continue
        pre, num = _split_label(a.get("text", ""))
        if num is None or pre != prefix:
            continue
        highest = max(highest, num)
    return "%s%d" % (prefix, highest + 1)


def balloon_prefix_in_use(annots):
    """The prefix of the most recently placed balloon, for continuing a run."""
    for a in reversed(annots or []):
        if a.get("kind") == TOOL_BALLOON:
            pre, num = _split_label(a.get("text", ""))
            if num is not None:
                return pre
    return ""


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
             TOOL_STRIKEOUT: "Strikethrough", TOOL_NOTE: "Comment",
             TOOL_TYPEWRITER: "Text", TOOL_PEN: "Pen",
             TOOL_LINE: "Line", TOOL_ARROW: "Arrow",
             TOOL_RECT: "Rectangle", TOOL_ELLIPSE: "Ellipse",
             TOOL_CLOUD: "Cloud", TOOL_STAMP: "Stamp",
             TOOL_SIGNATURE: "Signature"}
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


def _balloon_points(rect, shape):
    """Outline points for a balloon; None means draw it as a circle."""
    x0, y0, x1, y1 = rect
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    rx, ry = (x1 - x0) / 2.0, (y1 - y0) / 2.0
    if shape == "square":
        return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    if shape == "triangle":
        return [(cx, y0), (x1, y1), (x0, y1)]
    return None


BALLOON_INSET = {
    "circle":   (0.70, 0.62, 0.50),
    "square":   (0.86, 0.80, 0.50),
    "triangle": (0.52, 0.42, 0.66),
}


def _balloon_text_rect(rect, shape):
    """Same usable area as the on-screen painter uses, so a saved balloon
    looks like the one that was drawn."""
    x0, y0, x1, y1 = rect
    w, h = x1 - x0, y1 - y0
    fw, fh, cy = BALLOON_INSET.get(shape, BALLOON_INSET["circle"])
    bw, bh = w * fw, h * fh
    cx = x0 + w / 2.0
    cyy = y0 + h * cy
    return (cx - bw / 2.0, cyy - bh / 2.0, cx + bw / 2.0, cyy + bh / 2.0)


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
        if page.first_annot is None:
            continue
        for annot in list(page.annots() or []):
            if is_own_annot(annot):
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


def bake_signatures(doc, items):
    """Draw signature images into the page content.

    A signature is placed as part of the page itself rather than as an
    annotation, so whoever receives the file cannot drag it somewhere else or
    delete it with one click.
    """
    done = 0
    for a in items:
        pno = a.get("page", -1)
        if not (0 <= pno < doc.page_count):
            continue
        try:
            page = doc.load_page(pno)
            # Stored coordinates are in the page as displayed; convert back to
            # the page's own unrotated space for rotated pages.
            rect = fitz.Rect(*a["rect"]) * page.derotation_matrix
            rect.normalize()
            page.insert_image(rect, filename=a["image"], keep_proportion=True,
                              rotate=(360 - page.rotation) % 360, overlay=True)
            done += 1
        except Exception as e:
            print("signature skipped:", e)
    return done


def _write_one(page, a, marker):
    kind = a["kind"]
    if kind == TOOL_SIGNATURE:
        return  # baked into the page by bake_signatures()
    col = tuple(a.get("color_rgb") or COLORS.get(a.get("color", "red"), (1, 0, 0)))
    width = float(a.get("width", DEFAULT_LINE_WIDTH))
    opacity = float(a.get("opacity", 1.0))
    text = a.get("text", "")
    author = a.get("author", "User")
    tagline = "%s:%s" % (marker, kind)

    def finish(ann, extra=None, record=True):
        # The comment text goes in the standard place so other PDF readers
        # show it; our marker goes in the subject. The text of a text box or
        # comment is already in place and is left alone (extra is None).
        info = ann.info
        info["title"] = author
        if extra is not None:
            info["content"] = extra
        info["subject"] = tagline
        ann.set_info(info)
        ann.set_opacity(opacity)
        ann.update()
        # Keep the exact record too, so reopening the file gives back
        # precisely what was drawn, whatever kind of markup it is.
        # A companion annotation (the label inside a balloon) is tagged for
        # cleanup but carries NO record: two records would read back as two
        # separate pieces of markup on the next open.
        if not record:
            return
        try:
            record = {k: v for k, v in a.items() if not k.startswith("_")}
            blob = base64.b64encode(json.dumps(record).encode("utf-8")).decode("ascii")
            page.parent.xref_set_key(ann.xref, DATA_KEY, "(%s)" % blob)
        except Exception as e:
            print("markup record not stored:", e)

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
        # Plain number pairs: newer PyMuPDF rejects Point objects here, which
        # made pen strokes silently fail to save.
        strokes = [[(float(pt[0]), float(pt[1])) for pt in st]
                   for st in a["strokes"] if len(st) >= 1]
        strokes = [st if len(st) > 1 else st + st for st in strokes]
        if not strokes:
            return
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
    elif kind == TOOL_BALLOON:
        # Drawn as real page content - a polygon (or circle) plus the label -
        # so any reader shows it, not only this one.
        rect = _rect(a["rect"])
        shape = a.get("shape", DEFAULT_BALLOON_SHAPE)
        col3 = COLORS.get(a.get("color", DEFAULT_BALLOON_COLOR), (0.9, 0.15, 0.15))
        width = float(a.get("width", DEFAULT_LINE_WIDTH))
        pts = _balloon_points((rect.x0, rect.y0, rect.x1, rect.y1), shape)
        try:
            if pts is None:
                ann = page.add_circle_annot(rect)
            else:
                ann = page.add_polygon_annot([fitz.Point(px, py) for px, py in pts])
            ann.set_colors(stroke=col3, fill=(1.0, 1.0, 1.0))
            ann.set_border(width=width)
            ann.set_opacity(float(a.get("opacity", 1.0)))
            ann.update()
            finish(ann, a.get("text", ""))
        except Exception:
            ann = page.add_freetext_annot(rect, a.get("text", ""), fontsize=11,
                                          text_color=col3)
            finish(ann, a.get("text", ""))
        # the label, as its own text annotation centred in the shape
        label = str(a.get("text", "")).strip()
        if label:
            tx0, ty0, tx1, ty1 = _balloon_text_rect(
                (rect.x0, rect.y0, rect.x1, rect.y1), shape)
            size = max(5.0, (ty1 - ty0) * 0.58)
            while size > 4.0 and len(label) * size * 0.62 > (tx1 - tx0) * 0.86:
                size -= 0.5
            try:
                t = page.add_freetext_annot(
                    fitz.Rect(tx0, ty0, tx1, ty1), label,
                    fontsize=size, text_color=col3,
                    fill_color=None, align=fitz.TEXT_ALIGN_CENTER)
                t.set_opacity(float(a.get("opacity", 1.0)))
                t.update()
                finish(t, label, record=False)
            except Exception:
                pass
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


def import_from_pdf(doc):
    """Read back the markup this app saved into the PDF.

    Without this, markup from an earlier session could not be selected or
    edited, and the next save would have dropped it from the file.
    """
    out = []
    for pno in range(doc.page_count):
        try:
            page = doc.load_page(pno)
            if page.first_annot is None:
                continue
            found = [a for a in (page.annots() or []) if is_own_annot(a)]
        except Exception:
            continue
        for annot in found:
            item = None
            try:
                kind, val = doc.xref_get_key(annot.xref, DATA_KEY)
                if kind == "string" and val:
                    item = json.loads(base64.b64decode(val).decode("utf-8"))
            except Exception:
                item = None
            if item is None:
                item = _from_legacy(annot)
            if item and item.get("kind"):
                item["page"] = pno
                item.setdefault("id", new_id())
                out.append(item)
    return out


def _from_legacy(annot):
    """Rebuild a record from markup saved by an earlier build of this app."""
    try:
        info = annot.info or {}
        content = info.get("content") or ""
        subject = info.get("subject") or ""
        tag = subject if ":" in subject else content
        if "PDF_Viewer:" not in tag:
            return None
        kind = tag.rsplit("PDF_Viewer:", 1)[1].strip()
        text = content.split(" | PDF_Viewer:")[0] if " | PDF_Viewer:" in content else ""
        if content and "PDF_Viewer:" not in content:
            text = content
        r = annot.rect
        rect = (r.x0, r.y0, r.x1, r.y1)
        stroke = (annot.colors or {}).get("stroke") or COLORS["red"]
        width = float((annot.border or {}).get("width") or DEFAULT_LINE_WIDTH)
        if width <= 0:
            width = DEFAULT_LINE_WIDTH
        verts = annot.vertices or []
        item = make(kind, 0, text=text, color_rgb=tuple(stroke)[:3], width=width,
                    opacity=float(annot.opacity if annot.opacity and annot.opacity > 0 else 1.0))
        if kind in (TOOL_HIGHLIGHT, TOOL_UNDERLINE, TOOL_STRIKEOUT):
            quads = []
            for i in range(0, len(verts) - 3, 4):
                xs = [v[0] for v in verts[i:i + 4]]
                ys = [v[1] for v in verts[i:i + 4]]
                quads.append((min(xs), min(ys), max(xs), max(ys)))
            item["quads"] = quads or [rect]
            if kind == TOOL_HIGHLIGHT:
                item["opacity"] = HIGHLIGHT_OPACITY
        elif kind == TOOL_NOTE:
            item["point"] = (r.x0, r.y0)
        elif kind == TOOL_TYPEWRITER:
            item["rect"] = rect
        elif kind == TOOL_PEN:
            strokes = [[(pt[0], pt[1]) for pt in st] for st in verts if st]
            if not strokes:
                return None
            item["strokes"] = strokes
        elif kind in (TOOL_LINE, TOOL_ARROW):
            if len(verts) < 2:
                return None
            item["p1"], item["p2"] = tuple(verts[0]), tuple(verts[1])
        elif kind in (TOOL_RECT, TOOL_ELLIPSE):
            item["rect"] = rect
        elif kind == TOOL_CLOUD:
            item["points"] = [tuple(v) for v in verts]
        elif kind == TOOL_STAMP:
            item["rect"] = rect
            item["stamp"] = text if text in STAMPS else "DRAFT"
            item["text"] = ""
        else:
            return None
        return item
    except Exception as e:
        print("could not read saved markup:", e)
        return None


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

    def push_done(self, cmd):
        """Record something that has already happened."""
        self.undo.append(cmd)
        self.redo.clear()
        if len(self.undo) > self.max_depth:
            self.undo.pop(0)

    def clear_for_page_change(self):
        """Drop the history when a change cannot be undone."""
        self.undo.clear()
        self.redo.clear()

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


class GeometryChange:
    """Moving or resizing a piece of markup, as one undoable step.

    The geometry keys differ by kind (rect, point, p1/p2, strokes), so the
    command just keeps the before and after values of whichever keys moved.
    """

    def __init__(self, item, before, after):
        self.item = item
        self.before = dict(before)
        self.after = dict(after)

    def do(self):
        self.item.update(self.after)

    def undo(self):
        self.item.update(self.before)


class EditText:
    def __init__(self, item, new_text):
        self.item = item
        self.new = new_text
        self.old = item.get("text", "")

    def do(self):
        self.item["text"] = self.new

    def undo(self):
        self.item["text"] = self.old
