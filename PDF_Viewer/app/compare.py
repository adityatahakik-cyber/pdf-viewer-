"""Revision compare: overlay two PDFs and colour what changed.

Removed geometry (present in the old revision only) is drawn red.
Added geometry (present in the new revision only) is drawn blue.
Unchanged geometry stays grey.

Everything runs locally with PyMuPDF and numpy. Nothing is sent anywhere.
"""
import os

class _LazyNumpy:
    """numpy, loaded on first use: importing it costs real launch time and
    it is only needed for revision comparison."""

    _mod = None

    def __getattr__(self, name):
        if _LazyNumpy._mod is None:
            import numpy
            _LazyNumpy._mod = numpy
        return getattr(_LazyNumpy._mod, name)


np = _LazyNumpy()

from .worker import fitz

# How different two pixels must be before we call it a change (0-255).
THRESHOLD = 60
# Pages are compared at this DPI. 150 is a good balance for drawings.
COMPARE_DPI = 150


def _page_gray(doc, pno, dpi, target_size=None):
    """Render one page to a 2-D uint8 array (0 = black, 255 = white)."""
    page = doc.load_page(pno)
    zoom = dpi / 72.0
    pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False,
                          colorspace=fitz.csGRAY)
    arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)
    if target_size is not None and arr.shape != target_size:
        arr = _resize_nearest(arr, target_size)
    return arr


def _resize_nearest(arr, size):
    """Resize a 2-D array by nearest neighbour, padding with white."""
    th, tw = size
    h, w = arr.shape
    out = np.full((th, tw), 255, dtype=np.uint8)
    ys = np.clip((np.arange(min(th, h)) * h // max(1, min(th, h))), 0, h - 1)
    xs = np.clip((np.arange(min(tw, w)) * w // max(1, min(tw, w))), 0, w - 1)
    out[:len(ys), :len(xs)] = arr[np.ix_(ys, xs)]
    return out


def compare_page(old_doc, new_doc, old_pno, new_pno, dpi=COMPARE_DPI,
                 threshold=THRESHOLD):
    """Compare one page of each document.

    Returns (rgb_array, stats) where rgb_array is a HxWx3 uint8 image and
    stats is a dict with removed/added pixel counts and a change percentage.
    """
    a = _page_gray(old_doc, old_pno, dpi)
    b = _page_gray(new_doc, new_pno, dpi, target_size=a.shape)

    # Ink masks: a pixel is "ink" when it is darker than mid-grey.
    ink_a = a < (255 - threshold)
    ink_b = b < (255 - threshold)

    removed = ink_a & ~ink_b     # was there, now gone
    added = ink_b & ~ink_a       # not there before, there now
    common = ink_a & ink_b       # unchanged

    h, w = a.shape
    rgb = np.full((h, w, 3), 255, dtype=np.uint8)
    # unchanged -> light grey so changes stand out
    rgb[common] = (150, 150, 150)
    # removed -> red
    rgb[removed] = (210, 30, 30)
    # added -> blue
    rgb[added] = (20, 70, 220)

    total_ink = int(ink_a.sum() + ink_b.sum())
    n_removed, n_added = int(removed.sum()), int(added.sum())
    pct = (100.0 * (n_removed + n_added) / total_ink) if total_ink else 0.0
    stats = {"removed": n_removed, "added": n_added,
             "changed_pct": pct, "width": w, "height": h,
             "identical": (n_removed == 0 and n_added == 0)}
    return rgb, stats


def compare_documents(old_path, new_path, out_path, dpi=COMPARE_DPI,
                      threshold=THRESHOLD, progress_cb=None,
                      only_changed=False):
    """Build a comparison PDF.

    Each page of the result is the overlay of the matching page pair. Pages
    that exist in only one file are included as-is with a note.

    Returns a dict with per-page stats and a summary.
    """
    old_doc = fitz.open(old_path)
    new_doc = fitz.open(new_path)
    out = fitz.open()
    try:
        n = max(old_doc.page_count, new_doc.page_count)
        per_page = []
        for i in range(n):
            has_old = i < old_doc.page_count
            has_new = i < new_doc.page_count
            if has_old and has_new:
                rgb, stats = compare_page(old_doc, new_doc, i, i, dpi, threshold)
                stats["page"] = i + 1
                stats["status"] = "identical" if stats["identical"] else "changed"
                if only_changed and stats["identical"]:
                    per_page.append(stats)
                    if progress_cb:
                        progress_cb(i + 1, n)
                    continue
                _add_image_page(out, rgb, dpi,
                                note="Page %d  -  red = removed, blue = added"
                                     % (i + 1))
            else:
                src = old_doc if has_old else new_doc
                label = "only in old revision" if has_old else "only in new revision"
                page = src.load_page(i)
                zoom = dpi / 72.0
                pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
                arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(
                    pix.height, pix.width, pix.n)[:, :, :3]
                _add_image_page(out, arr, dpi,
                                note="Page %d  -  %s" % (i + 1, label))
                stats = {"page": i + 1, "removed": 0, "added": 0,
                         "changed_pct": 100.0, "identical": False,
                         "status": label}
                per_page.append(stats)
                if progress_cb:
                    progress_cb(i + 1, n)
                continue
            per_page.append(stats)
            if progress_cb:
                progress_cb(i + 1, n)

        if out.page_count == 0:
            # every page identical and only_changed was set
            blank = out.new_page(width=595, height=842)
            blank.insert_text((60, 80), "No differences found.", fontsize=16)
            blank.insert_text((60, 110),
                              "%s" % os.path.basename(old_path), fontsize=10)
            blank.insert_text((60, 126),
                              "%s" % os.path.basename(new_path), fontsize=10)
        out.save(out_path, garbage=3, deflate=True)
        changed = [s for s in per_page if not s.get("identical")]
        return {"pages": per_page,
                "total_pages": n,
                "changed_pages": len(changed),
                "changed_page_numbers": [s["page"] for s in changed],
                "out_path": out_path}
    finally:
        old_doc.close()
        new_doc.close()
        out.close()


def _add_image_page(out_doc, rgb, dpi, note=None):
    """Append one page holding the given RGB array at its natural size."""
    h, w = rgb.shape[0], rgb.shape[1]
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, w, h), False)
    pix.samples_mv[:] = np.ascontiguousarray(rgb).tobytes()
    w_pt = w * 72.0 / dpi
    h_pt = h * 72.0 / dpi
    margin = 28 if note else 0
    page = out_doc.new_page(width=w_pt, height=h_pt + margin)
    page.insert_image(fitz.Rect(0, margin, w_pt, h_pt + margin), pixmap=pix)
    if note:
        page.insert_text((8, 18), note, fontsize=9, color=(0.25, 0.25, 0.25))
    pix = None


def quick_page_count_check(old_path, new_path):
    """Cheap pre-check so the UI can warn before a long compare."""
    try:
        a = fitz.open(old_path); b = fitz.open(new_path)
        res = (a.page_count, b.page_count)
        a.close(); b.close()
        return res
    except Exception:
        return (0, 0)
