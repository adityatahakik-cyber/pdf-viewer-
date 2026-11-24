"""An open document as seen by the main process."""
import os
import itertools
from collections import OrderedDict

from .worker import fitz

FILE_TYPES = {".pdf": "pdf", ".xps": "xps", ".oxps": "xps", ".epub": "epub",
              ".cbz": "cbz", ".fb2": "fb2", ".mobi": "mobi"}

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

    def job(self, **kw):
        base = {"doc_id": self.doc_id, "path": self.path,
                "password": self.password, "filetype": self.filetype}
        base.update(kw)
        return base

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

    def close(self):
        try:
            self.doc.close()
        except Exception:
            pass
