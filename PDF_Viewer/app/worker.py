"""Rendering and search engine.

This module runs inside the background worker processes, so it must never
import Qt. The same Engine class is also used in the main process as a
fallback while the workers are still starting up.
"""
import re
import queue as _queue
from collections import OrderedDict

class _LazyFitz:
    """Loads the PDF engine the first time it is actually used.

    Importing it costs around three seconds of every launch (more through
    Rosetta on a Mac), and none of it is needed until a document is opened.
    Every user does `from .worker import fitz` and then attribute access,
    which this forwards to the real module once loaded.
    """

    _mod = None

    def _load(self):
        if _LazyFitz._mod is None:
            try:
                import pymupdf as mod
            except ImportError:      # older PyMuPDF releases
                import fitz as mod
            try:
                mod.TOOLS.mupdf_display_errors(False)
                mod.TOOLS.mupdf_display_warnings(False)
            except Exception:
                pass
            _LazyFitz._mod = mod
        return _LazyFitz._mod

    def __getattr__(self, name):
        return getattr(self._load(), name)


fitz = _LazyFitz()


def view_matrix(rect, scale, rot):
    """Matrix that scales + rotates the page and moves its top-left to (0, 0)."""
    m = fitz.Matrix(scale, scale).prerotate(rot)
    bb = rect * m
    return m * fitz.Matrix(1, 0, 0, 1, -bb.x0, -bb.y0), bb.width, bb.height


OWN_MARK = "PDF_Viewer"


def is_own_annot(annot):
    """True for markup this app wrote into the PDF."""
    try:
        info = annot.info or {}
    except Exception:
        return False
    if (info.get("subject") or "").startswith(OWN_MARK):
        return True
    return (OWN_MARK + ":") in (info.get("content") or "")


def _pix_result(pix):
    return {"w": pix.width, "h": pix.height, "stride": pix.stride,
            "data": bytes(pix.samples)}


class Engine:
    """Opens documents on demand and caches parsed pages (display lists)."""

    def __init__(self, max_docs=6, max_pages=24):
        self.docs = OrderedDict()
        self.external = set()          # docs owned by someone else (main process)
        self.pages = OrderedDict()     # (doc_id, pno) -> (displaylist, rect)
        self.max_docs = max_docs
        self.max_pages = max_pages

    # ---- documents ---------------------------------------------------------
    def register(self, doc_id, doc):
        self.docs[doc_id] = doc
        self.external.add(doc_id)

    def close(self, doc_id):
        for key in [k for k in self.pages if k[0] == doc_id]:
            del self.pages[key]
        doc = self.docs.pop(doc_id, None)
        if doc is not None and doc_id not in self.external:
            try:
                doc.close()
            except Exception:
                pass
        self.external.discard(doc_id)

    def _doc(self, job):
        did = job["doc_id"]
        doc = self.docs.get(did)
        if doc is not None:
            self.docs.move_to_end(did)
            return doc
        with open(job["path"], "rb") as f:
            data = f.read()
        doc = fitz.open(stream=data, filetype=job.get("filetype") or "pdf")
        if doc.needs_pass and job.get("password"):
            doc.authenticate(job["password"])
        self.docs[did] = doc
        while len(self.docs) > self.max_docs:
            old = next(iter(self.docs))
            self.close(old)
        return doc

    def _page(self, job, pno):
        key = (job["doc_id"], pno)
        hit = self.pages.get(key)
        if hit is not None:
            self.pages.move_to_end(key)
            return hit
        page = self._doc(job).load_page(pno)
        # Markup made in this app is painted by the page view itself, so that
        # it can be selected, edited and deleted. Leave it out of the rendered
        # page or it would show twice, and deleting it would seem not to work.
        own = []
        if page.first_annot is not None:
            own = [a for a in (page.annots() or []) if is_own_annot(a)]
        if own and job["doc_id"] in self.external:
            # This document belongs to the main window: hide, render, unhide.
            hidden = []
            for a in own:
                try:
                    flags = a.flags
                    a.set_flags(flags | fitz.PDF_ANNOT_IS_HIDDEN)
                    hidden.append((a, flags))
                except Exception:
                    pass
            dl = page.get_displaylist()
            for a, flags in hidden:
                try:
                    a.set_flags(flags)
                except Exception:
                    pass
        else:
            for a in own:          # our private copy: just drop them
                try:
                    page.delete_annot(a)
                except Exception:
                    pass
            dl = page.get_displaylist()
        hit = (dl, page.rect)
        self.pages[key] = hit
        while len(self.pages) > self.max_pages:
            self.pages.popitem(last=False)
        return hit

    # ---- jobs --------------------------------------------------------------
    def execute(self, job):
        kind = job["kind"]
        if kind == "tile":
            dl, rect = self._page(job, job["pno"])
            m, bw, bh = view_matrix(rect, job["scale"], job["rot"])
            t = job["tile"]
            x0, y0 = job["tx"] * t, job["ty"] * t
            clip = fitz.Rect(x0, y0, min(x0 + t, bw), min(y0 + t, bh)) * ~m
            return _pix_result(dl.get_pixmap(matrix=m, clip=clip, alpha=False))
        if kind == "page":
            dl, rect = self._page(job, job["pno"])
            m, _, _ = view_matrix(rect, job["scale"], job.get("rot", 0))
            return _pix_result(dl.get_pixmap(matrix=m, alpha=False))
        if kind == "search":
            return {"results": self._search(job)}
        raise ValueError("unknown job kind %r" % kind)

    def _search(self, job):
        doc = self._doc(job)
        term = job["term"]
        flags = 0 if job.get("case") else re.IGNORECASE
        body = re.escape(term)
        pat = re.compile(r"(?<!\w)" + body + r"(?!\w)" if job.get("whole") else body, flags)
        out = []
        for pno in job["pages"]:
            page = doc.load_page(pno)
            rects = page.search_for(term)
            if not rects:
                continue
            rm = page.rotation_matrix
            words = None
            hits = []
            for r in rects:
                if job.get("case") and term not in page.get_textbox(r):
                    continue
                if job.get("whole"):
                    wide = fitz.Rect(r.x0 - 6, r.y0, r.x1 + 6, r.y1)
                    if not pat.search(page.get_textbox(wide)):
                        continue
                if words is None:
                    words = page.get_text("words")
                hits.append((tuple(r * rm), _snippet(words, r)))
            if hits:
                out.append((pno, hits))
        return out


def _snippet(words, r):
    cy = (r.y0 + r.y1) / 2
    line = None
    for w in words:
        if w[1] <= cy <= w[3] and w[0] <= r.x1 and w[2] >= r.x0:
            line = (w[5], w[6])
            break
    if line is None:
        return ""
    text = " ".join(w[4] for w in words if (w[5], w[6]) == line)
    return text if len(text) <= 90 else text[:87] + "..."


def worker_main(wid, inbox, outq):
    """Entry point of a render process."""
    import multiprocessing as mp
    engine = Engine()
    outq.put(("ready", wid, None, None))
    parent = mp.parent_process()
    while True:
        try:
            msg = inbox.get(timeout=2.0)
        except _queue.Empty:
            if parent is not None and not parent.is_alive():
                break
            continue
        except (EOFError, OSError):
            break
        if msg is None:
            break
        if msg[0] == "close":
            engine.close(msg[1])
            continue
        _, jid, job = msg
        try:
            outq.put(("res", wid, jid, engine.execute(job)))
        except Exception as e:  # report, never die
            outq.put(("err", wid, jid, "%s: %s" % (type(e).__name__, e)))
