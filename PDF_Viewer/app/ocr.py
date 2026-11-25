"""Offline OCR for scanned drawings, using Tesseract if it is installed.

Tesseract is not bundled with PDF_Viewer: bundling it would add roughly 50 MB
to every download, and most PDFs do not need it. If it is not found, the app
says where to get it rather than failing quietly.
"""
import os
import shutil
import subprocess
import tempfile

from .worker import fitz

# Where Tesseract usually lands on each platform.
WINDOWS_HINTS = [
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
]
MAC_HINTS = ["/opt/homebrew/bin/tesseract", "/usr/local/bin/tesseract"]
LINUX_HINTS = ["/usr/bin/tesseract", "/usr/local/bin/tesseract"]

DOWNLOAD_NOTE = (
    "OCR needs Tesseract, which is a separate free program.\n\n"
    "Windows:  install from github.com/UB-Mannheim/tesseract/wiki\n"
    "macOS:    brew install tesseract\n\n"
    "It is not bundled because it would add about 50 MB to the download. "
    "Once installed, PDF_Viewer finds it automatically."
)


def find_tesseract():
    """Return the path to the tesseract binary, or None."""
    found = shutil.which("tesseract")
    if found:
        return found
    for path in WINDOWS_HINTS + MAC_HINTS + LINUX_HINTS:
        if os.path.exists(path):
            return path
    return None


def is_available():
    return find_tesseract() is not None


def version():
    exe = find_tesseract()
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "--version"], capture_output=True,
                             text=True, timeout=10)
        first = (out.stdout or out.stderr or "").splitlines()
        return first[0].strip() if first else None
    except Exception:
        return None


def languages():
    """Installed language packs, e.g. ['eng', 'deu']."""
    exe = find_tesseract()
    if not exe:
        return []
    try:
        out = subprocess.run([exe, "--list-langs"], capture_output=True,
                             text=True, timeout=15)
        lines = (out.stdout or "").splitlines()[1:]
        return [l.strip() for l in lines if l.strip()]
    except Exception:
        return []


def page_needs_ocr(doc, pno, min_chars=12):
    """True when a page has almost no extractable text, i.e. it is a scan."""
    try:
        return len(doc.load_page(pno).get_text().strip()) < min_chars
    except Exception:
        return False


def pages_needing_ocr(path):
    """List the 0-based pages that look like scans."""
    d = fitz.open(path)
    try:
        return [i for i in range(d.page_count) if page_needs_ocr(d, i)]
    finally:
        d.close()


def ocr_document(in_path, out_path, pages=None, dpi=300, lang="eng",
                 progress_cb=None, skip_text_pages=True):
    """Add an invisible text layer so the scan becomes searchable.

    Returns a dict with the pages processed and any per-page errors.
    """
    exe = find_tesseract()
    if not exe:
        raise RuntimeError("tesseract-not-found")

    src = fitz.open(in_path)
    out = fitz.open()
    done, skipped, failed = [], [], []
    try:
        todo = range(src.page_count) if pages is None else pages
        todo = [p for p in todo if 0 <= p < src.page_count]
        total = src.page_count
        for i in range(total):
            page = src.load_page(i)
            if i not in todo or (skip_text_pages and not page_needs_ocr(src, i)):
                out.insert_pdf(src, from_page=i, to_page=i)
                if i in todo:
                    skipped.append(i)
                if progress_cb:
                    progress_cb(i + 1, total)
                continue
            try:
                zoom = dpi / 72.0
                pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
                ocr_bytes = _ocr_pixmap(exe, pix, lang)
                if ocr_bytes:
                    tmp = fitz.open("pdf", ocr_bytes)
                    out.insert_pdf(tmp)
                    tmp.close()
                    done.append(i)
                else:
                    out.insert_pdf(src, from_page=i, to_page=i)
                    failed.append(i)
            except Exception as e:
                print("ocr page %d failed: %s" % (i + 1, e))
                out.insert_pdf(src, from_page=i, to_page=i)
                failed.append(i)
            if progress_cb:
                progress_cb(i + 1, total)
        out.save(out_path, garbage=3, deflate=True)
        return {"processed": done, "skipped": skipped, "failed": failed,
                "out_path": out_path}
    finally:
        src.close()
        out.close()


def _ocr_pixmap(exe, pix, lang):
    """Run tesseract on one rendered page, returning a searchable PDF."""
    tmpdir = tempfile.mkdtemp(prefix="pdfv_ocr_")
    try:
        img_path = os.path.join(tmpdir, "page.png")
        pix.save(img_path)
        out_stem = os.path.join(tmpdir, "out")
        cmd = [exe, img_path, out_stem, "-l", lang or "eng", "pdf"]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        pdf_path = out_stem + ".pdf"
        if res.returncode != 0 or not os.path.exists(pdf_path):
            print("tesseract:", (res.stderr or "").strip()[:300])
            return None
        with open(pdf_path, "rb") as f:
            return f.read()
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def ocr_region_text(doc, pno, rect, dpi=300, lang="eng"):
    """Read text out of one region, for the snapshot-to-text case."""
    exe = find_tesseract()
    if not exe:
        raise RuntimeError("tesseract-not-found")
    page = doc.load_page(pno)
    zoom = dpi / 72.0
    pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom),
                          clip=fitz.Rect(*rect), alpha=False)
    tmpdir = tempfile.mkdtemp(prefix="pdfv_ocrtxt_")
    try:
        img_path = os.path.join(tmpdir, "r.png")
        pix.save(img_path)
        out_stem = os.path.join(tmpdir, "r_out")
        res = subprocess.run([exe, img_path, out_stem, "-l", lang or "eng"],
                             capture_output=True, text=True, timeout=120)
        txt_path = out_stem + ".txt"
        if res.returncode != 0 or not os.path.exists(txt_path):
            return ""
        with open(txt_path, "r", encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
