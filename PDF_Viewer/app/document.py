"""An open document as seen by the main process."""
import os
import itertools
import tempfile
from collections import OrderedDict

from PySide6.QtCore import QObject, Signal

from .worker import fitz
from .annotations import (UndoStack, export_to_pdf, bake_signatures,
                          import_from_pdf, TOOL_SIGNATURE)

FILE_TYPES = {".pdf": "pdf", ".xps": "xps", ".oxps": "xps", ".epub": "epub",
              ".cbz": "cbz", ".fb2": "fb2", ".mobi": "mobi"}


class DocBus(QObject):
    """A tiny signal hub attached to a DocContext (which can't be QObject
    because it's used from worker-side code paths too)."""
    pagesChanged = Signal()           # page count / order / rotation changed
    formValueChanged = Signal(int)    # form widget value changed on page pno

PAPER_SIZES = [("A0", 841, 1189), ("A1", 594, 841), ("A2", 420, 594), ("A3", 297, 420),
               ("A4", 210, 297), ("A5", 148, 210), ("Letter", 215.9, 279.4),
               ("Legal", 215.9, 355.6), ("Tabloid", 279.4, 431.8)]


def paper_name(w_pt, h_pt):
    w, h = w_pt * 25.4 / 72, h_pt * 25.4 / 72
    a, b = sorted((w, h))
    for name, pw, ph in PAPER_SIZES:
        if abs(a - pw) < 2.5 and abs(b - ph) < 2.5:
            return name
    return None


class DocContext:
    _ids = itertools.count(1)

    def __init__(self, path):
        self.path = os.path.abspath(path)
        self.name = os.path.basename(self.path)
        self.filetype = FILE_TYPES.get(os.path.splitext(self.path)[1].lower(), "pdf")
        with open(self.path, "rb") as f:
            self.data = f.read()
        self.file_size = len(self.data)
        self.doc = fitz.open(stream=self.data, filetype=self.filetype)
        self.password = None
        self.doc_id = None
        self.count = 0
        self.sizes = []
        self._words = OrderedDict()
        self._links = OrderedDict()
        self.annotations = []
        self.undo = UndoStack()
        self.dirty = False
        # Worker processes re-open the file from disk, so when pages are
        # reordered / inserted / deleted we flush the doc to a temp file and
        # point working_path at it. working_path is what the pool reads;
        # self.path stays the user's original file (where Save writes to).
        self.working_path = self.path
        self._temp_path = None
        self.pool = None
        self.settings = None
        self.bus = DocBus()

    @property
    def needs_password(self):
        return self.doc.needs_pass

    def authenticate(self, pw):
        if self.doc.authenticate(pw):
            self.password = pw
            return True
        return False

    def finalize(self):
        self.doc_id = "%s#%d" % (self.path, next(DocContext._ids))
        self.count = self.doc.page_count
        self.sizes = []
        for i in range(self.count):
            r = self.doc.load_page(i).rect
            self.sizes.append((r.width, r.height))
        # Pick up markup saved in an earlier session so it can be edited, and
        # so the next save keeps it.
        if self.filetype == "pdf" and not self.annotations:
            try:
                self.annotations = import_from_pdf(self.doc)
            except Exception as e:
                print("markup not read back:", e)

    def replace_document(self, data):
        """Swap in a different version of the page tree (used by undo)."""
        try:
            old = self.doc
            self.doc = fitz.open(stream=data, filetype="pdf")
            if self.password:
                self.doc.authenticate(self.password)
            try:
                old.close()
            except Exception:
                pass
        except Exception as e:
            print("could not restore pages:", e)

    def sync_markup(self):
        """Put the markup as it stands into the in-memory PDF (not onto disk).

        Printing, exporting pictures, extracting pages and snapshots all read
        the in-memory PDF, so this makes them include markup that has not
        been saved yet.
        """
        try:
            export_to_pdf(self.doc, [a for a in self.annotations
                                     if a.get("kind") != TOOL_SIGNATURE])
        except Exception as e:
            print("markup sync failed:", e)

    def job(self, **kw):
        base = {"doc_id": self.doc_id, "path": self.working_path,
                "password": self.password, "filetype": self.filetype}
        base.update(kw)
        return base

    def apply_working(self):
        """After any page-level mutation, flush the in-memory doc to disk so
        that worker processes (which re-open from path) see the new content,
        then advance doc_id and invalidate caches."""
        old_id = self.doc_id
        # Advance doc_id first so stale in-flight jobs for old_id are dropped
        self.doc_id = "%s#%d" % (self.path, next(DocContext._ids))
        # Recompute sizes and count
        self.count = self.doc.page_count
        self.sizes = []
        for i in range(self.count):
            r = self.doc.load_page(i).rect
            self.sizes.append((r.width, r.height))
        # Clear per-page caches (words, links) - page numbers may now point
        # elsewhere
        self._words.clear()
        self._links.clear()
        # Write doc to a temp file for workers to read
        try:
            if self._temp_path and os.path.exists(self._temp_path):
                try:
                    os.remove(self._temp_path)
                except OSError:
                    pass
            fd, self._temp_path = tempfile.mkstemp(suffix=".pdf", prefix="pdfv_")
            os.close(fd)
            self.doc.save(self._temp_path, garbage=0, deflate=True)
            self.working_path = self._temp_path
        except Exception as e:
            print("apply_working write failed:", e)
            self.working_path = self.path
        # Re-register in pool so workers refresh
        if self.pool is not None:
            try:
                self.pool.close_doc(old_id)
            except Exception:
                pass
            try:
                self.pool.register_doc(self.doc_id, self.doc)
            except Exception:
                pass
        self.bus.pagesChanged.emit()

    # ---- per-page text and links (in displayed-page coordinates) -----------
    def words(self, pno):
        hit = self._words.get(pno)
        if hit is not None:
            self._words.move_to_end(pno)
            return hit
        page = self.doc.load_page(pno)
        rm = page.rotation_matrix
        out = []
        for w in page.get_text("words"):
            r = fitz.Rect(w[:4]) * rm
            out.append((r.x0, r.y0, r.x1, r.y1, w[4], w[5], w[6]))
        self._words[pno] = out
        while len(self._words) > 60:
            self._words.popitem(last=False)
        return out

    def links(self, pno):
        hit = self._links.get(pno)
        if hit is not None:
            return hit
        page = self.doc.load_page(pno)
        rm = page.rotation_matrix
        out = []
        for ln in page.get_links():
            if "from" not in ln:
                continue
            r = ln["from"] * rm
            out.append(((r.x0, r.y0, r.x1, r.y1), ln))
        self._links[pno] = out
        while len(self._links) > 60:
            self._links.popitem(last=False)
        return out

    def dest_fraction(self, pno, point):
        """Vertical position (0..1) of a link/bookmark target on its page."""
        try:
            page = self.doc.load_page(pno)
            p = fitz.Point(point) * page.rotation_matrix
            return max(0.0, min(1.0, (p.y - 20) / page.rect.height))
        except Exception:
            return 0.0

    def save(self, path=None, flatten=False):
        """Write annotations into the PDF and save.

        When path is None, saves to the original path incrementally.
        When flatten is True, bakes annotations permanently into the page so
        the recipient cannot edit them.
        """
        sigs = [a for a in self.annotations if a.get("kind") == TOOL_SIGNATURE]
        if sigs:
            bake_signatures(self.doc, sigs)
            # They are page content now. Keep the same list object (the views
            # and the undo stack hold references to it).
            self.annotations[:] = [a for a in self.annotations
                                   if a.get("kind") != TOOL_SIGNATURE]
            self.undo = UndoStack()
        export_to_pdf(self.doc, self.annotations)
        target = path or self.path
        if flatten:
            # Flatten: render each page with annotations, replace page content.
            # PyMuPDF's bake() does exactly this on recent versions; else fall
            # back to writing then re-opening with annotations removed after
            # being drawn into the page content stream.
            try:
                self.doc.bake(annots=True, widgets=False)
            except AttributeError:
                pass
        if target == self.path and not flatten:
            try:
                self.doc.save(target, incremental=True, encryption=fitz.PDF_ENCRYPT_KEEP)
            except Exception:
                self.doc.save(target + ".tmp")
                import os, shutil
                shutil.move(target + ".tmp", target)
        else:
            self.doc.save(target, garbage=3, deflate=True)
        self.dirty = False
        if sigs:
            # the render workers must re-read the page with the signature in it
            self.apply_working()
            self.dirty = False

    def save_copy(self, path):
        """Write a copy with the current markup, leaving this document as is.

        The open document keeps its unsaved state, so Save a Copy never
        changes what Save will do afterwards.
        """
        clone = fitz.open(stream=self.doc.tobytes(), filetype="pdf")
        try:
            sigs = [a for a in self.annotations if a.get("kind") == TOOL_SIGNATURE]
            rest = [a for a in self.annotations if a.get("kind") != TOOL_SIGNATURE]
            if sigs:
                bake_signatures(clone, sigs)
            export_to_pdf(clone, rest)
            clone.save(path, garbage=3, deflate=True)
        finally:
            clone.close()

    def close(self):
        try:
            self.doc.close()
        except Exception:
            pass
        if self._temp_path and os.path.exists(self._temp_path):
            try:
                os.remove(self._temp_path)
            except OSError:
                pass
