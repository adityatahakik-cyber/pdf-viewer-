"""Page operations: insert, delete, reorder, rotate, extract, merge, split,
export, images-to-PDF, compress, form-field fill. Calls PyMuPDF directly.

All operations go through DocContext so we can clear caches and mark dirty.
"""
import os
import glob

from .worker import fitz

IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff", ".webp")


# ============================================================================
# undo support
# ============================================================================
class PageOperation:
    """Undo entry for a change to the pages themselves.

    The page tree is held as PDF bytes before and after the change, so any
    operation can be put back exactly, including the markup that went with
    the deleted pages.
    """

    def __init__(self, ctx, label):
        self.ctx = ctx
        self.label = label
        self.before = ctx.doc.tobytes()
        self.before_annots = self._snap()
        self.after = None
        self.after_annots = None

    def _snap(self):
        """Remember which markup was present and what its fields were.

        The markup dicts themselves are kept, not copies: the markup undo
        commands identify their item by object, so replacing them with copies
        would break undo for anything done before this page change.
        """
        return [(a, dict(a)) for a in self.ctx.annotations]

    def capture_after(self):
        self.after = self.ctx.doc.tobytes()
        self.after_annots = self._snap()

    def _restore(self, data, annots):
        self.ctx.replace_document(data)
        self.ctx.annotations[:] = [a for a, _ in annots]
        for a, fields in annots:
            a.clear()
            a.update(fields)
        self.ctx.dirty = True
        self.ctx.apply_working()

    def do(self):
        if self.after is not None:
            self._restore(self.after, self.after_annots)

    def undo(self):
        self._restore(self.before, self.before_annots)


def _record(ctx, label):
    """Start an undo entry, unless the document is too big to copy quickly."""
    try:
        if ctx.count > 600:          # a snapshot of a very large file is slow
            return None
        return PageOperation(ctx, label)
    except Exception:
        return None


def _commit(ctx, op):
    if op is None:
        ctx.undo.clear_for_page_change()
        return
    op.capture_after()
    ctx.undo.push_done(op)


# ============================================================================
# in-place operations on an open document
# ============================================================================
def rotate_pages(ctx, page_numbers, delta):
    """Rotate pages by delta (multiple of 90)."""
    _op = _record(ctx, 'Rotate pages')
    for pno in page_numbers:
        if 0 <= pno < ctx.count:
            page = ctx.doc.load_page(pno)
            page.set_rotation((page.rotation + delta) % 360)
    ctx.dirty = True
    ctx.apply_working()
    _commit(ctx, _op)


def delete_pages(ctx, page_numbers):
    """Delete the given pages (by their current indices)."""
    _op = _record(ctx, 'Delete pages')
    if not page_numbers or ctx.count - len(set(page_numbers)) < 1:
        return False
    removed = set(page_numbers)
    for pno in sorted(removed, reverse=True):
        if 0 <= pno < ctx.count:
            ctx.doc.delete_page(pno)
    # drop annotations whose page is gone; renumber survivors
    old_to_new = {}
    remaining = [p for p in range(ctx.count) if p not in removed]
    for new, old in enumerate(remaining):
        old_to_new[old] = new
    ctx.annotations[:] = [a for a in ctx.annotations if a["page"] in old_to_new]
    for a in ctx.annotations:
        a["page"] = old_to_new[a["page"]]
    ctx.dirty = True
    ctx.apply_working()
    _commit(ctx, _op)
    return True


def insert_blank(ctx, after_page, width=None, height=None):
    """Insert a blank page after after_page (or -1 to insert at start)."""
    _op = _record(ctx, 'Insert page')
    if width is None or height is None:
        w, h = ctx.sizes[max(0, min(after_page, ctx.count - 1))] if ctx.count else (595, 842)
    else:
        w, h = width, height
    ctx.doc.new_page(pno=after_page + 1, width=w, height=h)
    for a in ctx.annotations:
        if a["page"] > after_page:
            a["page"] += 1
    ctx.dirty = True
    ctx.apply_working()
    _commit(ctx, _op)


def duplicate_page(ctx, pno):
    _op = _record(ctx, 'Duplicate page')
    if not (0 <= pno < ctx.count):
        return
    ctx.doc.fullcopy_page(pno)
    # fullcopy_page appends at end; move it next to the original
    ctx.doc.move_page(ctx.count - 1, pno + 1)
    ctx.dirty = True
    ctx.apply_working()
    _commit(ctx, _op)


def move_page(ctx, src, dst):
    """Move page src to position dst (0-based)."""
    _op = _record(ctx, 'Move page')
    if not (0 <= src < ctx.count):
        return
    dst = max(0, min(ctx.count - 1, dst))
    if src == dst:
        return
    # PyMuPDF move_page: 'to' is insertion position BEFORE which the page is
    # placed; passing count moves to end.
    ctx.doc.move_page(src, dst if dst < src else dst + 1)
    # Update annotation page refs
    for a in ctx.annotations:
        p = a["page"]
        if p == src:
            a["page"] = dst
        elif src < dst and src < p <= dst:
            a["page"] = p - 1
        elif dst <= p < src:
            a["page"] = p + 1
    ctx.dirty = True
    ctx.apply_working()
    _commit(ctx, _op)


def reorder_pages(ctx, new_order):
    """Apply a complete new page order (list of old indices in the new order).

    Example: new_order = [2, 0, 1] means the new doc's p0 is the old p2, etc.
    """
    _op = _record(ctx, 'Reorder pages')
    if len(new_order) != ctx.count or sorted(new_order) != list(range(ctx.count)):
        return False
    ctx.doc.select(list(new_order))
    old_to_new = {old: new for new, old in enumerate(new_order)}
    ctx.annotations[:] = [a for a in ctx.annotations if a["page"] in old_to_new]
    for a in ctx.annotations:
        a["page"] = old_to_new[a["page"]]
    ctx.dirty = True
    ctx.apply_working()
    _commit(ctx, _op)
    return True


# ============================================================================
# cross-document operations
# ============================================================================
def extract_pages_to(ctx, page_numbers, out_path):
    """Save the given pages to a new PDF file."""
    pages = [p for p in page_numbers if 0 <= p < ctx.count]
    if not pages:
        return 0
    new_doc = fitz.open()
    new_doc.insert_pdf(ctx.doc, from_page=0, to_page=0)  # placeholder, replaced
    new_doc.delete_page(0)
    for p in pages:
        new_doc.insert_pdf(ctx.doc, from_page=p, to_page=p)
    new_doc.save(out_path, garbage=3, deflate=True)
    new_doc.close()
    return len(pages)


def merge_pdfs(input_paths, out_path, progress_cb=None):
    """Merge several PDFs into one. Each input is appended in order."""
    merged = fitz.open()
    ok = 0
    for i, path in enumerate(input_paths):
        try:
            d = fitz.open(path)
            if d.needs_pass:
                d.close(); continue
            merged.insert_pdf(d)
            d.close()
            ok += 1
        except Exception as e:
            print("skip %s: %s" % (path, e))
        if progress_cb:
            progress_cb(i + 1, len(input_paths))
    if ok == 0:
        merged.close()
        return 0
    merged.save(out_path, garbage=3, deflate=True)
    merged.close()
    return ok


def split_pdf(input_path, out_dir, chunk_size=1, naming="{stem}_{a:03d}-{b:03d}.pdf"):
    """Split a PDF into chunks of N pages each.

    Returns the list of output paths created.
    """
    src = fitz.open(input_path)
    try:
        total = src.page_count
        if chunk_size < 1:
            chunk_size = 1
        stem = os.path.splitext(os.path.basename(input_path))[0]
        os.makedirs(out_dir, exist_ok=True)
        outputs = []
        for start in range(0, total, chunk_size):
            end = min(start + chunk_size, total) - 1
            new_doc = fitz.open()
            new_doc.insert_pdf(src, from_page=start, to_page=end)
            name = naming.format(stem=stem, a=start + 1, b=end + 1)
            out_path = os.path.join(out_dir, name)
            new_doc.save(out_path, garbage=3, deflate=True)
            new_doc.close()
            outputs.append(out_path)
        return outputs
    finally:
        src.close()


def split_by_ranges(input_path, out_dir, ranges, naming="{stem}_part{i:02d}.pdf"):
    """Split by explicit page ranges (list of (start, end) tuples, 1-based inclusive)."""
    src = fitz.open(input_path)
    try:
        stem = os.path.splitext(os.path.basename(input_path))[0]
        os.makedirs(out_dir, exist_ok=True)
        outputs = []
        for i, (a, b) in enumerate(ranges, 1):
            start = max(0, a - 1); end = min(src.page_count - 1, b - 1)
            if end < start:
                continue
            new_doc = fitz.open()
            new_doc.insert_pdf(src, from_page=start, to_page=end)
            name = naming.format(stem=stem, i=i)
            out_path = os.path.join(out_dir, name)
            new_doc.save(out_path, garbage=3, deflate=True)
            new_doc.close()
            outputs.append(out_path)
        return outputs
    finally:
        src.close()


def export_pages_as_images(ctx, page_numbers, out_dir, dpi=200, fmt="png",
                           stem=None):
    """Render pages to images at a given DPI."""
    os.makedirs(out_dir, exist_ok=True)
    pages = [p for p in page_numbers if 0 <= p < ctx.count]
    if not stem:
        stem = os.path.splitext(os.path.basename(ctx.path))[0]
    zoom = dpi / 72.0
    m = fitz.Matrix(zoom, zoom)
    outputs = []
    for p in pages:
        page = ctx.doc.load_page(p)
        pix = page.get_pixmap(matrix=m, alpha=False)
        name = "%s_p%03d.%s" % (stem, p + 1, fmt.lower())
        path = os.path.join(out_dir, name)
        pix.save(path)
        outputs.append(path)
    return outputs


def images_to_pdf(image_paths, out_path, page_size=None, margin_mm=0):
    """Create a PDF from image files. Each image becomes one page.

    If page_size is given (w_pt, h_pt), the image is centred on a page of that
    size with the given margin. Otherwise the page matches the image size.
    """
    if not image_paths:
        return 0
    doc = fitz.open()
    pts_margin = margin_mm * 72 / 25.4
    ok = 0
    for path in image_paths:
        try:
            img_rect = _image_pt_rect(path)
            if page_size is None:
                pw, ph = img_rect.width, img_rect.height
                page = doc.new_page(width=pw, height=ph)
                page.insert_image(page.rect, filename=path)
            else:
                pw, ph = page_size
                page = doc.new_page(width=pw, height=ph)
                aw, ah = pw - 2 * pts_margin, ph - 2 * pts_margin
                iw, ih = img_rect.width, img_rect.height
                scale = min(aw / iw, ah / ih)
                w, h = iw * scale, ih * scale
                rect = fitz.Rect((pw - w) / 2, (ph - h) / 2,
                                 (pw + w) / 2, (ph + h) / 2)
                page.insert_image(rect, filename=path)
            ok += 1
        except Exception as e:
            print("skip img %s: %s" % (path, e))
    if ok == 0:
        doc.close()
        return 0
    doc.save(out_path, garbage=3, deflate=True)
    doc.close()
    return ok


def _image_pt_rect(path):
    """Return the image's natural size as points (@72 DPI, fallback to 150)."""
    try:
        d = fitz.open(path)
        pix = fitz.Pixmap(d, 0) if d.is_pdf else None
        if pix is None:
            # It's an image file; convert to pixmap
            pix = fitz.Pixmap(path)
        # Assume 150 DPI for images without DPI info
        w_pt = pix.width * 72 / 150
        h_pt = pix.height * 72 / 150
        d.close() if d else None
        return fitz.Rect(0, 0, w_pt, h_pt)
    except Exception:
        try:
            pix = fitz.Pixmap(path)
            return fitz.Rect(0, 0, pix.width * 72 / 150, pix.height * 72 / 150)
        except Exception:
            return fitz.Rect(0, 0, 595, 842)


# How hard to squeeze. Image downsampling is what actually shrinks a scanned
# drawing; deflating streams alone barely touches one.
# MuPDF halves an image's resolution, and only while the result stays above
# the target. So a 300 dpi scan becomes 150 or 75 dpi - never 200. The levels
# below are the ones that actually produce a different result.
COMPRESS_LEVELS = {
    # name: (threshold dpi, target dpi, jpeg quality, shrink fonts)
    "lossless": (None, None, None, True),
    "half":     (200, 100, 78, True),     # 300 dpi -> 150, 600 -> 150
    "quarter":  (150, 72, 60, True),      # 300 dpi -> 75
}


def _image_dpi(doc, limit=6):
    """Roughly how many dots per inch the biggest page images carry."""
    best = 0
    for pno in range(min(limit, doc.page_count)):
        try:
            page = doc.load_page(pno)
            w_in = page.rect.width / 72.0
            if w_in <= 0:
                continue
            for img in page.get_images():
                info = doc.extract_image(img[0])
                if info and info.get("width"):
                    best = max(best, int(round(info["width"] / w_in)))
        except Exception:
            continue
    return best


def compress_pdf(input_path, out_path, level="half", progress_cb=None):
    """Save a smaller copy of a PDF.

    Returns (new_size, detail) where detail says what was actually done, so
    the caller can tell the user whether images were re-encoded or only the
    file structure was tidied.
    """
    threshold, dpi, quality, shrink_fonts = COMPRESS_LEVELS.get(
        level, COMPRESS_LEVELS["half"])
    doc = fitz.open(input_path)
    detail = []
    try:
        if progress_cb:
            progress_cb(1, 4, "Checking the file")
        if dpi is not None:
            if progress_cb:
                progress_cb(2, 4, "Re-encoding images")
            try:
                # Only images above the target resolution are touched, so a
                # drawing that is already small is left alone.
                before = _image_dpi(doc)
                doc.rewrite_images(dpi_threshold=int(threshold),
                                   dpi_target=int(dpi),
                                   quality=int(quality),
                                   lossy=True, lossless=True,
                                   color=True, gray=True, bitonal=False)
                after = _image_dpi(doc)
                if after and before and after < before:
                    detail.append("images %d dpi to %d dpi" % (before, after))
                elif before:
                    detail.append("images left at %d dpi, already low enough"
                                  % before)
            except Exception as e:
                # Not fatal: fall back to structure-only compression and say so
                # rather than reporting a saving that did not happen.
                print("image re-encoding unavailable:", e)
                detail.append("images left as they were (%s)" % e)
        if shrink_fonts:
            if progress_cb:
                progress_cb(3, 4, "Shrinking fonts")
            try:
                dropped = doc.subset_fonts(verbose=False)
                if dropped:
                    detail.append("fonts subset")
            except Exception as e:
                print("font subsetting unavailable:", e)
        if progress_cb:
            progress_cb(4, 4, "Writing the file")
        attempts = [
            dict(garbage=4, deflate=True, deflate_images=True,
                 deflate_fonts=True, clean=True),
            dict(garbage=4, deflate=True, deflate_images=True,
                 deflate_fonts=True),
            dict(garbage=3, deflate=True),
            dict(garbage=1, deflate=True),
        ]
        last = None
        for opts in attempts:
            try:
                doc.save(out_path, **opts)
                detail.append("structure rebuilt")
                return os.path.getsize(out_path), "; ".join(detail)
            except Exception as e:
                last = e
        raise RuntimeError("could not write the compressed file: %s" % last)
    finally:
        doc.close()


def list_widgets(ctx, pno):
    """Return widgets on a page as list of dicts."""
    try:
        page = ctx.doc.load_page(pno)
    except Exception:
        return []
    out = []
    rm = page.rotation_matrix
    for w in page.widgets() or []:
        r = w.rect * rm
        try:
            choices = list(w.choice_values or [])
        except Exception:
            choices = []
        try:
            read_only = bool(w.field_flags & 1)
        except Exception:
            read_only = False
        out.append({
            "field_name": w.field_name,
            "field_type": w.field_type,
            "field_type_string": w.field_type_string,
            "value": w.field_value,
            "choices": choices,
            "read_only": read_only,
            "rect": (r.x0, r.y0, r.x1, r.y1),
            "xref": w.xref,
        })
    return out


def set_widget_value(ctx, pno, xref, value):
    try:
        page = ctx.doc.load_page(pno)
        for w in page.widgets() or []:
            if w.xref == xref:
                if w.field_type in (fitz.PDF_WIDGET_TYPE_CHECKBOX,):
                    w.field_value = bool(value)
                else:
                    w.field_value = str(value) if value is not None else ""
                w.update()
                ctx.dirty = True
                return True
    except Exception as e:
        print("widget set failed:", e)
    return False
